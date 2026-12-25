"""Hierarchy-driven progress, schedule and safe structural transitions.

Read models never overwrite raw task values, historical quantities or reports.
A snapshot reads a project's tasks and latest quantities once and caches rollups.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from calendar_service import count_working_days

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from models import (
    Task, TaskProgressHistory, TaskQuantity, TaskExecutionBaseline,
    TaskExecutionReport, TaskResourcePlan,
)


@dataclass(frozen=True)
class ProgressResult:
    progress: float | None
    status: str
    total_weight: float | None = None


# Keep calendar and execution date rollups independent of progress weights.
# Stored relative days are not scheduling inputs in this milestone.
SCHEDULE_FIELDS = (
    "duration", "planned_start", "planned_finish", "actual_start", "actual_finish",
)
STORED_SCHEDULE_FIELDS = SCHEDULE_FIELDS + ("planned_start_day", "planned_finish_day")


@dataclass(frozen=True)
class ScheduleResult:
    duration: int | None = None
    planned_start: date | None = None
    planned_finish: date | None = None
    actual_start: date | None = None
    actual_finish: date | None = None
    planned_status: str = "incomplete"
    actual_status: str = "not_started"


def read_date(value):
    if isinstance(value, date) or value is None:
        return value
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def leaf_schedule(task: Task) -> ScheduleResult:
    start, finish, actual_start, actual_finish = (
        read_date(getattr(task, name)) for name in SCHEDULE_FIELDS[1:]
    )
    bad_planned = (
        (task.planned_start is not None and start is None)
        or (task.planned_finish is not None and finish is None)
    )
    bad_actual = (
        (task.actual_start is not None and actual_start is None)
        or (task.actual_finish is not None and actual_finish is None)
    )
    planned_status = "incomplete"
    if bad_planned:
        planned_status = "invalid"
    elif start is not None and finish is not None:
        if finish < start:
            planned_status = "invalid"
        else:
            span = count_working_days(start, finish)
            planned_status = (
                "invalid" if span == 0 or (
                    task.duration is not None and task.duration != span
                ) else "complete"
            )

    if bad_actual or (
        actual_start is not None and actual_finish is not None
        and actual_finish < actual_start
    ):
        actual_status = "invalid"
    elif actual_finish is not None:
        actual_status = "complete" if actual_start is not None else "incomplete"
    else:
        actual_status = "in_progress" if actual_start is not None else "not_started"

    # Preserve the leaf's own editable duration, even when no duration was entered.
    return ScheduleResult(task.duration, start, finish, actual_start, actual_finish,
                          planned_status, actual_status)


class CellSchedule:
    """Cached read-only dates from all descendants, regardless of progress weight."""

    def __init__(self, children):
        self.children = children
        self._results = {}
        self._visiting = set()

    def result(self, task: Task) -> ScheduleResult:
        if task.id in self._results:
            return self._results[task.id]
        if task.id in self._visiting:
            return ScheduleResult(planned_status="invalid", actual_status="invalid")
        self._visiting.add(task.id)
        try:
            children = self.children[task.id]
            result = (
                self.rollup([self.result(child) for child in children])
                if children else leaf_schedule(task)
            )
            self._results[task.id] = result
            return result
        finally:
            self._visiting.remove(task.id)

    @staticmethod
    def rollup(children: list[ScheduleResult]) -> ScheduleResult:
        # A partial plan never masquerades as a complete time envelope.
        duration = start = finish = None
        if any(child.planned_status == "invalid" for child in children):
            planned_status = "invalid"
        else:
            starts = [child.planned_start for child in children if child.planned_start is not None]
            finishes = [child.planned_finish for child in children if child.planned_finish is not None]
            start = min(starts) if len(starts) == len(children) else None
            finish = max(finishes) if len(finishes) == len(children) else None
            planned_status = "incomplete"
            if all(child.planned_status == "complete" for child in children):
                duration = count_working_days(start, finish)
                planned_status = "complete"

        actual_start = actual_finish = None
        if any(child.actual_status == "invalid" for child in children):
            actual_status = "invalid"
        else:
            actual_starts = [child.actual_start for child in children if child.actual_start is not None]
            actual_start = min(actual_starts, default=None)
            if all(child.actual_status == "complete" for child in children):
                actual_finish = max(child.actual_finish for child in children)
                actual_status = "complete"
            elif any(child.actual_status == "incomplete" for child in children):
                actual_status = "incomplete"
            else:
                actual_status = "in_progress" if actual_start is not None else "not_started"

        return ScheduleResult(duration, start, finish, actual_start, actual_finish,
                              planned_status, actual_status)

    def fields(self, task: Task) -> dict:
        result = self.result(task)
        composite = bool(self.children[task.id])
        raw = {
            name: (str(value) if name.endswith(("_start", "_finish")) and value is not None else value)
            for name in STORED_SCHEDULE_FIELDS
            for value in [getattr(task, name)]
        }
        malformed = any(
            raw[name] is not None and getattr(result, name) is None
            for name in SCHEDULE_FIELDS[1:]
        )
        return {
            **{name: getattr(result, name) for name in SCHEDULE_FIELDS},
            "planned_start_day": None if composite else task.planned_start_day,
            "planned_finish_day": None if composite else task.planned_finish_day,
            "planned_schedule_status": result.planned_status,
            "actual_schedule_status": result.actual_status,
            "stored_schedule": raw if (composite or malformed) and any(
                value is not None for value in raw.values()
            ) else None,
        }


class CellProgress:
    def __init__(self, db: Session, project_id: int | None = None, *, project_ids=None):
        query = db.query(Task)
        quantities = db.query(TaskQuantity.task_id, func.max(TaskQuantity.id).label("latest_id"))
        if project_id is not None:
            query = query.filter(Task.project_id == project_id)
            quantities = quantities.join(Task, Task.id == TaskQuantity.task_id).filter(
                Task.project_id == project_id
            )
        elif project_ids is not None:
            query = query.filter(Task.project_id.in_(project_ids))
            quantities = quantities.join(Task, Task.id == TaskQuantity.task_id).filter(
                Task.project_id.in_(project_ids)
            )
        self.tasks = query.order_by(Task.id).all()
        self.children = defaultdict(list)
        for task in self.tasks:
            self.children[task.parent_task_id].append(task)

        latest = quantities.group_by(TaskQuantity.task_id).subquery()
        self.schedule = CellSchedule(self.children)
        self.quantities = {
            quantity.task_id: quantity
            for quantity in db.query(TaskQuantity).join(
                latest, TaskQuantity.id == latest.c.latest_id
            ).all()
        }
        self._results = {}
        self._visiting = set()

    def method(self, task: Task) -> str:
        # The hierarchy, not the stored progress method, determines a summary.
        return "weighted" if self.children[task.id] else task.progress_type

    def result(self, task: Task) -> ProgressResult:
        if task.id in self._results:
            return self._results[task.id]
        if task.id in self._visiting:
            return ProgressResult(None, "invalid_hierarchy")
        self._visiting.add(task.id)
        try:
            if self.children[task.id]:
                result = self.rollup(self.children[task.id])
            elif task.progress_type == "manual":
                result = ProgressResult(float(task.progress), "valid")
            elif task.progress_type == "quantity":
                quantity = self.quantities.get(task.id)
                planned = float(quantity.planned_quantity) if quantity else 0
                actual = float(quantity.actual_quantity) if quantity else 0
                result = ProgressResult(
                    min(actual / planned * 100, 100) if planned > 0 else 0, "valid"
                )
            elif task.progress_type == "weighted":
                # Older clients may have created an empty weighted placeholder.
                result = ProgressResult(None, "awaiting_children", 0)
            else:
                result = ProgressResult(None, "unsupported_method")
            self._results[task.id] = result
            return result
        finally:
            self._visiting.remove(task.id)

    def rollup(self, tasks) -> ProgressResult:
        included = [task for task in tasks if task.include_in_progress]
        total = round(sum(float(task.weight) for task in included), 3)
        if total != 100:
            return ProgressResult(None, "weights_incomplete", total)
        progress = 0.0
        for task in included:
            weight = float(task.weight)
            if weight == 0:
                continue
            child = self.result(task)
            if child.progress is None:
                return ProgressResult(None, "child_unavailable", total)
            progress += child.progress * weight / 100
        return ProgressResult(round(progress, 2), "valid", total)

    def breakdown(self, tasks, result: ProgressResult):
        """One shared contribution rule for both aggregate endpoints."""
        rows = []
        for task in tasks:
            if not task.include_in_progress:
                continue
            child = self.result(task)
            weight = float(task.weight)
            contribution = None
            if result.total_weight == 100:
                if weight == 0:
                    contribution = 0.0
                elif child.progress is not None:
                    contribution = round(child.progress * weight / 100, 2)
            rows.append({
                "task_id": task.id, "task_name": task.name,
                "progress": round(child.progress, 2) if child.progress is not None else None,
                "weight": round(weight, 3), "contribution": contribution,
            })
        return rows

    def fields(self, task: Task) -> dict:
        result = self.result(task)
        return {
            **self.schedule.fields(task),
            "cell_type": "composite" if self.children[task.id] else "leaf",
            "progress_type": self.method(task),
            "stored_progress_type": task.progress_type,
            "stored_progress": float(task.progress),
            "progress": round(result.progress, 2) if result.progress is not None else None,
            "progress_status": result.status,
            "child_weight_total": result.total_weight,
        }


def has_children(db: Session, task_id: int, excluding_id: int | None = None) -> bool:
    query = db.query(Task.id).filter(Task.parent_task_id == task_id)
    if excluding_id is not None:
        query = query.filter(Task.id != excluding_id)
    return query.first() is not None


def require_leaf(db: Session, task_id: int):
    if has_children(db, task_id):
        raise HTTPException(
            status_code=409,
            detail="Composite cells receive progress from their children; independent execution records are read-only.",
        )


def has_independent_execution(db: Session, task: Task) -> bool:
    """Do not implicitly hide or reactivate existing execution data."""
    if (
        float(task.progress) != 0
        or task.actual_start is not None
        or task.actual_finish is not None
        or task.status in ("in_progress", "completed")
    ):
        return True
    for model in (TaskProgressHistory, TaskQuantity, TaskExecutionReport, TaskExecutionBaseline, TaskResourcePlan):
        if db.query(model.id).filter(model.task_id == task.id).first() is not None:
            return True
    return False


def require_safe_parent(db: Session, parent: Task):
    if not has_children(db, parent.id) and has_independent_execution(db, parent):
        raise HTTPException(
            status_code=409,
            detail="Cannot turn a leaf with existing execution data into a composite cell. Review its records before restructuring.",
        )


def require_safe_detach(db: Session, old_parent: Task, child_id: int):
    if not has_children(db, old_parent.id, excluding_id=child_id) and (
        has_independent_execution(db, old_parent) or any(
            getattr(old_parent, name) is not None for name in STORED_SCHEDULE_FIELDS
        )
    ):
        raise HTTPException(
            status_code=409,
            detail="Cannot remove the last child of a composite with legacy execution or schedule data. Review its records before restructuring.",
        )


def validate_progress_input(method: str, progress: int | float | None):
    if method not in ("manual", "quantity", "weighted"):
        raise HTTPException(status_code=422, detail="Invalid progress method.")
    if progress is not None and method != "manual":
        raise HTTPException(
            status_code=409,
            detail="Direct progress entry is only allowed on manual leaf cells.",
        )
