from access_service import begin_transaction
"""Resource assignments and consumption costs, independent of physical progress."""
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, BeforeValidator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from models import Project, Task, ProjectResourceSettings, ProjectResource, TaskResourcePlan, TaskResourceUsage, ProjectCostBaseline
from network_service import hierarchy


router = APIRouter(prefix="/api/projects/{project_id}/resources")


def bounded_decimal(value, places, positive=False):
    # JSON floating point cannot reliably convey large fractional values.
    if not isinstance(value, (str, int, Decimal)) or isinstance(value, bool):
        raise ValueError("Send decimal quantities and rates as strings or exact integers.")
    try:
        amount = Decimal(value)
        quantum = Decimal(1).scaleb(-places)
        limit = Decimal(999999999999999).scaleb(-places)
        if (not amount.is_finite() or amount < 0 or amount > limit
                or (positive and amount == 0) or amount != amount.quantize(quantum)):
            raise ValueError("Amount is out of range or has excess decimal places.")
        return amount
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal amount.") from exc


Quantity = Annotated[Decimal, BeforeValidator(lambda value: bounded_decimal(value, 3))]
Rate = Annotated[Decimal, BeforeValidator(lambda value: bounded_decimal(value, 2))]
PositiveQuantity = Annotated[Decimal, BeforeValidator(lambda value: bounded_decimal(value, 3, True))]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SettingsInput(Input):
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class ResourceInput(Input):
    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    category: Literal["labor", "equipment", "material", "subcontract", "other"]
    unit: str = Field(min_length=1, max_length=30)


class PlanInput(Input):
    quantity: Quantity
    rate: Rate


class PlanCreate(PlanInput):
    task_id: int = Field(gt=0, strict=True)
    resource_id: int = Field(gt=0, strict=True)


class UsageInput(Input):
    usage_date: date
    reference: str = Field(min_length=1, max_length=100)
    quantity: PositiveQuantity
    rate: Rate
    note: str | None = Field(default=None, max_length=2000)


class VoidInput(Input):
    reason: str = Field(min_length=1, max_length=2000)


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def scaled(value, factor):
    return int(value * factor)


def amount_text(value, places):
    sign = "-" if value < 0 else ""
    whole, fractional = divmod(abs(value), 10 ** places)
    return f"{sign}{whole}.{fractional:0{places}d}"


def cost_cents(quantity_milli, rate_cents):
    # Half-up at the line level: quantity * rate, rounded to 0.01.
    return (quantity_milli * rate_cents + 500) // 1000


def begin(db, project_id, write=False):
    begin_transaction(db, write)
    if db.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found.")


def commit(db):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Duplicate or conflicting resource record.") from exc


def has_cost_baseline(db, project_id):
    return db.query(ProjectCostBaseline.id).filter_by(project_id=project_id).first() is not None


def frozen_resource(db, project_id, resource_id):
    # Check only on catalog identity edits/deletion, not on normal reads.
    return any(
        any(p["resource_id"] == resource_id for p in snapshot["plans"])
        for (snapshot,) in db.query(ProjectCostBaseline.snapshot).filter_by(project_id=project_id).yield_per(1)
    )


def require_settings(db, project_id):
    row = db.get(ProjectResourceSettings, project_id)
    if row is None:
        raise HTTPException(409, "Set the project cost currency first.")
    return row


def resource(db, project_id, resource_id):
    row = db.get(ProjectResource, resource_id)
    if row is None or row.project_id != project_id:
        raise HTTPException(404, "Resource not found in this project.")
    return row


def require_leaf(db, project_id, task_id):
    task = db.get(Task, task_id)
    if task is None or task.project_id != project_id:
        raise HTTPException(404, "Cell not found in this project.")
    if task.progress_type == "weighted" or db.query(Task.id).filter_by(parent_task_id=task_id).first():
        raise HTTPException(409, "Resources must be assigned to execution leaves, not composite cells.")
    return task


def plan(db, project_id, plan_id):
    row = db.get(TaskResourcePlan, plan_id)
    if row is None:
        raise HTTPException(404, "Resource plan not found.")
    resource(db, project_id, row.resource_id)
    require_leaf(db, project_id, row.task_id)
    return row


def resource_dict(row):
    return {key: getattr(row, key) for key in ("id", "code", "name", "category", "unit")}


def usage_dict(row):
    return {
        "id": row.id, "plan_id": row.plan_id, "usage_date": row.usage_date,
        "reference": row.reference, "quantity": amount_text(row.quantity_milli, 3),
        "rate": amount_text(row.rate_cents, 2),
        "cost": amount_text(cost_cents(row.quantity_milli, row.rate_cents), 2),
        "note": row.note, "recorded_at": row.recorded_at.isoformat() + "Z",
        "voided_at": row.voided_at.isoformat() + "Z" if row.voided_at else None,
        "void_reason": row.void_reason,
    }


def cost_fields(planned, actual):
    return {"planned_cost": amount_text(planned, 2), "actual_cost": amount_text(actual, 2),
            "cost_gap": amount_text(actual - planned, 2)}


@router.get("")
def resource_snapshot(project_id: int, db: Session = Depends(get_db)):
    """Bounded-query live snapshot. All costs use leaf assignment values only."""
    begin(db, project_id)
    return load_resource_snapshot(db, project_id)


def load_resource_snapshot(db, project_id):
    """Read live resource data inside the caller’s existing transaction."""
    settings = db.get(ProjectResourceSettings, project_id)
    tasks = db.query(Task).filter_by(project_id=project_id).order_by(Task.id).all()
    by_id, children, order = hierarchy(tasks)
    if order is None:
        raise HTTPException(409, "Invalid project hierarchy; resource rollup unavailable.")
    catalog = db.query(ProjectResource).filter_by(project_id=project_id).order_by(ProjectResource.code).all()
    assignments = db.query(TaskResourcePlan).join(ProjectResource).filter(
        ProjectResource.project_id == project_id).order_by(TaskResourcePlan.id).all()
    if catalog and settings is None:
        raise HTTPException(409, "Resource currency missing.")
    # Stream only the scalar fields needed for exact aggregation. History
    # notes/references are paginated separately on demand.
    usages = db.query(TaskResourceUsage.plan_id, TaskResourceUsage.quantity_milli,
                      TaskResourceUsage.rate_cents, TaskResourceUsage.voided_at).join(
        TaskResourcePlan).join(ProjectResource).filter(
        ProjectResource.project_id == project_id).yield_per(1000)
    live_usage = defaultdict(lambda: [0, 0, 0, 0])
    for u in usages:
        quantity, cost, count, history_count = live_usage[u.plan_id]
        if u.voided_at is None:
            quantity += u.quantity_milli
            cost += cost_cents(u.quantity_milli, u.rate_cents)
            count += 1
        live_usage[u.plan_id] = [quantity, cost, count, history_count + 1]
    direct = defaultdict(lambda: [0, 0, 0, 0])  # plan, actual, assigned leaves, recorded leaves
    resource_totals = defaultdict(lambda: [0, 0, 0, 0])
    plans = []
    for p in assignments:
        if p.task_id not in by_id or children[p.task_id] or by_id[p.task_id].progress_type == "weighted":
            raise HTTPException(409, "Resource assignment references an invalid execution cell.")
        quantity, actual, count, history_count = live_usage[p.id]
        planned = cost_cents(p.quantity_milli, p.rate_cents)
        totals = direct[p.task_id]
        totals[0] += planned
        totals[1] += actual
        totals[2] = 1
        totals[3] = bool(totals[3] or count)
        rt = resource_totals[p.resource_id]
        rt[0] += p.quantity_milli
        rt[1] += quantity
        rt[2] += planned
        rt[3] += actual
        plans.append({"id": p.id, "task_id": p.task_id, "resource_id": p.resource_id,
                      "quantity": amount_text(p.quantity_milli, 3),
                      "rate": amount_text(p.rate_cents, 2),
                      "actual_quantity": amount_text(quantity, 3),
                      "active_usage_count": count, "usage_count": history_count,
                      **cost_fields(planned, actual)})
    rollups, leaf_counts = {}, {}
    for i in reversed(order):
        parts = children[i]
        if parts:
            rollups[i] = [sum(rollups[c][k] for c in parts) for k in range(4)]
            leaf_counts[i] = sum(leaf_counts[c] for c in parts)
        else:
            rollups[i] = direct[i]
            leaf_counts[i] = int(by_id[i].progress_type != "weighted")
    project_totals = [sum(rollups[i][k] for i in children[None]) for k in range(4)]
    project_leaf_count = sum(leaf_counts[i] for i in children[None])
    result = []
    for i in order:
        task = by_id[i]
        planned, actual, assigned, recorded = rollups[i]
        result.append({"task_id": i, "parent_task_id": task.parent_task_id, "code": task.code,
                       "name": task.name, "composite": bool(children[i]),
                       "execution_leaf": bool(not children[i] and task.progress_type != "weighted"),
                       "leaf_count": leaf_counts[i], "assigned_leaf_count": assigned,
                       "recorded_leaf_count": recorded, **cost_fields(planned, actual)})
    assigned_resource_ids = {p.resource_id for p in assignments}
    frozen_ids = set()
    # Read historical plans only if a catalog resource has no current assignment.
    if any(r.id not in assigned_resource_ids for r in catalog):
        for (snapshot,) in db.query(ProjectCostBaseline.snapshot).filter_by(project_id=project_id).yield_per(1):
            frozen_ids.update(p["resource_id"] for p in snapshot["plans"])
    summary = []
    for r in catalog:
        q, a, planned, actual = resource_totals[r.id]
        summary.append({**resource_dict(r), "identity_locked": r.id in assigned_resource_ids or r.id in frozen_ids, "planned_quantity": amount_text(q, 3),
                        "actual_quantity": amount_text(a, 3), **cost_fields(planned, actual)})
    return {"currency": settings.currency if settings else None,
            "currency_locked": bool(assignments) or has_cost_baseline(db, project_id), "data_date": datetime.now(timezone.utc).date(),
            "resources": summary, "plans": plans,
            "cells": result, "summary": {
                **cost_fields(project_totals[0], project_totals[1]), "leaf_count": project_leaf_count,
                "assigned_leaf_count": project_totals[2], "recorded_leaf_count": project_totals[3],
            }}


@router.put("/settings")
def save_settings(project_id: int, payload: SettingsInput, db: Session = Depends(get_db)):
    begin(db, project_id, True)
    row = db.get(ProjectResourceSettings, project_id)
    if row is None:
        db.add(ProjectResourceSettings(project_id=project_id, currency=payload.currency))
    elif row.currency != payload.currency:
        if (has_cost_baseline(db, project_id) or
                db.query(TaskResourcePlan.id).join(ProjectResource).filter(ProjectResource.project_id == project_id).first()):
            raise HTTPException(409, "Currency cannot change while cost assignments or accepted budgets exist.")
        row.currency = payload.currency
    commit(db)
    return {"currency": payload.currency}


@router.post("/catalog", status_code=201)
def create_resource(project_id: int, payload: ResourceInput, db: Session = Depends(get_db)):
    begin(db, project_id, True)
    require_settings(db, project_id)
    row = ProjectResource(project_id=project_id, **payload.model_dump())
    db.add(row)
    commit(db)
    return resource_dict(row)


@router.put("/catalog/{resource_id}")
def edit_resource(project_id: int, resource_id: int, payload: ResourceInput, db: Session = Depends(get_db)):
    begin(db, project_id, True)
    row = resource(db, project_id, resource_id)
    if any(getattr(row, key) != getattr(payload, key) for key in ("code", "unit", "category")) and (
        db.query(TaskResourcePlan.id).filter_by(resource_id=row.id).first() or frozen_resource(db, project_id, row.id)
    ):
        raise HTTPException(409, "Assigned or budgeted resource code, unit and category are fixed.")
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    commit(db)
    return resource_dict(row)


@router.delete("/catalog/{resource_id}")
def delete_resource(project_id: int, resource_id: int, db: Session = Depends(get_db)):
    begin(db, project_id, True)
    row = resource(db, project_id, resource_id)
    if db.query(TaskResourcePlan.id).filter_by(resource_id=row.id).first():
        raise HTTPException(409, "Remove unused allocations before deleting a resource.")
    if frozen_resource(db, project_id, row.id):
        raise HTTPException(409, "Resources in accepted budgets cannot be deleted.")
    db.delete(row)
    commit(db)
    return {"deleted": resource_id}


@router.post("/plans", status_code=201)
def create_plan(project_id: int, payload: PlanCreate, db: Session = Depends(get_db)):
    begin(db, project_id, True)
    require_settings(db, project_id)
    resource(db, project_id, payload.resource_id)
    require_leaf(db, project_id, payload.task_id)
    row = TaskResourcePlan(task_id=payload.task_id, resource_id=payload.resource_id,
                           quantity_milli=scaled(payload.quantity, 1000), rate_cents=scaled(payload.rate, 100))
    db.add(row)
    commit(db)
    return {"id": row.id}


@router.put("/plans/{plan_id}")
def edit_plan(project_id: int, plan_id: int, payload: PlanInput, db: Session = Depends(get_db)):
    begin(db, project_id, True)
    row = plan(db, project_id, plan_id)
    row.quantity_milli = scaled(payload.quantity, 1000)
    row.rate_cents = scaled(payload.rate, 100)
    commit(db)
    return {"id": plan_id}


@router.delete("/plans/{plan_id}")
def delete_plan(project_id: int, plan_id: int, db: Session = Depends(get_db)):
    begin(db, project_id, True)
    row = plan(db, project_id, plan_id)
    if db.query(TaskResourceUsage.id).filter_by(plan_id=plan_id).first():
        raise HTTPException(409, "Allocations with usage history cannot be deleted.")
    db.delete(row)
    commit(db)
    return {"deleted": plan_id}


@router.get("/plans/{plan_id}/usage")
def usage_history(project_id: int, plan_id: int,
                  offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                  db: Session = Depends(get_db)):
    begin(db, project_id)
    plan(db, project_id, plan_id)
    query = db.query(TaskResourceUsage).filter_by(plan_id=plan_id)
    total = query.count()
    rows = query.order_by(TaskResourceUsage.usage_date.desc(), TaskResourceUsage.id.desc()).offset(offset).limit(limit).all()
    return {"total": total, "offset": offset, "limit": limit, "rows": [usage_dict(row) for row in rows]}


@router.post("/plans/{plan_id}/usage", status_code=201)
def record_usage(project_id: int, plan_id: int, payload: UsageInput, db: Session = Depends(get_db)):
    begin(db, project_id, True)
    plan(db, project_id, plan_id)
    if payload.usage_date > datetime.now(timezone.utc).date():
        raise HTTPException(422, "Actual usage date cannot be in the future.")
    row = TaskResourceUsage(plan_id=plan_id, usage_date=payload.usage_date, reference=payload.reference,
                            quantity_milli=scaled(payload.quantity, 1000), rate_cents=scaled(payload.rate, 100),
                            note=payload.note, recorded_at=now())
    db.add(row)
    commit(db)
    return usage_dict(row)


@router.post("/usage/{usage_id}/void")
def void_usage(project_id: int, usage_id: int, payload: VoidInput, db: Session = Depends(get_db)):
    begin(db, project_id, True)
    row = db.get(TaskResourceUsage, usage_id)
    if row is None:
        raise HTTPException(404, "Usage not found.")
    plan(db, project_id, row.plan_id)
    if row.voided_at is not None:
        raise HTTPException(409, "Usage is already voided.")
    row.voided_at = now()
    row.void_reason = payload.reason
    commit(db)
    return usage_dict(row)
