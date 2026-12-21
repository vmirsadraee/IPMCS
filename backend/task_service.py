from fastapi import HTTPException
from sqlalchemy.orm import Session
from datetime import date
from calendar_service import calculate_finish_date
from models import (
    Task,
    TaskQuantity,
    TaskDependency,
    TaskExecutionConstraint,
)
from schemas import TaskBlockingReason


# =========================================
# Resolve Planned Finish
# =========================================
def resolve_planned_finish(
    planned_start: date | str | None,
    duration: int | None,
    planned_finish: date | str | None,
) -> str | None:

    if planned_start is None or duration is None:

        if isinstance(planned_finish, date):
            return planned_finish.isoformat()

        return planned_finish

    try:
        if isinstance(planned_start, str):
            planned_start = date.fromisoformat(
                planned_start
            )

        finish_date = calculate_finish_date(
            planned_start,
            duration,
        )

        return finish_date.isoformat()

    except (ValueError, OverflowError) as exc:
        raise HTTPException(
            status_code=422,
            detail="Invalid planned start or duration.",
        ) from exc
# =========================================
# Calculate Task Progress - Recursive
# =========================================

def calculate_task_progress(
    task: Task,
    db: Session,
) -> float:

    # -----------------------------------------
    # Manual Progress
    # -----------------------------------------

    if task.progress_type == "manual":
        return float(task.progress)

    # -----------------------------------------
    # Quantity Progress
    # -----------------------------------------

    if task.progress_type == "quantity":

        quantity = (
            db.query(TaskQuantity)
            .filter(TaskQuantity.task_id == task.id)
            .order_by(TaskQuantity.id.desc())
            .first()
        )

        if quantity is None:
            return 0

        planned = float(quantity.planned_quantity)
        actual = float(quantity.actual_quantity)

        if planned <= 0:
            return 0

        return min(
            (actual / planned) * 100,
            100,
        )

    # -----------------------------------------
    # Weighted Progress - Recursive
    # -----------------------------------------

    if task.progress_type == "weighted":

        children = (
            db.query(Task)
            .filter(
                Task.parent_task_id == task.id,
                Task.include_in_progress.is_(True),
            )
            .order_by(Task.id)
            .all()
        )

        if not children:
            return 0

        total_weight = sum(
            float(child.weight)
            for child in children
        )

        if round(total_weight, 3) != 100:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Child task weights must total 100. "
                    f"Task {task.id} total weight: "
                    f"{total_weight}"
                ),
            )

        weighted_progress = 0

        for child in children:

            child_progress = calculate_task_progress(
                child,
                db,
            )

            weighted_progress += (
                child_progress
                * float(child.weight)
                / 100
            )

        return round(weighted_progress, 2)

    # -----------------------------------------
    # Unsupported Progress Type
    # -----------------------------------------

    raise HTTPException(
        status_code=400,
        detail=(
            "Unsupported progress_type. "
            "Allowed values are: "
            "manual, quantity, weighted"
        ),
    )

# =========================================
# Dependency Validation
# =========================================

def dependency_would_create_cycle(
    db: Session,
    predecessor_task_id: int,
    successor_task_id: int,
) -> bool:
    """
    Check whether adding:

        predecessor -> successor

    would create a circular dependency.

    A cycle is created if the successor can
    already reach the predecessor through
    existing downstream dependencies.
    """

    visited = set()
    stack = [successor_task_id]

    while stack:
        current_task_id = stack.pop()

        if current_task_id == predecessor_task_id:
            return True

        if current_task_id in visited:
            continue

        visited.add(current_task_id)

        downstream_dependencies = (
            db.query(TaskDependency)
            .filter(
                TaskDependency.predecessor_task_id
                == current_task_id
            )
            .all()
        )

        for dependency in downstream_dependencies:
            next_task_id = dependency.successor_task_id

            if next_task_id not in visited:
                stack.append(next_task_id)

    return False

# =========================================
# Calculate Task Readiness
# =========================================
def calculate_task_readiness(
    task: Task,
    db: Session,
):
    """
    Determine whether a task is ready to START.

    FS: predecessor must be completed.
    SS: predecessor must have started.
    FF: constrains task finish, not task start.
    SF: constrains task finish, not task start.

    Time-based lag calculations belong to scheduling logic.
    """

    dependencies = (
        db.query(TaskDependency)
        .filter(
            TaskDependency.successor_task_id == task.id
        )
        .order_by(TaskDependency.id)
        .all()
    )

    blocking_reasons = []

    for dependency in dependencies:
        predecessor = (
            db.query(Task)
            .filter(
                Task.id == dependency.predecessor_task_id
            )
            .first()
        )

        if predecessor is None:
            continue

        dependency_type = dependency.dependency_type.upper()

        # Finish-to-Start: predecessor must be completed.
        if dependency_type == "FS":
            is_blocked = predecessor.status != "completed"
            reason = "Predecessor task must be completed."

        # Start-to-Start: predecessor must have started.
        elif dependency_type == "SS":
            is_blocked = predecessor.status == "not_started"
            reason = "Predecessor task must have started."

        # FF and SF constrain finish timing, not start readiness.
        elif dependency_type in {"FF", "SF"}:
            continue

        else:
            # Fail safely if unsupported dependency data exists.
            blocking_reasons.append(
                TaskBlockingReason(
                    predecessor_task_id=predecessor.id,
                    predecessor_task_name=predecessor.name,
                    predecessor_status=predecessor.status,
                    dependency_type=dependency_type,
                    reason="Unsupported dependency type.",
                )
            )
            continue

        if is_blocked:
            blocking_reasons.append(
                TaskBlockingReason(
                    predecessor_task_id=predecessor.id,
                    predecessor_task_name=predecessor.name,
                    predecessor_status=predecessor.status,
                    dependency_type=dependency_type,
                    reason=reason,
                )
            )
        # -----------------------------------------
    # Open execution constraints
    # -----------------------------------------

    open_constraints = (
        db.query(TaskExecutionConstraint)
        .filter(
            TaskExecutionConstraint.task_id == task.id,
            TaskExecutionConstraint.status == "open",
        )
        .order_by(TaskExecutionConstraint.id)
        .all()
    )

    for constraint in open_constraints:
        blocking_reasons.append(
            TaskBlockingReason(
                source="execution_constraint",
                constraint_id=constraint.id,
                constraint_type=constraint.constraint_type,
                constraint_status=constraint.status,
                reason=(
                    f"Open execution constraint: "
                    f"{constraint.description}"
                ),
            )
        )
    readiness = "blocked" if blocking_reasons else "ready"

    return readiness, blocking_reasons
# =========================================
# Refresh Task Execution State
# =========================================

def refresh_task_execution_state(
    task: Task,
    db: Session,
):
    readiness, _ = calculate_task_readiness(
        task,
        db,
    )

    task.execution_state = readiness

    return readiness

# =========================================
# Refresh Successor Execution States
# Recursive Dependency Propagation
# =========================================

def refresh_successor_execution_states(
    task: Task,
    db: Session,
):
    """
    Recalculate execution readiness through the
    complete downstream dependency chain.

    Example:

        A -> B -> C -> D

    If A changes, B is refreshed.
    If B readiness changes, C is refreshed.
    Then D is refreshed, and so on.

    The function prevents infinite loops by keeping
    track of already processed task IDs.
    """

    queue = [task.id]
    processed_task_ids = set()
    refreshed_task_ids = set()

    while queue:

        current_task_id = queue.pop(0)

        if current_task_id in processed_task_ids:
            continue

        processed_task_ids.add(current_task_id)

        # -----------------------------------------
        # Find direct successors
        # -----------------------------------------

        dependencies = (
            db.query(TaskDependency)
            .filter(
                TaskDependency.predecessor_task_id
                == current_task_id
            )
            .order_by(TaskDependency.id)
            .all()
        )

        for dependency in dependencies:

            successor = (
                db.query(Task)
                .filter(
                    Task.id
                    == dependency.successor_task_id
                )
                .first()
            )

            if successor is None:
                continue

            # -------------------------------------
            # Refresh successor readiness
            # -------------------------------------

            old_state = successor.execution_state

            new_state = refresh_task_execution_state(
                successor,
                db,
            )

            refreshed_task_ids.add(
                successor.id
            )

            # -------------------------------------
            # Continue propagation
            #
            # Even if the state did not change,
            # continue through the chain because
            # the successor's state is an input to
            # other logic in future extensions.
            # -------------------------------------

            if successor.id not in processed_task_ids:

                queue.append(
                    successor.id
                )

            # -----------------------------------------

    return refreshed_task_ids
