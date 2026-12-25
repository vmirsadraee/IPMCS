from access_service import require_task_access
from auth_routes import Principal, require_user
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from datetime import datetime
from database import get_db
from network_service import load_network, expanded_cycle_on_create
from models import Task, TaskDependency, TaskExecutionConstraint
from schemas import (
    TaskDependencyCreate,
    TaskDependencyResponse,
    TaskReadinessResponse,
    TaskExecutionConstraintCreate,
    TaskExecutionConstraintUpdate,
    TaskExecutionConstraintResponse,
)
from task_service import (
    dependency_would_create_cycle,
    calculate_task_readiness,
    refresh_task_execution_state,
    refresh_successor_execution_states,
)


router = APIRouter()


# =========================================
# Task Dependencies
# =========================================

@router.post(
    "/api/task-dependencies",
    response_model=TaskDependencyResponse,
)
def create_task_dependency(
    dependency: TaskDependencyCreate,
    db: Session = Depends(get_db),
    user: Principal = Depends(require_user),
):
    require_task_access(db, user, dependency.predecessor_task_id, "edit")
    require_task_access(db, user, dependency.successor_task_id, "edit")
    # -----------------------------------------
    # Self dependency
    # -----------------------------------------

    if (
        dependency.predecessor_task_id
        == dependency.successor_task_id
    ):
        raise HTTPException(
            status_code=400,
            detail="A task cannot depend on itself.",
        )

    # -----------------------------------------
    # Validate dependency type
    # -----------------------------------------

    allowed_types = {
        "FS",
        "SS",
        "FF",
        "SF",
    }

    dependency_type = (
        dependency.dependency_type
        .strip()
        .upper()
    )

    if dependency_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported dependency type. "
                "Allowed values: FS, SS, FF, SF."
            ),
        )

    # -----------------------------------------
    # Find predecessor
    # -----------------------------------------

    predecessor = (
        db.query(Task)
        .filter(
            Task.id
            == dependency.predecessor_task_id
        )
        .first()
    )

    if predecessor is None:
        raise HTTPException(
            status_code=404,
            detail="Predecessor task not found.",
        )

    # -----------------------------------------
    # Find successor
    # -----------------------------------------

    successor = (
        db.query(Task)
        .filter(
            Task.id
            == dependency.successor_task_id
        )
        .first()
    )

    if successor is None:
        raise HTTPException(
            status_code=404,
            detail="Successor task not found.",
        )

    # -----------------------------------------
    # Same project validation
    # -----------------------------------------

    if predecessor.project_id != successor.project_id:
        raise HTTPException(
            status_code=400,
            detail=(
                "Tasks from different projects "
                "cannot have a dependency."
            ),
        )

    # -----------------------------------------
    # Duplicate dependency
    # -----------------------------------------

    existing_dependency = (
        db.query(TaskDependency)
        .filter(
            TaskDependency.predecessor_task_id
            == dependency.predecessor_task_id,

            TaskDependency.successor_task_id
            == dependency.successor_task_id,
        )
        .first()
    )

    if existing_dependency is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "This task dependency already exists."
            ),
        )

    # -----------------------------------------
    # Circular dependency validation
    # -----------------------------------------

    if dependency_would_create_cycle(
        db,
        dependency.predecessor_task_id,
        dependency.successor_task_id,
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Circular task dependency is not allowed."
            ),
        )

    # A summary FS edge can imply a cycle through descendants even when
    # the stored task-to-task dependency graph has no ordinary cycle.
    network_tasks, network_links = load_network(db, predecessor.project_id)
    if expanded_cycle_on_create(network_tasks, network_links, dependency):
        raise HTTPException(
            status_code=400,
            detail="Circular dependency through the cellular hierarchy is not allowed.",
        )

    # -----------------------------------------
    # Create dependency
    # -----------------------------------------

    new_dependency = TaskDependency(
        predecessor_task_id=(
            dependency.predecessor_task_id
        ),
        successor_task_id=(
            dependency.successor_task_id
        ),
        dependency_type=dependency_type,
        lag_days=dependency.lag_days,
    )

    db.add(new_dependency)
    try:
        # Refresh the new successor's readiness.
        refresh_task_execution_state(
            successor,
            db,
        )

        # Refresh all downstream successors.
        refresh_successor_execution_states(
            successor,
            db,
        )

        # Save the dependency and readiness changes
        # together in one transaction.
        db.commit()

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail=(
                "Task dependency already exists."
            ),
        )

    db.refresh(new_dependency)

    return new_dependency

# =========================================
# Get Task Dependencies
# =========================================

@router.get(
    "/api/tasks/{task_id}/dependencies",
    response_model=list[TaskDependencyResponse],
)
def get_task_dependencies(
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
            detail="Task not found.",
        )

    dependencies = (
        db.query(TaskDependency)
        .filter(
            (
                TaskDependency.predecessor_task_id
                == task_id
            )
            |
            (
                TaskDependency.successor_task_id
                == task_id
            )
        )
        .order_by(TaskDependency.id)
        .all()
    )

    return dependencies

# =========================================
# Delete Task Dependency
# =========================================

@router.delete(
    "/api/task-dependencies/{dependency_id}"
)
def delete_task_dependency(
    dependency_id: int,
    db: Session = Depends(get_db),
):
    dependency = (
        db.query(TaskDependency)
        .filter(
            TaskDependency.id
            == dependency_id
        )
        .first()
    )

    if dependency is None:
        raise HTTPException(
            status_code=404,
            detail="Task dependency not found.",
        )

    # -----------------------------------------
    # Keep task IDs before deleting dependency
    # -----------------------------------------

    predecessor_task_id = (
        dependency.predecessor_task_id
    )

    successor_task_id = (
        dependency.successor_task_id
    )

    # -----------------------------------------
    # Delete dependency
    # -----------------------------------------

    db.delete(dependency)

    db.flush()

    # -----------------------------------------
    # Find successor
    # -----------------------------------------

    successor = (
        db.query(Task)
        .filter(
            Task.id == successor_task_id
        )
        .first()
    )

    # -----------------------------------------
    # Refresh successor readiness
    # -----------------------------------------

    if successor is not None:

        refresh_task_execution_state(
            successor,
            db,
        )

        # -------------------------------------
        # Propagate through downstream chain
        # -------------------------------------

        refresh_successor_execution_states(
            successor,
            db,
        )

    # -----------------------------------------
    # Commit changes
    # -----------------------------------------

    db.commit()

    return {
        "message": (
            "Task dependency deleted successfully."
        ),
        "id": dependency_id,
        "predecessor_task_id": (
            predecessor_task_id
        ),
        "successor_task_id": (
            successor_task_id
        ),
    }

# =========================================
# Task Readiness
# =========================================

@router.get(
    "/api/tasks/{task_id}/readiness",
    response_model=TaskReadinessResponse,
)
def get_task_readiness(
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
            detail="Task not found.",
        )

    readiness, blocking_reasons = (
        calculate_task_readiness(
            task,
            db,
        )
    )

    # -----------------------------------------
    # Store current execution state
    # -----------------------------------------

    refresh_task_execution_state(
        task,
        db,
    )

    db.commit()

    return {
        "task_id": task.id,
        "task_name": task.name,
        "readiness": readiness,
        "blocking_reasons": blocking_reasons,
    }

# =========================================
# Task Execution Constraints API
# =========================================

ALLOWED_CONSTRAINT_TYPES = {
    "materials",
    "equipment",
    "manpower",
    "permit",
    "documents",
    "access",
    "safety",
    "other",
}


@router.post(
    "/api/tasks/{task_id}/execution-constraints",
    response_model=TaskExecutionConstraintResponse,
    status_code=201,
)
def create_task_execution_constraint(
    task_id: int,
    payload: TaskExecutionConstraintCreate,
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id).first()

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found.",
        )

    constraint_type = payload.constraint_type.strip().lower()
    description = payload.description.strip()

    if constraint_type not in ALLOWED_CONSTRAINT_TYPES:
        raise HTTPException(
            status_code=422,
            detail=(
                "Unsupported constraint_type. Allowed values: "
                + ", ".join(sorted(ALLOWED_CONSTRAINT_TYPES))
            ),
        )

    if not description:
        raise HTTPException(
            status_code=422,
            detail="Constraint description cannot be empty.",
        )

    constraint = TaskExecutionConstraint(
        task_id=task_id,
        constraint_type=constraint_type,
        description=description,
        status="open",
    )

    db.add(constraint)
    db.flush()

    refresh_task_execution_state(task, db)

    db.commit()
    db.refresh(constraint)

    return constraint


@router.get(
    "/api/tasks/{task_id}/execution-constraints",
    response_model=list[TaskExecutionConstraintResponse],
)
def list_task_execution_constraints(
    task_id: int,
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id).first()

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found.",
        )

    return (
        db.query(TaskExecutionConstraint)
        .filter(TaskExecutionConstraint.task_id == task_id)
        .order_by(TaskExecutionConstraint.id)
        .all()
    )


@router.put(
    "/api/execution-constraints/{constraint_id}",
    response_model=TaskExecutionConstraintResponse,
)
def update_task_execution_constraint(
    constraint_id: int,
    payload: TaskExecutionConstraintUpdate,
    db: Session = Depends(get_db),
):
    constraint = (
        db.query(TaskExecutionConstraint)
        .filter(TaskExecutionConstraint.id == constraint_id)
        .first()
    )

    if constraint is None:
        raise HTTPException(
            status_code=404,
            detail="Execution constraint not found.",
        )

    task = db.query(Task).filter(
        Task.id == constraint.task_id
    ).first()

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found.",
        )

    changes = payload.model_dump(exclude_unset=True)

    if "constraint_type" in changes:
        new_type = changes["constraint_type"]

        if new_type is None:
            raise HTTPException(
                status_code=422,
                detail="Constraint type cannot be null.",
            )

        new_type = new_type.strip().lower()

        if new_type not in ALLOWED_CONSTRAINT_TYPES:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Unsupported constraint_type. Allowed values: "
                    + ", ".join(sorted(ALLOWED_CONSTRAINT_TYPES))
                ),
            )

        constraint.constraint_type = new_type

    if "description" in changes:
        new_description = changes["description"]

        if new_description is None or not new_description.strip():
            raise HTTPException(
                status_code=422,
                detail="Constraint description cannot be empty.",
            )

        constraint.description = new_description.strip()

    if "status" in changes:
        new_status = changes["status"]

        if new_status not in {"open", "resolved"}:
            raise HTTPException(
                status_code=422,
                detail="Status must be 'open' or 'resolved'.",
            )

        constraint.status = new_status

        if new_status == "resolved":
            if constraint.resolved_at is None:
                constraint.resolved_at = datetime.utcnow()
        else:
            constraint.resolved_at = None

    constraint.updated_at = datetime.utcnow()

    refresh_task_execution_state(task, db)

    db.commit()
    db.refresh(constraint)

    return constraint
