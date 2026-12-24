"""Read-only, retained-logic forecast using fixed actual events and remaining work.

An unfinished leaf has one future work variable. Its finish is exclusive.
Started leaves retain a fixed actual start; completed leaves have two fixed
events. Summary FS gates preserve cellular scope without expanding leaf pairs.
"""
from datetime import date, timedelta
from graphlib import CycleError, TopologicalSorter

from calendar_service import (
    count_working_days, date_from_working_day_offset, working_day_offset_from_date,
)
from cell_service import leaf_schedule
from network_service import PrecedenceGraph, duration_for, hierarchy
from baseline_service import issue


class ForecastGraph:
    """Expressions are (node, offset); all constraints are lower bounds."""
    def __init__(self):
        self.lower, self.fixed, self.edges = {}, {}, {}

    def node(self, key, lower, fixed=False):
        self.lower[key] = lower
        self.edges[key] = []
        if fixed:
            self.fixed[key] = lower
        return key, 0

    def add(self, source, target, lag=0, dependency_id=None):
        p, a = source
        s, b = target
        self.edges[p].append((s, lag + a - b, dependency_id))

    def solve(self, work_ends):
        prerequisites = {node: [] for node in self.lower}
        for p, edges in self.edges.items():
            for s, _, _ in edges:
                prerequisites[s].append(p)
        try:
            order = list(TopologicalSorter(prerequisites).static_order())
        except CycleError:
            return None, [issue("network_cycle")]
        early = self.lower.copy()
        conflicts = []
        for p in order:
            for s, lag, link in self.edges[p]:
                bound = early[p] + lag
                if s in self.fixed:
                    if bound > self.fixed[s]:
                        conflicts.append(issue("actual_link_conflict", s[1], link))
                else:
                    early[s] = max(early[s], bound)
        if conflicts:
            return None, conflicts
        horizon = max(early[node] + offset for node, offset in work_ends)
        late = {node: self.fixed.get(node, horizon) for node in order}
        for node, offset in work_ends:
            if node not in self.fixed:
                late[node] = min(late[node], horizon - offset)
        for p in reversed(order):
            if p not in self.fixed:
                for s, lag, _ in self.edges[p]:
                    late[p] = min(late[p], late[s] - lag)
        return (early, late, horizon), []


def calculate_forecast(project, tasks, links, cells, open_counts, inputs, data_date, baseline=None, project_not_before=None):
    """No mutation. Return editable input rows even when the forecast is blocked."""
    by_id, children, order = hierarchy(tasks)
    result = {
        "status": "blocked", "data_date": data_date, "reference_date": project.start_date,
        "forecast_finish": None, "current_plan_finish": None,
        "baseline_version": baseline.version if baseline else None,
        "baseline_finish": baseline.planned_finish if baseline else None,
        "finish_variance_days": None, "activities": [], "issues": [], "warnings": [],
        "project_not_before": project_not_before, "requires_project_release": False,
        "dependencies": [{"id": link.id, "predecessor_task_id": link.predecessor_task_id,
                          "successor_task_id": link.successor_task_id, "dependency_type": link.dependency_type,
                          "lag_days": link.lag_days} for link in links],
    }
    issues, warnings = result["issues"], result["warnings"]
    if order is None:
        issues.append(issue("invalid_hierarchy"))
        return result
    if not order:
        result["status"] = "empty"
        return result
    if not links:
        warnings.append(issue("no_dependencies"))

    ref = project.start_date
    if ref is None:
        issues.append(issue("no_reference"))

    # Offset of first working day on or after any requested calendar date.
    # This avoids iterating through long dates and never changes stored dates.
    def at_or_after(day):
        return count_working_days(ref, day - timedelta(days=1)) if day > ref else 0

    def actual_offset(day, task_id):
        if day is None or ref is None:
            return None
        try:
            if day > data_date:
                issues.append(issue("future_actual", task_id))
                return None
            return working_day_offset_from_date(ref, day)
        except ValueError:
            issues.append(issue("actual_working_boundary", task_id))
            return None

    floor = at_or_after(data_date + timedelta(days=1)) if ref else 0
    rows, plans, depth = {}, {}, {}
    effective_release = {}
    starts, finishes = {}, {}
    leaf_work = {}
    graph = ForecastGraph()

    # Build leaf inputs and summary actual envelopes bottom-up. A composite
    # never receives an independent duration or progress-derived work.
    for i in order:
        depth[i] = 0 if by_id[i].parent_task_id is None else depth[by_id[i].parent_task_id] + 1
    for i in reversed(order):
        task = by_id[i]
        settings = inputs.get(i)
        override = settings.remaining_days if settings else None
        release = settings.not_before if settings else None
        row = {
            "task_id": i, "code": task.code, "name": task.name, "depth": depth[i],
            "composite": bool(children[i]), "actual_start": None, "actual_finish": None,
            "state": "not_started", "remaining_days": None, "duration_source": None,
            "entered_remaining_days": override, "not_before": release,
            "requires_release": False, "open_constraints": open_counts.get(i, 0),
            "planned_start": None, "planned_finish": None,
            "forecast_start": None, "forecast_finish": None, "work_start": None,
            "total_float": None, "critical": None, "contains_critical": False,
        }
        rows[i] = row
        if children[i]:
            members = [rows[c] for c in children[i]]
            actual_starts = [r["actual_start"] for r in members if r["actual_start"] is not None]
            row["actual_start"] = min(actual_starts, default=None)
            if all(r["state"] == "complete" for r in members):
                row.update(state="complete", actual_finish=max(r["actual_finish"] for r in members))
            elif actual_starts:
                row["state"] = "in_progress"
            if all(r["planned_start"] is not None and r["planned_finish"] is not None for r in members):
                row["planned_start"] = min(r["planned_start"] for r in members)
                row["planned_finish"] = max(r["planned_finish"] for r in members)
            if override is not None:
                issues.append(issue("summary_duration_override", i))
            if task.actual_start is not None or task.actual_finish is not None:
                warnings.append(issue("legacy_summary_actual_ignored", i))
        else:
            plan = leaf_schedule(task)
            plans[i] = plan
            row.update(actual_start=plan.actual_start, actual_finish=plan.actual_finish,
                       state=plan.actual_status, planned_start=plan.planned_start,
                       planned_finish=plan.planned_finish if plan.planned_status == "complete" else None)
            if plan.actual_status in ("invalid", "incomplete"):
                issues.append(issue("invalid_actual", i))
            if task.progress_type == "weighted":
                issues.append(issue("empty_summary", i))
            progress = cells.result(task).progress
            # A reported physical advance is not a date or an estimate.
            qty = cells.quantities.get(i)
            has_measurement = (progress is not None and progress > 0) or (
                task.progress_type == "quantity" and qty is not None and float(qty.actual_quantity) > 0
            )
            if plan.actual_start is None and (has_measurement or task.status in ("in_progress", "completed")):
                issues.append(issue("missing_actual_start", i))
            if task.status == "completed" and plan.actual_finish is None:
                issues.append(issue("missing_actual_finish", i))
            if plan.actual_status == "complete":
                row["remaining_days"] = 0
                if progress is not None and progress < 100:
                    warnings.append(issue("completed_progress_differs", i))
                if override is not None:
                    issues.append(issue("completed_override", i))
            elif plan.actual_status == "in_progress":
                row.update(remaining_days=override, duration_source="estimate" if override is not None else None)
                if override is None:
                    issues.append(issue("remaining_required", i))
                if progress == 100:
                    warnings.append(issue("progress_not_finish", i))
            elif plan.actual_status == "not_started":
                duration, source, problem = duration_for(task)
                row["remaining_days"] = override if override is not None else duration
                row["duration_source"] = "estimate" if override is not None else source
                if problem and override is None:
                    issues.append(issue(problem, i))
                if plan.planned_status == "invalid":
                    warnings.append(issue("stored_plan_conflict", i))
                if task.planned_start is not None and plan.planned_start is None:
                    issues.append(issue("invalid_planned_start", i))
            for day in (plan.actual_start, plan.actual_finish):
                actual_offset(day, i)

        if row["state"] == "complete":
            if release is not None:
                issues.append(issue("completed_override", i))
            if row["open_constraints"]:
                warnings.append(issue("completed_open_constraint", i))
        else:
            row["requires_release"] = task.status == "on_hold" or bool(row["open_constraints"])
            if row["requires_release"]:
                if release is None:
                    issues.append(issue("release_required", i))
                else:
                    warnings.append(issue("conditional_release", i))
            if release is not None and release <= data_date:
                issues.append(issue("release_not_future", i))

    result["activities"] = [rows[i] for i in order]
    unfinished = any(rows[i]["state"] != "complete" for i in children[None])
    result["requires_project_release"] = unfinished and project.status == "on_hold"
    if result["requires_project_release"]:
        if project_not_before is None:
            issues.append(issue("project_release_required"))
        else:
            warnings.append(issue("project_conditional_release"))
    if project_not_before is not None:
        if not unfinished:
            issues.append(issue("project_completed_override"))
        elif project_not_before <= data_date:
            issues.append(issue("release_not_future"))
        elif ref is not None:
            floor = max(floor, at_or_after(project_not_before))
    if all(rows[i]["planned_finish"] is not None for i in children[None]):
        result["current_plan_finish"] = max(rows[i]["planned_finish"] for i in children[None])

    same_scope = True
    if baseline:
        same_scope = {r["task_id"]: r["parent_task_id"] for r in baseline.snapshot["activities"]} == {
            i: by_id[i].parent_task_id for i in order
        }
        if not same_scope:
            warnings.append(issue("baseline_scope_changed"))
        if baseline.snapshot["reference_date"] != (ref.isoformat() if ref else None):
            warnings.append(issue("baseline_reference_changed"))

    # Validate relationships using the same domain restrictions as the CPM.
    for link in links:
        p, s = link.predecessor_task_id, link.successor_task_id
        if (p not in by_id or s not in by_id or p == s or
                link.dependency_type not in ("FS", "SS", "FF", "SF") or
                type(link.lag_days) is not int or link.lag_days < 0):
            issues.append(issue("invalid_dependency", dependency_id=link.id))
        elif (children[p] or children[s]) and link.dependency_type != "FS":
            issues.append(issue("unsupported_summary_relation", dependency_id=link.id))
    topology = PrecedenceGraph(children, order, {i: 1 for i in order if not children[i]})
    for link in links:
        topology.add_relationship(link, children, by_id)
    if topology.topological_order() is None:
        issues.append(issue("network_cycle"))
    if issues:
        return result

    # Release estimates for a composite apply to ALL its unfinished
    # descendants' future work, not to their fixed historical events.
    for i in order:
        task, row = by_id[i], rows[i]
        release = row["not_before"]
        earliest = max(floor, effective_release.get(task.parent_task_id, floor),
                       at_or_after(release) if release is not None else floor)
        effective_release[i] = earliest
        if row["actual_start"] is not None:
            starts[i] = graph.node(("actual_start", i), actual_offset(row["actual_start"], i), fixed=True)
        if row["actual_finish"] is not None:
            finishes[i] = graph.node(("actual_finish", i), actual_offset(row["actual_finish"], i) + 1, fixed=True)
        if children[i]:
            if i not in starts:
                starts[i] = graph.node(("entry", i), earliest)
            if i not in finishes:
                # Exit gate is a maximum over descendant finish events.
                finishes[i] = graph.node(("exit", i), 0)
        elif row["state"] != "complete":
            if row["state"] == "not_started" and plans[i].planned_start is not None:
                earliest = max(earliest, at_or_after(plans[i].planned_start))
            work = graph.node(("work", i), earliest)
            leaf_work[i] = work[0]
            if i not in starts:
                starts[i] = work
            finishes[i] = work[0], row["remaining_days"]

    for i in order:
        for c in children[i]:
            graph.add(starts[i], starts[c])
            graph.add(finishes[c], finishes[i])
    for link in links:
        p, s = link.predecessor_task_id, link.successor_task_id
        a, b = link.dependency_type
        graph.add((starts if a == "S" else finishes)[p],
                  (starts if b == "S" else finishes)[s],
                  link.lag_days, dependency_id=link.id)

    solved, conflicts = graph.solve([finishes[i] for i in order if not children[i]])
    if conflicts:
        issues.extend(conflicts)
        return result
    early, late, horizon = solved
    calendar_cache = {}

    def calendar_day(offset):
        if offset not in calendar_cache:
            calendar_cache[offset] = date_from_working_day_offset(ref, offset)
        return calendar_cache[offset]

    # Roll up derived intervals from child results, never from virtual gate
    # entry dates (an entry can precede the earliest actual/forecast child).
    try:
        for i in reversed(order):
            row = rows[i]
            if children[i]:
                members = [rows[c] for c in children[i]]
                row["forecast_start"] = min(r["forecast_start"] for r in members)
                row["forecast_finish"] = max(r["forecast_finish"] for r in members)
                remaining_starts = [r["work_start"] for r in members if r["work_start"] is not None]
                row["work_start"] = min(remaining_starts, default=None)
                row["contains_critical"] = any(r["contains_critical"] for r in members)
            else:
                start, so = starts[i]
                finish, fo = finishes[i]
                row["forecast_start"] = calendar_day(early[start] + so)
                row["forecast_finish"] = calendar_day(early[finish] + fo - 1)
                if i in leaf_work:
                    node = leaf_work[i]
                    row["work_start"] = calendar_day(early[node])
                    row["total_float"] = late[node] - early[node]
                    row["critical"] = row["contains_critical"] = row["total_float"] == 0
        result["forecast_finish"] = calendar_day(horizon - 1)
    except (ValueError, OverflowError):
        for row in rows.values():
            row.update(forecast_start=None, forecast_finish=None, work_start=None,
                       total_float=None, critical=None, contains_critical=False)
        issues.append(issue("calendar_overflow"))
        return result
    result["status"] = "ready"
    if baseline and same_scope:
        result["finish_variance_days"] = (result["forecast_finish"] - baseline.planned_finish).days
        for frozen in baseline.snapshot["activities"]:
            row = rows[frozen["task_id"]]
            row["finish_vs_baseline_days"] = (
                row["forecast_finish"] - date.fromisoformat(frozen["planned_finish"])
            ).days
    return result
