"""Non-overlapping physical variance and conditional schedule sensitivity.

The physical unit is percentage points of the whole project's frozen weight.
Calendar slippage and forecast sensitivities are separate, non-additive
diagnostics, not causal allocation of the project's delay.
"""
from collections import defaultdict
from datetime import date, timedelta
from math import fsum

from baseline_service import compare_snapshot
from progress_curve_service import effective_weights, progress_inputs, working_count
from cell_service import leaf_schedule
from forecast_service import calculate_forecast


def planned_percent(start, finish, day, weekdays):
    before = working_count(start.toordinal() - 1, weekdays)
    end = working_count(finish.toordinal(), weekdays)
    current = working_count(day.toordinal(), weekdays)
    return 100 * min(1, max(0, (current - before) / (end - before)))


def cellular_variance(baseline, cells, day):
    snapshot = baseline.snapshot
    (base, revised, _, _, actual, weight_issues, current_issues,
     actual_issues, warnings) = progress_inputs(baseline, cells, day)
    weights, _ = effective_weights(snapshot)
    weekdays = snapshot["working_weekdays"]
    rows = snapshot["activities"]  # validated parent-before-child baseline order
    live = {task.id: task for task in cells.tasks}
    actual_values = {r["task_id"]: r["progress"] for r in actual["leaves"]} if actual else {}
    comparison = compare_snapshot(snapshot, cells.tasks)
    dates = {r["task_id"]: r for r in comparison["rows"]}
    children = defaultdict(list)
    totals = {}
    # Work in additive project contribution units, with no intermediate rounding.
    # Gross deficit/surplus are propagated independently, even within a mixed cell.
    keys = ("weight", "baseline", "current", "actual", "behind", "ahead")
    for row in rows:
        children[row["parent_task_id"]].append(row["task_id"])
    for row in reversed(rows):
        i = row["task_id"]
        if row["composite"]:
            totals[i] = {k: fsum(totals[c][k] for c in children[i]) for k in keys}
            continue
        w = weights.get(i, 0) if base is not None else 0
        b = c = a = 0.0
        if w:
            b = w * planned_percent(date.fromisoformat(row["planned_start"]),
                                    date.fromisoformat(row["planned_finish"]), day, weekdays) / 100
            if revised is not None:
                schedule = leaf_schedule(live[i])
                c = w * planned_percent(schedule.planned_start, schedule.planned_finish, day, weekdays) / 100
            if actual is not None:
                a = w * actual_values[i] / 100
        totals[i] = dict(zip(keys, (w, b, c, a, max(0, b-a), max(0, a-b))))
    project = {k: fsum(totals[i][k] for i in children[None]) for k in keys}
    physical = base is not None and actual is not None
    execution = revised is not None and actual is not None
    planning = base is not None and revised is not None

    def metrics(values):
        w, b, c, a = (values[k] for k in keys[:4])
        return {
            "weight": w if base is not None else None,
            "baseline_percent": b / w * 100 if w and base is not None else None,
            "current_percent": c / w * 100 if w and revised is not None else None,
            "actual_percent": a / w * 100 if w and actual is not None else None,
            "net_gap_pp": b-a if physical and w else None,
            "plan_shift_pp": b-c if planning and w else None,
            "execution_gap_pp": c-a if execution and w else None,
            "gross_behind_pp": values["behind"] if physical and w else None,
            "gross_ahead_pp": values["ahead"] if physical and w else None,
            "share_of_gross_behind": (100 * values["behind"] / project["behind"]
                                      if physical and w and project["behind"] > 1e-10 else None),
        }

    output = []
    for row in rows:
        i = row["task_id"]
        diff = dates.get(i, {})
        output.append({
            **{key: row[key] for key in ("task_id", "parent_task_id", "name", "code", "composite", "depth")},
            **metrics(totals[i]),
            "scope_status": diff.get("status", "invalid_hierarchy"),
            "planned_finish_slip_days": diff.get("planned_finish_variance"),
            "actual_finish_slip_days": (diff.get("actual_finish_variance")
                if diff.get("actual_finish") and date.fromisoformat(diff["actual_finish"]) <= day else None),
        })
    # Match the existing progress curve's displayed totals; detailed
    # additive values retain precision (independent display rounding).
    summary = metrics(project)
    summary.update(baseline_percent=base.at(day) if base else None,
                   current_percent=revised.at(day) if revised else None,
                   actual_percent=actual["actual_progress"] if actual else None)
    return {
        "baseline_version": baseline.version, "as_of_date": day,
        "summary": summary, "rows": output,
        "weight_issues": weight_issues, "current_issues": current_issues,
        "actual_issues": actual_issues, "warnings": warnings,
        "task_names": {r["task_id"]: f'{r["code"]} · {r["name"]}' for r in rows},
    }


SENSITIVITY_LIMIT = 20


def scenario_sensitivity(project, tasks, links, cells, open_counts, inputs, day,
                         baseline, project_release, result):
    """One changed assumption per rerun; never sum marginal finish improvements.

    Relax an entered release to the next calendar day (engine applies the
    working-day floor), or reduce an entered remaining duration by one
    working day. Preserve all other assumptions, actual events and links.
    """
    if result["status"] != "ready":
        return {"status": "blocked", "rows": [], "total_tests": 0}
    next_day = day + timedelta(days=1)
    candidates = []
    for i, setting in sorted(inputs.items()):
        if setting.remaining_days is not None and setting.remaining_days > 1:
            candidates.append((i, "remaining", setting.remaining_days, setting.remaining_days - 1))
        if setting.not_before is not None and setting.not_before > next_day:
            candidates.append((i, "release", setting.not_before, next_day))
    if project_release is not None and project_release > next_day:
        candidates.append((None, "release", project_release, next_day))
    changes = []
    for i, kind, before, after in candidates[:SENSITIVITY_LIMIT]:
        varied = inputs.copy()
        release = project_release
        if i is None:
            release = after
        else:
            field = "remaining_days" if kind == "remaining" else "not_before"
            varied[i] = varied[i].model_copy(update={field: after})
        alternative = calculate_forecast(project, tasks, links, cells, open_counts, varied,
                                         day, baseline, project_not_before=release)
        finish = alternative["forecast_finish"]
        changes.append({
            "task_id": i, "kind": kind, "from": before, "to": after,
            "finish": finish,
            "gain_calendar_days": (result["forecast_finish"] - finish).days if finish else None,
            "status": alternative["status"],
        })
    changes.sort(key=lambda r: (r["gain_calendar_days"] is None, -(r["gain_calendar_days"] or 0)))
    return {"status": "ready", "rows": changes, "total_tests": len(candidates),
            "limit": SENSITIVITY_LIMIT}
