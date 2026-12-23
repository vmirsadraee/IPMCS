"""Baseline-weighted time-phased physical progress (read-only calculations).

Planned percentages assume uniform distribution by working day, NOT an
approved quantity loading. Actuals are explicit snapshots of recorded
values, never reconstructed from mutable task/quantity history.
"""
from bisect import bisect_right
from collections import defaultdict
from datetime import date
from math import isfinite

from baseline_service import digest_of
from calendar_service import DEFAULT_WORKING_WEEKDAYS
from cell_service import leaf_schedule


def issue(code, task_id=None):
    return {"code": code, "task_id": task_id}


def effective_weights(snapshot):
    """Propagate project-relative weight down participating cells.

    A draft sibling total cannot be normalized silently. Excluded and
    zero-weight subtrees contribute no project physical progress.
    """
    children = defaultdict(list)
    for row in snapshot["activities"]:
        children[row["parent_task_id"]].append(row)
    weights, issues = {}, []
    stack = [(None, 100.0)]
    while stack:
        parent, contribution = stack.pop()
        members = [r for r in children[parent] if r["include_in_progress"]]
        total = round(sum(r["weight"] for r in members), 3)
        if total != 100:
            issues.append({**issue("weights_incomplete", parent), "total": total})
            continue
        for row in reversed(members):
            share = contribution * row["weight"] / 100
            if share <= 0:
                continue
            if row["composite"]:
                stack.append((row["task_id"], share))
            else:
                weights[row["task_id"]] = share
    if not weights and not issues:
        issues.append(issue("no_weighted_leaves"))
    return weights, issues


def working_count(ordinal, weekdays):
    """Working days through the given Gregorian ordinal (0001-01-01 Mon)."""
    weeks, remainder = divmod(ordinal, 7)
    return weeks * len(weekdays) + sum(day in weekdays for day in range(remainder))


class LinearCurve:
    """Piecewise-linear cumulative working-day curve via slope-change events."""

    def __init__(self, intervals, weekdays):
        self.weekdays = frozenset(weekdays)
        events = defaultdict(float)
        for start, finish, weight in intervals:
            before = working_count(start.toordinal() - 1, self.weekdays)
            end = working_count(finish.toordinal(), self.weekdays)
            if end <= before:
                raise ValueError("No working days in plan interval.")
            rate = weight / (end - before)
            events[before] += rate
            events[end] -= rate

        self.bounds = sorted(events)
        self.values, self.rates = [], []
        value = rate = 0.0
        previous = self.bounds[0] if self.bounds else 0
        for point in self.bounds:
            value += rate * (point - previous)
            rate += events[point]
            self.values.append(value)
            self.rates.append(rate)
            previous = point

    def at(self, day):
        count = working_count(day.toordinal(), self.weekdays)
        index = bisect_right(self.bounds, count) - 1
        if index < 0:
            return 0.0
        if index == len(self.bounds) - 1:
            return 100.0
        value = self.values[index] + self.rates[index] * (count - self.bounds[index])
        return round(min(100.0, max(0.0, value)), 2)


def progress_inputs(baseline, cells, observed_day):
    """Create baseline/current curve inputs and a reviewable live observation.

    Scope must match exactly, and actual method of every participating leaf
    must match its frozen method. Current weights are not silently substituted.
    """
    snapshot = baseline.snapshot
    rows = {r["task_id"]: r for r in snapshot["activities"]}
    weights, weight_issues = effective_weights(snapshot)
    weekdays = snapshot["working_weekdays"]
    baseline_intervals = [
        (date.fromisoformat(rows[i]["planned_start"]), date.fromisoformat(rows[i]["planned_finish"]), weight)
        for i, weight in weights.items()
    ]
    baseline_curve = None if weight_issues else LinearCurve(baseline_intervals, weekdays)
    current_intervals = []
    current_issues, actual_issues, warnings = [], [], []
    actual = None
    current = {task.id: task for task in cells.tasks}
    scope_equal = current.keys() == rows.keys() and all(
        current[i].parent_task_id == row["parent_task_id"] for i, row in rows.items()
    )
    if not scope_equal:
        current_issues.append(issue("scope_changed"))
        actual_issues.append(issue("scope_changed"))
    if weight_issues or not scope_equal:
        return baseline_curve, None, baseline_intervals, [], None, weight_issues, current_issues, actual_issues, warnings

    if any(round(float(current[i].weight), 3) != row["weight"]
           or bool(current[i].include_in_progress) != row["include_in_progress"]
           for i, row in rows.items()):
        warnings.append(issue("frozen_weights_used"))

    # Planned progress uses recorded dates with the frozen calendar. This
    # milestone's effective calendar is the simple Saturday-Thursday week.
    if tuple(sorted(weekdays)) != tuple(sorted(DEFAULT_WORKING_WEEKDAYS)):
        current_issues.append(issue("calendar_changed"))

    values = []
    for task_id, weight in weights.items():
        task, frozen = current[task_id], rows[task_id]
        schedule = leaf_schedule(task)
        if schedule.planned_status != "complete":
            current_issues.append(issue("current_plan_invalid", task_id))
        else:
            current_intervals.append((schedule.planned_start, schedule.planned_finish, weight))

        if task.progress_type != frozen["progress_type"]:
            actual_issues.append(issue("method_changed", task_id))
            continue
        row = {"task_id": task_id, "weight": weight, "method": task.progress_type}
        if task.progress_type == "manual":
            progress = float(task.progress)
        elif task.progress_type == "quantity":
            quantity = cells.quantities.get(task_id)
            planned = float(quantity.planned_quantity) if quantity else 0
            actual_quantity = float(quantity.actual_quantity) if quantity else 0
            if not isfinite(planned) or not isfinite(actual_quantity) or planned <= 0 or actual_quantity < 0:
                actual_issues.append(issue("quantity_unavailable", task_id))
                continue
            progress = min(100, actual_quantity / planned * 100)
            row.update(planned_quantity=planned, actual_quantity=actual_quantity, unit=quantity.unit)
        else:
            actual_issues.append(issue("method_unsupported", task_id))
            continue
        if not isfinite(progress) or not 0 <= progress <= 100:
            actual_issues.append(issue("actual_invalid", task_id))
            continue
        values.append({**row, "progress": progress})

    if not actual_issues:
        total = round(min(100, max(0, sum(row["weight"] * row["progress"] / 100 for row in values))), 2)
        actual = {
            "format_version": 1, "baseline_digest": baseline.digest,
            "observed_on": observed_day.isoformat(), "actual_progress": total,
            "leaves": values,
        }
    current_curve = None if current_issues else LinearCurve(current_intervals, weekdays)
    if actual and any(row["method"] == "quantity" for row in values):
        warnings.append(issue("quantity_targets_live"))
    return (baseline_curve, current_curve, baseline_intervals, current_intervals if current_curve else [],
            actual, weight_issues, current_issues, actual_issues, warnings)


def sampled_dates(intervals, observed_day, observations, maximum=240):
    """Bound temporal sampling without enumerating enormous date ranges."""
    dates = [observed_day, *[row.observed_on for row in observations]]
    for start, finish, _ in intervals:
        dates.extend((start, finish))
    first = max(1, min(day.toordinal() for day in dates) - 1)
    last = max(day.toordinal() for day in dates)
    count = last - first + 1
    step = max(1, (count - 1 + maximum - 2) // (maximum - 1))
    ordinals = set(range(first, last + 1, step))
    ordinals.update((last, observed_day.toordinal()))
    return [date.fromordinal(n) for n in sorted(ordinals)], step > 1


def curve_response(baseline, cells, observed_day, observations):
    (plan, current, base_intervals, current_intervals, actual,
     weight_issues, current_issues, actual_issues, warnings) = progress_inputs(baseline, cells, observed_day)
    # Include the entire accepted interval even if weights are incomplete.
    bounds = [(date.fromisoformat(baseline.snapshot["planned_start"]),
               date.fromisoformat(baseline.snapshot["planned_finish"]), 0)]
    dates, sampled = sampled_dates(base_intervals + current_intervals + bounds, observed_day, observations)
    history = [{
        "id": row.id, "observed_at": row.observed_at.isoformat() + "Z",
        "date": row.observed_on.isoformat(), "progress": row.actual_progress, "note": row.note,
    } for row in observations]
    latest = {row["date"]: row for row in history}  # ordered by timestamp then id
    base_today = plan.at(observed_day) if plan else None
    current_today = current.at(observed_day) if current else None
    live = actual["actual_progress"] if actual else None
    if actual is not None:
        actual["previous_observation_id"] = observations[-1].id if observations else None
    return {
        "baseline_version": baseline.version,
        "as_of_date": observed_day.isoformat(),
        "method": "uniform_working_day",
        "sampled": sampled,
        "points": [
            {"date": day.isoformat(), "baseline": plan.at(day) if plan else None,
             "current": current.at(day) if current else None}
            for day in dates
        ],
        "observations": list(latest.values()),
        "history": list(reversed(history)),
        "baseline_today": base_today, "current_today": current_today, "actual_today": live,
        "variance": round(live - base_today, 2) if live is not None and base_today is not None else None,
        "review_digest": digest_of(actual) if actual else None,
        "live_leaves": actual["leaves"] if actual else [],
        "weight_issues": weight_issues, "current_issues": current_issues,
        "actual_issues": actual_issues, "warnings": warnings,
        "task_names": {i: f'{row["code"]} · {row["name"]}' for i, row in
                       ((r["task_id"], r) for r in baseline.snapshot["activities"])},
    }
