"""Hierarchy-driven progress and safe structural transitions.

Read models never overwrite raw task values, historical quantities or reports.
A snapshot reads a project's tasks and latest quantities once and caches rollups.
"""
from collections import defaultdict
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from models import (
    Task, TaskProgressHistory, TaskQuantity, TaskExecutionBaseline,
    TaskExecutionReport,
)


@dataclass(frozen=True)
class ProgressResult:
    progress: float | None
    status: str
    total_weight: float | None = None


class CellProgress:
    def __init__(self, db: Session, project_id: int | None = None):
        query = db.query(Task)
        quantities = db.query(TaskQuantity.task_id, func.max(TaskQuantity.id).label("latest_id"))
        if project_id is not None:
            query = query.filter(Task.project_id == project_id)
            quantities = quantities.join(Task, Task.id == TaskQuantity.task_id).filter(
                Task.project_id == project_id
            )
        self.tasks = query.order_by(Task.id).all()
        self.children = defaultdict(list)
        for task in self.tasks:
            self.children[task.parent_task_id].append(task)

        latest = quantities.group_by(TaskQuantity.task_id).subquery()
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
    for model in (TaskProgressHistory, TaskQuantity, TaskExecutionReport, TaskExecutionBaseline):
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
    if not has_children(db, old_parent.id, excluding_id=child_id) and has_independent_execution(db, old_parent):
        raise HTTPException(
            status_code=409,
            detail="Cannot remove the last child of a composite with legacy execution data. Review its records before restructuring.",
        )


def validate_progress_input(method: str, progress: int | float | None):
    if method not in ("manual", "quantity", "weighted"):
        raise HTTPException(status_code=422, detail="Invalid progress method.")
    if progress is not None and method != "manual":
        raise HTTPException(
            status_code=409,
            detail="Direct progress entry is only allowed on manual leaf cells.",
        )
