"""Coherent, read-only management report using the existing cellular engines."""
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from access_service import begin_transaction
from baseline_service import digest_of
from baseline_routes import require_project, require_baseline, latest_version, header as baseline_header
from cell_service import CellProgress
from cost_budget_routes import latest as latest_budget, header as budget_header, compare_budget
from database import get_db
from models import ProjectCostBaseline
from network_service import hierarchy
from resource_routes import load_resource_snapshot
from variance_service import cellular_variance

router = APIRouter(prefix="/api/projects/{project_id}/management-report")


def load_report(db, project_id):
    begin_transaction(db)
    project = require_project(db, project_id)
    day = datetime.now(timezone.utc).date()
    cells = CellProgress(db, project_id)
    by_id, children, order = hierarchy(cells.tasks)
    if order is None:
        raise HTTPException(409, "Invalid project hierarchy; report unavailable.")
    roots = cells.children[None]
    progress = cells.rollup(roots) if roots else None
    schedule = cells.schedule.rollup([cells.schedule.result(t) for t in roots]) if roots else None
    resources = load_resource_snapshot(db, project_id)
    resource_cells = {row["task_id"]: row for row in resources["cells"]}
    depth = {}
    wbs = []
    for task_id in order:
        task = by_id[task_id]
        depth[task_id] = 0 if task.parent_task_id is None else depth[task.parent_task_id] + 1
        fields = cells.fields(task)
        wbs.append({
            **resource_cells[task_id], "depth": depth[task_id],
            "status": task.status, "execution_state": task.execution_state,
            "weight": round(float(task.weight), 3), "include_in_progress": task.include_in_progress,
            **{k: fields[k] for k in ("progress", "progress_status", "duration",
                                      "planned_start", "planned_finish", "planned_schedule_status",
                                      "actual_start", "actual_finish", "actual_schedule_status")},
        })

    baseline = variance = budget = budget_comparison = None
    version = latest_version(db, project_id)
    if version:
        row = require_baseline(db, project_id, version)
        baseline = baseline_header(row)
        variance = cellular_variance(row, cells, day)
    version = latest_budget(db, project_id)
    if version:
        row = db.query(ProjectCostBaseline).filter_by(project_id=project_id, version=version).one()
        if digest_of(row.snapshot) != row.digest:
            raise HTTPException(409, "Cost budget integrity check failed.")
        budget = {**budget_header(row), "currency": row.snapshot["currency"],
                  "partial": row.snapshot["partial"]}
        comparison = compare_budget(row.snapshot, resources)
        budget_comparison = {k: comparison[k] for k in (
            "summary", "cells", "removed_allocation_count", "changed_cell_count", "new_cell_count")}

    # Report live-weight and frozen-weight progress separately. Never silently
    # substitute missing metrics or treat uncovered cost scope as zero cost.
    data = jsonable_encoder({
        "project": {"id": project.id, "code": project.code, "name": project.name,
                    "status": project.status, "reference_date": project.start_date},
        "data_date": day,
        "progress": {"percent": progress.progress if progress else 0,
                     "status": progress.status if progress else "empty",
                     "root_weight": progress.total_weight if progress else 0},
        "schedule": {"planned_start": schedule.planned_start if schedule else None,
                     "planned_finish": schedule.planned_finish if schedule else None,
                     "status": schedule.planned_status if schedule else "incomplete",
                     "actual_start": schedule.actual_start if schedule else None,
                     "actual_finish": schedule.actual_finish if schedule else None,
                     "actual_status": schedule.actual_status if schedule else "not_started",
                     "finish_slip_days": (
                         (schedule.planned_finish - row_date(baseline["planned_finish"])).days
                         if baseline and schedule and schedule.planned_status == "complete"
                         and baseline["planned_finish"]
                         and not any(i["code"] == "scope_changed" for i in variance["actual_issues"]) else None)},
        "wbs": wbs, "baseline": baseline, "variance": variance,
        "cost": resources["summary"] | {"currency": resources["currency"]},
        "resources": resources["resources"], "budget": budget, "budget_comparison": budget_comparison,
    })
    return {**data, "digest": digest_of(data)}


def row_date(value):
    from datetime import date
    return date.fromisoformat(str(value))


# Export tables retain the distinct live and frozen hierarchies. Numeric
# currency values are exact to cents within Excel's 15-digit precision;
# larger values are explicitly written as text, never silently rounded.
def make_workbook(report):
    book = Workbook()
    book.remove(book.active)

    def sheet(title, columns, rows, money=(), percent=(), quantity=()):
        ws = book.create_sheet(title)
        ws.freeze_panes = "B2"
        ws.append(columns)
        for cell in ws[1]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = PatternFill("solid", fgColor="24466A")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[1].height = 32
        widths = [max(14, min(32, len(x) + 2)) for x in columns]
        for values in rows:
            ws.append([None] * len(columns))
            index = ws.max_row
            for j, value in enumerate(values):
                if value is None:
                    continue
                cell = ws.cell(index, j + 1)
                if j in money or j in quantity:
                    amount = Decimal(value)
                    if len(amount.as_tuple().digits) <= 15:
                        cell.value = float(amount)
                        cell.number_format = ('#,##0.000' if j in quantity else '#,##0.00;[Red]-#,##0.00')
                    else:
                        cell.value = str(value)
                        cell.data_type = "s"
                elif j in percent:
                    cell.value = float(value) / 100
                    cell.number_format = "0.00%"
                elif isinstance(value, str):
                    # User-supplied codes/names are data, not spreadsheet formulas.
                    cell.value = ILLEGAL_CHARACTERS_RE.sub("�", value)
                    cell.data_type = "s"
                else:
                    cell.value = value
                widths[j] = min(58, max(widths[j], len(str(value)) + 2))
        for i, width in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = width
        ws.auto_filter.ref = ws.dimensions
        return ws

    p, s, c = report["project"], report["schedule"], report["cost"]
    v = (report["variance"] or {}).get("summary", {})
    b = (report["budget_comparison"] or {}).get("summary", {})
    baseline, budget = report["baseline"] or {}, report["budget"] or {}
    # Use separate typed numeric columns for mixed summary metrics.
    summary = [
        ("Project code", p["code"], None, None, None),
        ("Project name", p["name"], None, None, None),
        ("Data date (UTC)", report["data_date"], None, None, None),
        ("Current physical progress status", report["progress"]["status"], None, None, None),
        ("Current physical progress (live weights)", None, report["progress"]["percent"], None, None),
        ("Recorded planned start", s["planned_start"], None, None, None),
        ("Recorded planned finish", s["planned_finish"], None, None, None),
        ("Recorded schedule status", s["status"], None, None, None),
        ("Recorded actual start", s["actual_start"], None, None, None),
        ("Recorded actual finish", s["actual_finish"], None, None, None),
        ("Actual date status", s["actual_status"], None, None, None),
        ("Schedule baseline version", baseline.get("title"), None, baseline.get("version"), None),
        ("Baseline planned finish", baseline.get("planned_finish"), None, None, None),
        ("Finish difference (calendar days)", None, None, s["finish_slip_days"], None),
        ("Baseline planned (frozen weights)", None, v.get("baseline_percent"), None, None),
        ("Current planned (frozen weights)", None, v.get("current_percent"), None, None),
        ("Actual (frozen weights)", None, v.get("actual_percent"), None, None),
        ("Net deficit (project percentage points)", None, None, v.get("net_gap_pp"), None),
        ("Plan shift (project percentage points)", None, None, v.get("plan_shift_pp"), None),
        ("Execution gap (project percentage points)", None, None, v.get("execution_gap_pp"), None),
        ("Currency", c["currency"], None, None, None),
        ("Cells with allocations", None, None, c["assigned_leaf_count"], None),
        ("Cells with active usage", None, None, c["recorded_leaf_count"], None),
        ("Execution cells", None, None, c["leaf_count"], None),
        ("Current recorded planned cost", None, None, None, c["planned_cost"] if c["currency"] else None),
        ("Recorded actual cost", None, None, None, c["actual_cost"] if c["currency"] else None),
        ("Budget version", budget.get("title"), None, budget.get("version"), None),
        ("Budget partial scope", budget.get("partial"), None, None, None),
        ("Approved budget", None, None, None, b.get("budget_cost")),
        ("Matched plan minus budget", None, None, None, b.get("plan_change")),
        ("Budget minus matched actual (not savings)", None, None, None, b.get("unspent_budget")),
        ("Outside-budget current plan", None, None, None, b.get("outside_budget_plan")),
        ("Outside-budget actual", None, None, None, b.get("outside_budget_actual")),
    ]
    sheet("Summary", ["Metric", "Text / date", "Percent", "Count / days / pp", "Money"],
          summary, money=(4,), percent=(2,))
    ws = sheet("Current WBS", ["Cell ID", "Parent ID", "Depth", "Code", "Activity", "Composite",
              "Local weight", "Included", "Progress", "Progress status", "Plan start", "Plan finish",
              "Plan status", "Actual start", "Actual finish", "Actual status", "Duration (workdays)",
              "Execution cells", "Allocated cells", "Usage cells", "Recorded plan cost", "Recorded actual cost"],
          ([r[k] for k in ("task_id", "parent_task_id", "depth", "code", "name", "composite", "weight",
             "include_in_progress", "progress", "progress_status", "planned_start", "planned_finish",
             "planned_schedule_status", "actual_start", "actual_finish", "actual_schedule_status",
             "duration", "leaf_count", "assigned_leaf_count", "recorded_leaf_count", "planned_cost", "actual_cost")]
           for r in report["wbs"]), money=(20,21), percent=(6,8))
    ws.freeze_panes = "F2"
    sheet("Resources", ["Code", "Resource", "Category", "Unit", "Planned quantity", "Actual quantity",
                        "Planned cost", "Actual cost"],
          ([r[k] for k in ("code", "name", "category", "unit", "planned_quantity", "actual_quantity",
                          "planned_cost", "actual_cost")] for r in report["resources"]), money=(6,7), quantity=(4,5))
    if report["variance"]:
        sheet("Frozen physical variance", ["Code", "Activity", "Cell ID", "Parent ID", "Depth", "Project weight",
              "Baseline planned", "Current planned", "Actual", "Net deficit (pp)", "Plan shift (pp)",
              "Execution gap (pp)", "Gross deficit (pp)", "Gross surplus (pp)", "Scope status"],
              ([r[k] for k in ("code", "name", "task_id", "parent_task_id", "depth", "weight",
                "baseline_percent", "current_percent", "actual_percent", "net_gap_pp", "plan_shift_pp",
                "execution_gap_pp", "gross_behind_pp", "gross_ahead_pp", "scope_status")]
               for r in report["variance"]["rows"]), percent=(5,6,7,8))
    if report["budget_comparison"]:
        sheet("Frozen budget scope", ["Code", "Activity", "Cell ID", "Parent ID", "Approved budget",
              "Matched plan", "Matched actual", "Plan minus budget", "Budget minus matched actual"],
              ([r[k] for k in ("code", "name", "task_id", "parent_task_id", "budget_cost",
               "matched_plan_cost", "matched_actual_cost", "plan_change", "unspent_budget")]
               for r in report["budget_comparison"]["cells"]), money=(4,5,6,7,8))
    notes = [
        ["Basis", "Latest accepted versions, recorded values as of the UTC data date. No forecast scenario saved."],
        ["Physical", "Planned progress assumes uniform working-day loading. Frozen weights differ from live weights if edited."],
        ["Costs", "Recorded allocations and non-voided usage only; unallocated scope is not free."],
        ["Costs", "Budget minus actual is not savings or earned-value cost variance."],
        ["Hierarchy", "Summary rows include descendants. Do not sum summary and leaf rows together."],
        ["Excel precision", "Money and quantities beyond 15 significant digits are exact decimal text. Blank means unavailable."],
        ["Scope", f'Allocated cells: {c["assigned_leaf_count"]}/{c["leaf_count"]}. Active usage cells: {c["recorded_leaf_count"]}/{c["leaf_count"]}.'],
    ]
    for kind in ("weight_issues", "current_issues", "actual_issues", "warnings"):
        for problem in (report["variance"] or {}).get(kind, []):
            notes.append([kind, f'{problem["code"]}; cell {problem.get("task_id") or "project"}'])
    sheet("Notes", ["Topic", "Explanation"], notes)
    book["Notes"].column_dimensions["B"].width = 95
    for row in book["Notes"].iter_rows(min_row=2):
        row[1].alignment = Alignment(wrap_text=True, vertical="top")
        book["Notes"].row_dimensions[row[1].row].height = 36
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


@router.get("")
def management_report(project_id: int, db: Session = Depends(get_db)):
    return load_report(db, project_id)


@router.get("/excel")
def management_report_excel(project_id: int,
                            expected_digest: str = Query(pattern=r"^[a-f0-9]{64}$"),
                            db: Session = Depends(get_db)):
    report = load_report(db, project_id)
    if report["digest"] != expected_digest:
        raise HTTPException(409, "Report changed; refresh before exporting.")
    # Release the read transaction; workbook serialization needs no live DB rows.
    db.rollback()
    return Response(make_workbook(report),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="IPMCS-project-{project_id}-report.xlsx"'})
