from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import date, datetime
from database import get_db
from models import (
    Task,
    TaskQuantity,
    TaskQuantityHistory,
    TaskExecutionReport,
    TaskExecutionReportHistory,
    TaskExecutionBaseline,
)
from schemas import (
    TaskQuantityCreate,
    TaskQuantityResponse,
    TaskQuantityUpdate,
    TaskProgressResponse,
    TaskQuantityHistoryResponse,
    TaskExecutionReportCreate,
    TaskExecutionReportUpdate,
    TaskExecutionReportResponse,
    TaskExecutionReportHistoryResponse,
)
from task_service import calculate_task_progress


router = APIRouter()


# =========================================
# Task Quantities
# =========================================

# -----------------------------------------
# Get all task quantities
# -----------------------------------------

@router.get(
    "/api/task-quantities",
    response_model=list[TaskQuantityResponse],
)
def get_task_quantities(
    db: Session = Depends(get_db),
):
    return (
        db.query(TaskQuantity)
        .order_by(TaskQuantity.id)
        .all()
    )


# -----------------------------------------
# Create task quantity
# -----------------------------------------

@router.post(
    "/api/task-quantities",
    response_model=TaskQuantityResponse,
)
def create_task_quantity(
    quantity: TaskQuantityCreate,
    db: Session = Depends(get_db),
):
    task = (
        db.query(Task)
        .filter(Task.id == quantity.task_id)
        .first()
    )

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found",
        )

    new_quantity = TaskQuantity(
        task_id=quantity.task_id,
        unit=quantity.unit,
        original_quantity=quantity.original_quantity,
        planned_quantity=quantity.planned_quantity,
        actual_quantity=quantity.actual_quantity,
    )

    db.add(new_quantity)
    db.commit()
    db.refresh(new_quantity)

    return new_quantity


# -----------------------------------------
# Update task quantity
# -----------------------------------------

@router.put(
    "/api/task-quantities/{quantity_id}",
    response_model=TaskQuantityResponse,
)
def update_task_quantity(
    quantity_id: int,
    quantity: TaskQuantityUpdate,
    db: Session = Depends(get_db),
):
    existing_quantity = (
        db.query(TaskQuantity)
        .filter(TaskQuantity.id == quantity_id)
        .first()
    )

    if existing_quantity is None:
        raise HTTPException(
            status_code=404,
            detail="Task quantity not found",
        )

    old_actual_quantity = float(
        existing_quantity.actual_quantity
    )

    if quantity.unit is not None:
        existing_quantity.unit = quantity.unit

    if quantity.original_quantity is not None:
        existing_quantity.original_quantity = (
            quantity.original_quantity
        )

    if quantity.planned_quantity is not None:
        existing_quantity.planned_quantity = (
            quantity.planned_quantity
        )

    if quantity.actual_quantity is not None:

        new_actual_quantity = float(
            quantity.actual_quantity
        )

        existing_quantity.actual_quantity = (
            new_actual_quantity
        )

        if new_actual_quantity != old_actual_quantity:

            quantity_change = (
                new_actual_quantity
                - old_actual_quantity
            )

            history = TaskQuantityHistory(
                task_quantity_id=existing_quantity.id,
                previous_quantity=old_actual_quantity,
                recorded_quantity=new_actual_quantity,
                quantity_change=quantity_change,
            )

            db.add(history)

    db.commit()
    db.refresh(existing_quantity)

    return existing_quantity


# =========================================
# Task Quantity History
# =========================================

@router.get(
    "/api/task-quantities/{task_quantity_id}/history",
    response_model=list[TaskQuantityHistoryResponse],
)
def get_task_quantity_history(
    task_quantity_id: int,
    db: Session = Depends(get_db),
):
    history = (
        db.query(TaskQuantityHistory)
        .filter(
            TaskQuantityHistory.task_quantity_id
            == task_quantity_id
        )
        .order_by(
            TaskQuantityHistory.recorded_at
        )
        .all()
    )

    return history


# =========================================
# Task Progress
# =========================================

@router.get(
    "/api/tasks/{task_id}/progress",
    response_model=TaskProgressResponse,
)
def get_task_progress(
    task_id: int,
    db: Session = Depends(get_db),
):
    task = (
        db.query(Task)
        .filter(Task.id == task_id)
        .first()
    )

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found",
        )

    progress = calculate_task_progress(
        task,
        db,
    )

    # -----------------------------------------
    # Manual
    # -----------------------------------------

    if task.progress_type == "manual":
        return {
            "task_id": task.id,
            "progress_type": "manual",
            "planned_quantity": None,
            "actual_quantity": None,
            "progress": progress,
            "quantity_variance": None,
        }

    # -----------------------------------------
    # Quantity
    # -----------------------------------------

    if task.progress_type == "quantity":

        quantity = (
            db.query(TaskQuantity)
            .filter(
                TaskQuantity.task_id == task.id
            )
            .order_by(
                TaskQuantity.id.desc()
            )
            .first()
        )

        if quantity is None:
            return {
                "task_id": task.id,
                "progress_type": "quantity",
                "planned_quantity": None,
                "actual_quantity": None,
                "progress": 0,
                "quantity_variance": None,
            }

        planned = float(
            quantity.planned_quantity
        )

        actual = float(
            quantity.actual_quantity
        )

        return {
            "task_id": task.id,
            "progress_type": "quantity",
            "planned_quantity": planned,
            "actual_quantity": actual,
            "progress": progress,
            "quantity_variance": round(
                actual - planned,
                2,
            ),
        }

    # -----------------------------------------
    # Weighted
    # -----------------------------------------

    if task.progress_type == "weighted":

        return {
            "task_id": task.id,
            "progress_type": "weighted",
            "planned_quantity": None,
            "actual_quantity": None,
            "progress": progress,
            "quantity_variance": None,
        }

    raise HTTPException(
        status_code=400,
        detail=(
            "Unsupported progress_type. "
            "Allowed values are: "
            "manual, quantity, weighted"
        ),
    )

# =========================================
# Task Execution Reports API
# =========================================

def _get_task_quantity(db: Session, task_id: int):
    """Return the latest quantity record for a task."""
    return (
        db.query(TaskQuantity)
        .filter(TaskQuantity.task_id == task_id)
        .order_by(TaskQuantity.id.desc())
        .first()
    )


def _ensure_execution_baseline(db: Session, task_id: int):
    """
    Preserve the cumulative actual quantity that existed
    before periodic execution reporting started.
    """
    baseline = (
        db.query(TaskExecutionBaseline)
        .filter(TaskExecutionBaseline.task_id == task_id)
        .first()
    )

    if baseline is not None:
        return baseline

    quantity = _get_task_quantity(db, task_id)

    opening_quantity = (
        float(quantity.actual_quantity or 0)
        if quantity is not None
        else 0.0
    )

    baseline = TaskExecutionBaseline(
        task_id=task_id,
        opening_quantity=opening_quantity,
    )

    db.add(baseline)
    db.flush()

    return baseline

def _recalculate_execution_quantity(
    db: Session,
    task_id: int,
):
    """
    Actual cumulative quantity =
    opening baseline + all periodic reports.
    """
    baseline = _ensure_execution_baseline(db, task_id)

    reports = (
        db.query(TaskExecutionReport)
        .filter(TaskExecutionReport.task_id == task_id)
        .all()
    )

    cumulative = float(baseline.opening_quantity or 0)

    for report in reports:
        cumulative += float(report.period_quantity or 0)

    quantity = _get_task_quantity(db, task_id)

    if quantity is not None:
        quantity.actual_quantity = cumulative

    return cumulative


@router.post(
    "/api/tasks/{task_id}/execution-reports",
    response_model=TaskExecutionReportResponse,
    status_code=201,
)
def create_task_execution_report(
    task_id: int,
    report_data: TaskExecutionReportCreate,
    db: Session = Depends(get_db),
):
    task = (
        db.query(Task)
        .filter(Task.id == task_id)
        .first()
    )

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found",
        )

    if report_data.task_id != task_id:
        raise HTTPException(
            status_code=400,
            detail="Task ID in the URL and request body must match",
        )

    existing_report = (
        db.query(TaskExecutionReport)
        .filter(
            TaskExecutionReport.task_id == task_id,
            TaskExecutionReport.report_date == report_data.report_date,
        )
        .first()
    )

    if existing_report is not None:
        raise HTTPException(
            status_code=409,
            detail="An execution report already exists for this task and date",
        )

    try:
        # Capture the old cumulative quantity before adding the first report.
        _ensure_execution_baseline(db, task_id)

        report = TaskExecutionReport(
            task_id=task_id,
            report_date=report_data.report_date,
            period_quantity=report_data.period_quantity,
            notes=report_data.notes,
        )

        db.add(report)
        db.flush()

        _recalculate_execution_quantity(db, task_id)

        db.commit()
        db.refresh(report)

        return report

    except Exception:
        db.rollback()
        raise


@router.get(
    "/api/tasks/{task_id}/execution-reports",
    response_model=list[TaskExecutionReportResponse],
)
def list_task_execution_reports(
    task_id: int,
    db: Session = Depends(get_db),
):
    task = (
        db.query(Task)
        .filter(Task.id == task_id)
        .first()
    )

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found",
        )

    return (
        db.query(TaskExecutionReport)
        .filter(TaskExecutionReport.task_id == task_id)
        .order_by(
            TaskExecutionReport.report_date.asc(),
            TaskExecutionReport.id.asc(),
        )
        .all()
    )


@router.put(
    "/api/execution-reports/{report_id}",
    response_model=TaskExecutionReportResponse,
)
def update_task_execution_report(
    report_id: int,
    report_data: TaskExecutionReportUpdate,
    db: Session = Depends(get_db),
):
    report = (
        db.query(TaskExecutionReport)
        .filter(TaskExecutionReport.id == report_id)
        .first()
    )

    if report is None:
        raise HTTPException(
            status_code=404,
            detail="Execution report not found",
        )

    reason = report_data.reason.strip()

    if not reason:
        raise HTTPException(
            status_code=422,
            detail="A non-empty correction reason is required",
        )

    try:
        previous_quantity = float(report.period_quantity)

        if report_data.period_quantity is not None:
            new_quantity = report_data.period_quantity

            if new_quantity != previous_quantity:
                history = TaskExecutionReportHistory(
                    report_id=report.id,
                    previous_quantity=previous_quantity,
                    recorded_quantity=new_quantity,
                    reason=reason,
                )
                db.add(history)

                report.period_quantity = new_quantity

        if report_data.notes is not None:
            report.notes = report_data.notes

        report.updated_at = datetime.utcnow()

        _recalculate_execution_quantity(db, report.task_id)

        db.commit()
        db.refresh(report)

        return report

    except Exception:
        db.rollback()
        raise


@router.get(
    "/api/execution-reports/{report_id}/history",
    response_model=list[TaskExecutionReportHistoryResponse],
)
def get_task_execution_report_history(
    report_id: int,
    db: Session = Depends(get_db),
):
    report = (
        db.query(TaskExecutionReport)
        .filter(TaskExecutionReport.id == report_id)
        .first()
    )

    if report is None:
        raise HTTPException(
            status_code=404,
            detail="Execution report not found",
        )

    return (
        db.query(TaskExecutionReportHistory)
        .filter(
            TaskExecutionReportHistory.report_id == report_id
        )
        .order_by(
            TaskExecutionReportHistory.changed_at.asc(),
            TaskExecutionReportHistory.id.asc(),
        )
        .all()
    )


@router.get("/api/tasks/{task_id}/execution-summary")
def get_task_execution_summary(
    task_id: int,
    as_of_date: date | None = None,
    db: Session = Depends(get_db),
):
    # -----------------------------------------
    # Find task
    # -----------------------------------------

    task = (
        db.query(Task)
        .filter(Task.id == task_id)
        .first()
    )

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found",
        )

    cutoff_date = as_of_date or date.today()

    # -----------------------------------------
    # Find current quantity record
    # -----------------------------------------

    quantity = _get_task_quantity(db, task_id)

    # -----------------------------------------
    # Determine opening quantity
    # -----------------------------------------

    baseline = (
        db.query(TaskExecutionBaseline)
        .filter(
            TaskExecutionBaseline.task_id == task_id
        )
        .first()
    )

    if baseline is not None:
        opening_quantity = float(
            baseline.opening_quantity or 0
        )
    else:
        # Preserve existing cumulative actual quantity
        # until periodic reporting starts for this task.
        opening_quantity = (
            float(quantity.actual_quantity or 0)
            if quantity is not None
            else 0.0
        )

    # -----------------------------------------
    # Get reports up to the selected date
    # -----------------------------------------

    reports = (
        db.query(TaskExecutionReport)
        .filter(
            TaskExecutionReport.task_id == task_id,
            TaskExecutionReport.report_date <= cutoff_date,
        )
        .order_by(
            TaskExecutionReport.report_date.asc(),
            TaskExecutionReport.id.asc(),
        )
        .all()
    )

    # -----------------------------------------
    # Calculate cumulative quantity
    # -----------------------------------------

    period_total = sum(
        float(report.period_quantity or 0)
        for report in reports
    )

    cumulative_quantity = (
        opening_quantity + period_total
    )

    # -----------------------------------------
    # Calculate quantity progress
    # -----------------------------------------

    planned_quantity = (
        float(quantity.planned_quantity or 0)
        if quantity is not None
        else 0.0
    )

    progress = (
        min(
            cumulative_quantity / planned_quantity * 100,
            100.0,
        )
        if planned_quantity > 0
        else 0.0
    )

    # -----------------------------------------
    # Return execution summary
    # -----------------------------------------

    return {
        "task_id": task_id,
        "as_of_date": cutoff_date,
        "opening_quantity": round(opening_quantity, 3),
        "period_quantity_total": round(period_total, 3),
        "cumulative_quantity": round(cumulative_quantity, 3),
        "planned_quantity": round(planned_quantity, 3),
        "unit": quantity.unit if quantity is not None else None,
        "quantity_progress": round(progress, 2),
        "report_count": len(reports),
        "reports": reports,
    }
