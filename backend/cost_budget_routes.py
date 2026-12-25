"""Immutable resource-budget versions and exact recorded-cost comparisons."""
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, defer

from baseline_service import digest_of
from database import get_db
from models import ProjectCostBaseline
from resource_routes import Input, begin, load_resource_snapshot, amount_text, now

router = APIRouter(prefix="/api/projects/{project_id}/cost-budgets")


class AcceptBudget(Input):
    title: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=2000)
    expected_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_latest_version: int = Field(ge=0, strict=True)
    allow_partial: bool = Field(default=False, strict=True)


def cents(value):
    """Parse server-generated fixed 2-place decimal text without float or Decimal rounding."""
    return int(value.replace(".", ""))


def candidate(data):
    resources = {r["id"]: r for r in data["resources"]}
    cells = [{k: c[k] for k in ("task_id", "parent_task_id", "code", "name",
                               "composite", "execution_leaf")} for c in data["cells"]]
    plans = []
    # Exclude mutable usage, progress, timestamps and allocation row IDs from the digest.
    # An allocation deleted/recreated for the same stable cell/resource is the same scope.
    for p in sorted(data["plans"], key=lambda p: (p["task_id"], p["resource_id"])):
        r = resources[p["resource_id"]]
        plans.append({**{k: p[k] for k in ("task_id", "resource_id", "quantity", "rate", "planned_cost")},
                      "resource": {k: r[k] for k in ("code", "name", "unit", "category")}})
    covered = {p["task_id"] for p in plans}
    missing = [c["task_id"] for c in cells if c["execution_leaf"] and c["task_id"] not in covered]
    placeholders = [c["task_id"] for c in cells if not c["execution_leaf"] and not c["composite"]]
    return {"schema_version": 1, "currency": data["currency"], "cells": cells, "plans": plans,
            "budget_cost": data["summary"]["planned_cost"],
            "leaf_count": data["summary"]["leaf_count"], "covered_leaf_count": len(covered),
            "missing_task_ids": missing, "placeholder_task_ids": placeholders,
            "partial": bool(missing or placeholders)}


def latest(db, project_id):
    return db.query(func.max(ProjectCostBaseline.version)).filter_by(project_id=project_id).scalar() or 0


def header(row):
    return {k: getattr(row, k) for k in ("version", "title", "reason", "digest")} | {
        "accepted_at": row.accepted_at.isoformat() + "Z"}


@router.get("")
def list_budgets(project_id: int, db: Session = Depends(get_db)):
    begin(db, project_id)
    rows = db.query(ProjectCostBaseline).options(defer(ProjectCostBaseline.snapshot)).filter_by(
        project_id=project_id).order_by(ProjectCostBaseline.version.desc()).all()
    return [header(r) for r in rows]


@router.get("/preview")
def preview_budget(project_id: int, db: Session = Depends(get_db)):
    begin(db, project_id)
    snapshot = candidate(load_resource_snapshot(db, project_id))
    ready = bool(snapshot["currency"] and snapshot["plans"])
    return {"snapshot": snapshot, "digest": digest_of(snapshot) if ready else None,
            "latest_version": latest(db, project_id), "status": "ready" if ready else "blocked"}


@router.post("", status_code=201)
def accept_budget(project_id: int, payload: AcceptBudget, db: Session = Depends(get_db)):
    try:
        begin(db, project_id, True)
        version = latest(db, project_id)
        if version != payload.expected_latest_version:
            raise HTTPException(409, "Budget versions changed. Review a new preview.")
        snap = candidate(load_resource_snapshot(db, project_id))
        if not snap["currency"] or not snap["plans"] or digest_of(snap) != payload.expected_digest:
            raise HTTPException(409, "Cost plan changed or is empty. Review a new preview.")
        if snap["partial"] and not payload.allow_partial:
            raise HTTPException(409, "Explicit acknowledgement of the incomplete budget scope is required.")
        if version and db.query(ProjectCostBaseline.digest).filter_by(
            project_id=project_id, version=version).scalar() == payload.expected_digest:
            raise HTTPException(409, "This cost plan is already the latest accepted budget.")
        row = ProjectCostBaseline(project_id=project_id, version=version + 1,
                                  title=payload.title, reason=payload.reason, accepted_at=now(),
                                  digest=payload.expected_digest, snapshot=snap)
        db.add(row)
        db.flush()
        result = header(row)
        db.commit()
        return result
    except HTTPException:
        db.rollback()
        raise
    except (IntegrityError, OperationalError) as exc:
        db.rollback()
        raise HTTPException(409, "Budget could not be accepted. Review again and retry.") from exc


def comparison_amounts(budget, planned, actual):
    return {"budget_cost": amount_text(budget, 2), "matched_plan_cost": amount_text(planned, 2),
            "matched_actual_cost": amount_text(actual, 2),
            "plan_change": amount_text(planned - budget, 2),
            "unspent_budget": amount_text(budget - actual, 2)}


def compare_budget(snapshot, data):
    """Compare matching cell/resource pairs, and separately report all unmatched scope.

    Freeze the hierarchy used for rollup; changing a cell's parent does not
    retroactively transfer its approved budget. Neither physical weight nor
    progress affects these totals.
    """
    if snapshot["currency"] != data["currency"]:
        raise HTTPException(409, "Cost currency differs from accepted budget.")
    key = lambda p: (p["task_id"], p["resource_id"])
    current = {key(p): p for p in data["plans"]}
    frozen = {key(p): p for p in snapshot["plans"]}
    cells = {c["task_id"]: c for c in snapshot["cells"]}
    live_cells = {c["task_id"]: c for c in data["cells"]}
    live_resource = {r["id"]: r for r in data["resources"]}
    direct = defaultdict(lambda: [0, 0, 0])
    details = []
    removed = 0
    for pair, p in frozen.items():
        live = current.get(pair)
        # Catalog identities referenced by any budget cannot be deleted or
        # repurposed; labels may be corrected. Detect inconsistent legacy data.
        r = live_resource.get(p["resource_id"])
        if r is None or any(r[k] != p["resource"][k] for k in ("code", "category", "unit")):
            raise HTTPException(409, "Frozen resource identity is no longer valid.")
        budget = cents(p["planned_cost"])
        planned = cents(live["planned_cost"]) if live else 0
        actual = cents(live["actual_cost"]) if live else 0
        for i, v in enumerate((budget, planned, actual)):
            direct[p["task_id"]][i] += v
        removed += live is None
        details.append({**p, "current_quantity": live["quantity"] if live else None,
                        "current_rate": live["rate"] if live else None,
                        "actual_quantity": live["actual_quantity"] if live else None,
                        "allocation_removed": live is None,
                        **comparison_amounts(budget, planned, actual)})
    unmatched = []
    extra_plan = extra_actual = 0
    for pair, p in current.items():
        if pair not in frozen:
            extra_plan += cents(p["planned_cost"])
            extra_actual += cents(p["actual_cost"])
            unmatched.append({**p, "cell": live_cells[p["task_id"]],
                              "resource": live_resource[p["resource_id"]]})
    # snapshot ordering is validated preorder from resource_snapshot.
    rollups = {}
    totals = [0, 0, 0]
    for c in reversed(snapshot["cells"]):
        i = c["task_id"]
        row = direct[i]
        rollups[i] = comparison_amounts(*row)
        parent = c["parent_task_id"]
        dest = direct[parent] if parent is not None else totals
        for j, v in enumerate(row):
            dest[j] += v
    # Compare hierarchy separately from resource-pair matching.
    shape_changed = sum(
        i not in live_cells or any(c[k] != live_cells[i][k] for k in ("parent_task_id", "execution_leaf", "composite"))
        for i, c in cells.items())
    new_cells = len(live_cells.keys() - cells.keys())
    if (totals[0] != cents(snapshot["budget_cost"]) or
            totals[1] + extra_plan != cents(data["summary"]["planned_cost"]) or
            totals[2] + extra_actual != cents(data["summary"]["actual_cost"])):
        raise HTTPException(409, "Cost comparison does not reconcile with recorded totals.")
    return {"summary": {**comparison_amounts(*totals),
                        "current_plan_cost": data["summary"]["planned_cost"],
                        "actual_cost": data["summary"]["actual_cost"],
                        "outside_budget_plan": amount_text(extra_plan, 2),
                        "outside_budget_actual": amount_text(extra_actual, 2)},
            "cells": [{**c, **rollups[c["task_id"]]} for c in snapshot["cells"]],
            "allocations": details, "outside_budget": unmatched,
            "removed_allocation_count": removed, "changed_cell_count": shape_changed,
            "new_cell_count": new_cells, "current_coverage": data["summary"]}


@router.get("/{version}")
def inspect_budget(project_id: int, version: int, db: Session = Depends(get_db)):
    begin(db, project_id)
    row = db.query(ProjectCostBaseline).filter_by(project_id=project_id, version=version).first()
    if row is None:
        raise HTTPException(404, "Cost budget not found.")
    if digest_of(row.snapshot) != row.digest:
        raise HTTPException(409, "Cost budget integrity check failed.")
    data = load_resource_snapshot(db, project_id)
    return {**header(row), "snapshot": row.snapshot, "data_date": data["data_date"],
            "comparison": compare_budget(row.snapshot, data)}
