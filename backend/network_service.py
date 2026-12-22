"""Read-only cellular precedence-network projection (zero-based working days).

Finish events are exclusive boundaries: a duration d starting on day s
occupies days s through s+d-1. FS0 therefore starts on the next working day.
Summary FS edges use entry/exit gates instead of expanding all leaf pairs.
"""
from collections import defaultdict, deque

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from calendar_service import count_working_days, date_from_working_day_offset
from cell_service import leaf_schedule
from models import Task, TaskDependency


def load_network(db: Session, project_id: int):
    tasks = db.query(Task).filter(Task.project_id == project_id).order_by(Task.id).all()
    ids = select(Task.id).where(Task.project_id == project_id)
    links = db.query(TaskDependency).filter(or_(
        TaskDependency.predecessor_task_id.in_(ids),
        TaskDependency.successor_task_id.in_(ids),
    )).order_by(TaskDependency.id).all()
    return tasks, links


def hierarchy(tasks):
    """Validate all nodes, including disconnected/cyclic legacy branches."""
    by_id = {task.id: task for task in tasks}
    children = defaultdict(list)
    for task in tasks:
        if task.parent_task_id is not None and task.parent_task_id not in by_id:
            return by_id, children, None
        children[task.parent_task_id].append(task.id)
    order = []
    stack = list(reversed(children[None]))
    while stack:
        task_id = stack.pop()
        order.append(task_id)
        stack.extend(reversed(children[task_id]))
    return by_id, children, order if len(order) == len(tasks) else None


def start_node(task_id):
    return ("start", task_id)


def finish_node(task_id):
    return ("finish", task_id)


class PrecedenceGraph:
    def __init__(self, children, order, durations):
        self.edges = {}
        self.link_edges = {}
        self.durations = durations
        for task_id in order:
            self.edges[start_node(task_id)] = []
            if children[task_id]:
                self.edges[finish_node(task_id)] = []

        for parent_id in order:
            for child_id in children[parent_id]:
                self.add(start_node(parent_id), start_node(child_id), 0)
                if children[child_id]:
                    self.add(finish_node(child_id), finish_node(parent_id), 0)
                else:
                    self.add(start_node(child_id), finish_node(parent_id), durations[child_id])

    def add(self, predecessor, successor, offset, link_id=None):
        self.edges[predecessor].append((successor, offset))
        if link_id is not None:
            self.link_edges[link_id] = (predecessor, successor, offset)

    def add_relationship(self, link, children, by_id):
        p, s = link.predecessor_task_id, link.successor_task_id
        kind, lag = link.dependency_type, link.lag_days
        if p not in by_id or s not in by_id or p == s:
            return "invalid_dependency"
        if kind not in ("FS", "SS", "FF", "SF") or type(lag) is not int or lag < 0:
            return "invalid_dependency"
        if (children[p] or children[s]) and kind != "FS":
            return "unsupported_summary_relation"
        source, target = start_node(p), start_node(s)
        offset = lag
        if kind in ("FS", "FF"):
            if children[p]:
                source = finish_node(p)
            else:
                offset += self.durations[p]
        if kind in ("FF", "SF"):
            offset -= self.durations[s]
        self.add(source, target, offset, getattr(link, "id", None))
        return None

    def topological_order(self):
        incoming = dict.fromkeys(self.edges, 0)
        for outgoing in self.edges.values():
            for successor, _ in outgoing:
                incoming[successor] += 1
        ready = deque(node for node, count in incoming.items() if count == 0)
        order = []
        while ready:
            node = ready.popleft()
            order.append(node)
            for successor, _ in self.edges[node]:
                incoming[successor] -= 1
                if incoming[successor] == 0:
                    ready.append(successor)
        return order if len(order) == len(self.edges) else None

    def forward_backward(self, order):
        # All starts are at or after project day zero. Negative relationship
        # offsets (possible in FF/SF) do not force a negative activity start.
        early = dict.fromkeys(order, 0)
        for node in order:
            for successor, offset in self.edges[node]:
                early[successor] = max(early[successor], early[node] + offset)
        horizon = max(early[start_node(task_id)] + d for task_id, d in self.durations.items())
        late = dict.fromkeys(order, horizon)
        for task_id, d in self.durations.items():
            late[start_node(task_id)] = horizon - d
        for node in reversed(order):
            for successor, offset in self.edges[node]:
                late[node] = min(late[node], late[successor] - offset)
        return early, late, horizon


def expanded_cycle_on_create(tasks, links, candidate):
    """Check supported network edges even before durations are entered.

    Existing ambiguous summary links remain execution/readiness records;
    the preview will report them. Do not silently flatten them here.
    """
    by_id, children, order = hierarchy(tasks)
    if order is None:
        return True
    durations = {task_id: 1 for task_id in order if not children[task_id]}
    graph = PrecedenceGraph(children, order, durations)
    if graph.add_relationship(candidate, children, by_id) is not None:
        return False  # Existing API still owns unsupported/readiness-only edges.
    for link in links:
        graph.add_relationship(link, children, by_id)
    return graph.topological_order() is None


def duration_for(task):
    if task.progress_type == "weighted":
        return None, None, "empty_summary"
    if task.duration is not None:
        if type(task.duration) is not int or task.duration < 1:
            return None, None, "invalid_duration"
        return task.duration, "entered", None
    plan = leaf_schedule(task)
    if plan.planned_status == "invalid":
        return None, None, "invalid_duration"
    if plan.planned_status == "complete":
        return count_working_days(plan.planned_start, plan.planned_finish), "dates", None
    return None, None, "missing_duration"


def calculate_network(project, tasks, links):
    by_id, children, order = hierarchy(tasks)
    result = {
        "project_id": project.id,
        "reference_date": project.start_date,
        "status": "incomplete",
        "duration": None,
        "finish_date": None,
        "activities": [],
        "dependencies": links,
        "critical_dependency_ids": [],
        "issues": [],
        "warnings": [],
    }

    def issue(code, task_id=None, dependency_id=None):
        result["issues"].append({"code": code, "task_id": task_id, "dependency_id": dependency_id})

    if order is None:
        result["status"] = "invalid"
        issue("invalid_hierarchy")
        return result
    if not order:
        result["status"] = "empty"
        return result

    durations, sources = {}, {}
    missing = False
    for task_id in order:
        if children[task_id]:
            continue
        task = by_id[task_id]
        duration, source, error = duration_for(task)
        if error:
            issue(error, task_id=task_id)
            missing = True
        else:
            durations[task_id], sources[task_id] = duration, source
            if source == "entered" and leaf_schedule(task).planned_status == "invalid":
                result["warnings"].append({"code": "stored_plan_conflict", "task_id": task_id})

    # Use temporary unit lengths ONLY to detect graph/input problems when
    # durations are missing. Never calculate or return a partial CPM result.
    graph = PrecedenceGraph(children, order, {
        task_id: durations.get(task_id, 1)
        for task_id in order if not children[task_id]
    })
    invalid = False
    for link in links:
        error = graph.add_relationship(link, children, by_id)
        if error:
            issue(error, dependency_id=link.id)
            invalid = True
    graph_order = graph.topological_order()
    if graph_order is None:
        issue("network_cycle")
        invalid = True
    if invalid or missing:
        result["status"] = "invalid" if invalid else "incomplete"
        return result

    early, late, horizon = graph.forward_backward(graph_order)
    result.update(status="ready", duration=horizon)
    if not links:
        result["warnings"].append({"code": "no_dependencies"})
    if project.start_date is None:
        result["warnings"].append({"code": "no_reference"})

    # Compute envelope over all descendants. A summary is not a second
    # executable activity and never receives an independent float/critical flag.
    rows = {}
    for task_id in reversed(order):
        if children[task_id]:
            members = [rows[child_id] for child_id in children[task_id]]
            es = min(row["early_start_day"] for row in members)
            ef = max(row["early_finish_day"] for row in members)
            ls = min(row["late_start_day"] for row in members)
            lf = max(row["late_finish_day"] for row in members)
            duration, source = ef - es + 1, "children"
            total_float = None
            critical = any(row["contains_critical"] for row in members)
        else:
            node = start_node(task_id)
            es, ls = early[node], late[node]
            duration, source = durations[task_id], sources[task_id]
            ef, lf = es + duration - 1, ls + duration - 1
            total_float = ls - es
            critical = total_float == 0
        rows[task_id] = {
            "task_id": task_id,
            "duration": duration,
            "duration_source": source,
            "early_start_day": es,
            "early_finish_day": ef,
            "late_start_day": ls,
            "late_finish_day": lf,
            "total_float": total_float,
            "critical": critical if not children[task_id] else None,
            "contains_critical": critical,
        }

    # The longest (earliest) horizon is the common finish deadline. All
    # zero-float, tight links are driving, including parallel critical paths.
    result["critical_dependency_ids"] = [
        link_id for link_id, (p, s, offset) in graph.link_edges.items()
        if early[p] == late[p] and early[s] == late[s] and early[p] + offset == early[s]
    ]

    overflow = False
    date_cache = {}
    def calendar_day(day):
        nonlocal overflow
        if project.start_date is None:
            return None
        if day not in date_cache:
            try:
                date_cache[day] = date_from_working_day_offset(project.start_date, day)
            except (ValueError, OverflowError):
                date_cache[day] = None
                overflow = True
        return date_cache[day]

    result["finish_date"] = calendar_day(horizon - 1)
    for task_id in order:
        row = rows[task_id]
        for field in ("early_start", "early_finish", "late_start", "late_finish"):
            row[f"{field}_date"] = calendar_day(row[f"{field}_day"])
        result["activities"].append(row)
    if overflow:
        result["warnings"].append({"code": "calendar_overflow"})
    return result
