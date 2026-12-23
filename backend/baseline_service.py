"""Pure, versioned schedule snapshots; no writes to the current plan or actuals."""
import hashlib
import json
from datetime import date

from calendar_service import (
    DEFAULT_WORKING_WEEKDAYS, count_working_days, project_day_from_planned_date,
)
from cell_service import CellSchedule, leaf_schedule
from network_service import calculate_network, hierarchy


def digest_of(value):
    return hashlib.sha256(json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()


def iso(value):
    return value.isoformat() if value is not None else None


def schedule_rows(tasks):
    """Iterative postorder rollup, including the shape of every cell's subtree."""
    by_id, children, order = hierarchy(tasks)
    if order is None:
        return None
    schedules, scopes, depths = {}, {}, {}
    for task_id in order:
        parent = by_id[task_id].parent_task_id
        depths[task_id] = 0 if parent is None else depths[parent] + 1
    for task_id in reversed(order):
        ids = children[task_id]
        schedules[task_id] = (
            CellSchedule.rollup([schedules[child] for child in ids])
            if ids else leaf_schedule(by_id[task_id])
        )
        scopes[task_id] = digest_of([(child, scopes[child]) for child in sorted(ids)])
    return by_id, children, order, schedules, scopes, depths


def issue(code, task_id=None, dependency_id=None):
    return {"code": code, "task_id": task_id, "dependency_id": dependency_id}


def link_snapshot(link):
    return {field: getattr(link, field) for field in (
        "id", "predecessor_task_id", "successor_task_id", "dependency_type", "lag_days",
    )}


def recorded_relationship_violated(link, rows):
    """Compare the same exclusive boundaries and lag used by the CPM engine."""
    p = rows[link.predecessor_task_id]
    s = rows[link.successor_task_id]
    p_event = p["finish_day"] + 1 if link.dependency_type[0] == "F" else p["start_day"]
    s_event = s["finish_day"] + 1 if link.dependency_type[1] == "F" else s["start_day"]
    return s_event < p_event + link.lag_days


def build_candidate(project, tasks, links, source):
    """Return a reviewable candidate or complete diagnostics, never a partial baseline."""
    if source not in ("recorded", "network"):
        raise ValueError("Invalid baseline source.")
    if not tasks:
        return None, [issue("baseline_empty")], []
    if project.start_date is None:
        return None, [issue("baseline_reference_required")], []
    shaped = schedule_rows(tasks)
    if shaped is None:
        return None, [issue("invalid_hierarchy")], []
    by_id, children, order, schedules, scopes, depths = shaped
    # Validate graph topology, including composite gates, for BOTH sources.
    # Recorded acceptance additionally checks the actual recorded dates
    # against every supported relationship instead of silently adopting CPM.
    network = calculate_network(project, tasks, links)
    warnings = list(network["warnings"])
    if network["status"] != "ready":
        return None, network["issues"] or [issue("baseline_invalid_plan")], warnings
    forecast = {row["task_id"]: row for row in network["activities"]}
    issues, rows = [], {}
    for task_id in order:
        task = by_id[task_id]
        schedule = schedules[task_id]
        projection = forecast[task_id]
        if source == "network":
            start, finish = projection["early_start_date"], projection["early_finish_date"]
            start_day, finish_day = projection["early_start_day"], projection["early_finish_day"]
            duration = projection["duration"]
            if start is None or finish is None:
                issues.append(issue("baseline_calendar_unavailable", task_id))
                continue
        else:
            start, finish = schedule.planned_start, schedule.planned_finish
            if schedule.planned_status != "complete":
                issues.append(issue("baseline_invalid_plan", task_id))
                continue
            start_day = project_day_from_planned_date(project.start_date, start)
            finish_day = project_day_from_planned_date(project.start_date, finish)
            if start_day is None or finish_day is None:
                issues.append(issue("baseline_working_boundary", task_id))
                continue
            duration = count_working_days(start, finish)
            if not children[task_id] and (
                (task.planned_start_day is not None and task.planned_start_day != start_day)
                or (task.planned_finish_day is not None and task.planned_finish_day != finish_day)
            ):
                warnings.append(issue("baseline_stored_offset_conflict", task_id))
        rows[task_id] = {
            "task_id": task_id,
            "parent_task_id": task.parent_task_id,
            "code": task.code,
            "name": task.name,
            "depth": depths[task_id],
            "scope": scopes[task_id],
            "composite": bool(children[task_id]),
            "weight": float(task.weight),
            "include_in_progress": bool(task.include_in_progress),
            "progress_type": "weighted" if children[task_id] else task.progress_type,
            "duration": duration,
            "planned_start": iso(start),
            "planned_finish": iso(finish),
            "start_day": start_day,
            "finish_day": finish_day,
            "total_float": projection["total_float"] if source == "network" else None,
            "critical": projection["critical"] if source == "network" else None,
            "contains_critical": projection["contains_critical"] if source == "network" else None,
        }
    if not issues and source == "recorded":
        for link in links:
            if recorded_relationship_violated(link, rows):
                issues.append(issue("baseline_link_conflict", dependency_id=link.id))
    if issues:
        return None, issues, warnings
    # These calendar settings reflect the *effective* current engine, not
    # inactive project holiday/weekday settings. All dates remain Gregorian.
    snapshot = {
        "format_version": 1,
        "project_id": project.id,
        "project_code": project.code,
        "project_name": project.name,
        "source": source,
        "reference_date": iso(project.start_date),
        "working_weekdays": list(DEFAULT_WORKING_WEEKDAYS),
        "planned_start": min(row["planned_start"] for row in rows.values()),
        "planned_finish": max(row["planned_finish"] for row in rows.values()),
        "activities": list(rows.values()),
        "dependencies": [link_snapshot(link) for link in links],
        "critical_dependency_ids": network["critical_dependency_ids"] if source == "network" else [],
        "warnings": warnings,
    }
    snapshot["duration"] = count_working_days(
        date.fromisoformat(snapshot["planned_start"]), date.fromisoformat(snapshot["planned_finish"]),
    )
    return snapshot, [], warnings


def compare_snapshot(snapshot, tasks):
    """Compare accepted dates to current RECORDED dates, not a fresh CPM run.

    Missing/invalid dates and changed hierarchy are not treated as zero
    variance. Calendar-day signed differences are not working-day float.
    """
    shaped = schedule_rows(tasks)
    if shaped is None:
        return {"status": "invalid_hierarchy", "rows": [], "new_tasks": []}
    by_id, children, order, schedules, scopes, depths = shaped
    baseline_ids = {row["task_id"] for row in snapshot["activities"]}
    comparisons = []
    for row in snapshot["activities"]:
        task_id = row["task_id"]
        task = by_id.get(task_id)
        if task is None:
            comparisons.append({"task_id": task_id, "status": "missing"})
            continue
        schedule = schedules[task_id]
        changed = (
            row["parent_task_id"] != task.parent_task_id or row["scope"] != scopes[task_id]
        )
        plan_valid = schedule.planned_status == "complete"
        actual_valid = schedule.actual_status == "complete"
        baseline_finish = date.fromisoformat(row["planned_finish"])
        comparisons.append({
            "task_id": task_id,
            "status": "scope_changed" if changed else "matched",
            "current_name": task.name,
            "current_code": task.code,
            "current_planned_start": iso(schedule.planned_start),
            "current_planned_finish": iso(schedule.planned_finish),
            "current_duration": count_working_days(schedule.planned_start, schedule.planned_finish) if plan_valid else None,
            "current_plan_status": schedule.planned_status,
            "actual_start": iso(schedule.actual_start),
            "actual_finish": iso(schedule.actual_finish),
            "actual_status": schedule.actual_status,
            "planned_finish_variance": (schedule.planned_finish - baseline_finish).days if not changed and plan_valid else None,
            "actual_finish_variance": (schedule.actual_finish - baseline_finish).days if not changed and actual_valid else None,
        })
    return {
        "status": "ready", "rows": comparisons,
        "new_tasks": [
            {"task_id": i, "code": by_id[i].code, "name": by_id[i].name,
             "parent_task_id": by_id[i].parent_task_id, "depth": depths[i]}
            for i in order if i not in baseline_ids
        ],
    }
