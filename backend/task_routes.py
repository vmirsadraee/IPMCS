from access_service import begin_transaction, require_project_permission, require_task_access, visible_project_ids
from auth_routes import Principal, require_user
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import Project, Task, TaskProgressHistory
from schemas import (
    TaskCreate,
    TaskResponse,
    TaskUpdate,
    TaskProgressHistoryResponse,
    WeightedProgressResponse,
    WeightValidationResponse,
)
from task_service import (
    resolve_planned_finish,
    calculate_task_readiness,
    refresh_task_execution_state,
    refresh_successor_execution_states,
)


from cell_service import (
    CellProgress, has_children, has_independent_execution, require_safe_parent,
    require_safe_detach, validate_progress_input, SCHEDULE_FIELDS,
)

router = APIRouter()


def serialize_task(task: Task, cells: CellProgress):
    return TaskResponse.model_validate({
        **{column.name: getattr(task, column.name) for column in Task.__table__.columns},
        **cells.fields(task),
    })


# =========================================
# Tasks
# =========================================

# -----------------------------------------
# Get all tasks
# -----------------------------------------

@router.get(
    "/api/tasks",
    response_model=list[TaskResponse],
)
def get_tasks(
    db: Session = Depends(get_db),
    user: Principal = Depends(require_user),
):
    cells = CellProgress(db, project_ids=None if user.administrator else visible_project_ids(user))
    return [serialize_task(task, cells) for task in cells.tasks]


# =========================================
# Create a new task
# =========================================

@router.post(
    "/api/tasks",
    response_model=TaskResponse,
)
def create_task(
    task: TaskCreate,
    db: Session = Depends(get_db),
    user: Principal = Depends(require_user),
):
    # Serialize leaf-to-composite validation with resource assignments.
    begin_transaction(db, True)
    require_project_permission(db, user, task.project_id, "edit")
    if task.parent_task_id is not None:
        require_task_access(db, user, task.parent_task_id, "edit")
    # -----------------------------------------
    # Check project
    # -----------------------------------------

    project = (
        db.query(Project)
        .filter(Project.id == task.project_id)
        .first()
    )

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    # -----------------------------------------
    # Check parent task
    # -----------------------------------------

    if task.parent_task_id is not None:

        parent_task = (
            db.query(Task)
            .filter(Task.id == task.parent_task_id)
            .first()
        )

        if parent_task is None:
            raise HTTPException(
                status_code=404,
                detail="Parent task not found",
            )

        if parent_task.project_id != task.project_id:
            raise HTTPException(
                status_code=400,
                detail="Parent task belongs to another project",
            )

    # -----------------------------------------
    # Create task
    # -----------------------------------------

    if task.parent_task_id is not None:
        require_safe_parent(db, parent_task)
    validate_progress_input(task.progress_type, task.progress if task.progress else None)

    new_task = Task(
        project_id=task.project_id,
        parent_task_id=task.parent_task_id,
        code=task.code,
        name=task.name,
        description=task.description,
        status=task.status,
        execution_state="not_evaluated",
        priority=task.priority,
        progress_type=task.progress_type,
        duration=task.duration,
        planned_start=task.planned_start,
        planned_finish=resolve_planned_finish(
            task.planned_start,
            task.duration,
            task.planned_finish,
        ),
        actual_start=task.actual_start,
        actual_finish=task.actual_finish,
        progress=task.progress,
        weight=task.weight,
        include_in_progress=task.include_in_progress,
        notes=task.notes,
    )

    db.add(new_task)
    db.flush()

    # Evaluate readiness after the task has an ID.
    refresh_task_execution_state(
        new_task,
        db,
    )

    db.commit()
    db.refresh(new_task)

    return serialize_task(new_task, CellProgress(db, new_task.project_id))


# =========================================
# Update Task
# =========================================

@router.put(
    "/api/tasks/{task_id}",
    response_model=TaskResponse,
)
def update_task(
    task_id: int,
    task: TaskUpdate,
    db: Session = Depends(get_db),
    user: Principal = Depends(require_user),
):
    begin_transaction(db, True)
    if task.parent_task_id is not None:
        require_task_access(db, user, task.parent_task_id, "edit")
    # -----------------------------------------
    # Find task
    # -----------------------------------------

    existing_task = (
        db.query(Task)
        .filter(Task.id == task_id)
        .first()
    )

    if existing_task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found",
        )

    # -----------------------------------------
    # Keep old values
    # -----------------------------------------

    old_progress = float(existing_task.progress)

    old_schedule = (
        existing_task.duration,
        existing_task.planned_start,
        existing_task.planned_finish,
    )

    old_parent_task_id = existing_task.parent_task_id
    # -----------------------------------------
    # Validate Parent Task
    # -----------------------------------------

    if task.parent_task_id is not None:

        if task.parent_task_id == task_id:
            raise HTTPException(
                status_code=400,
                detail="A task cannot be its own parent",
            )

        parent_task = (
            db.query(Task)
            .filter(Task.id == task.parent_task_id)
            .first()
        )

        if parent_task is None:
            raise HTTPException(
                status_code=404,
                detail="Parent task not found",
            )

        if parent_task.project_id != existing_task.project_id:
            raise HTTPException(
                status_code=400,
                detail="Parent task belongs to another project",
            )

        # -----------------------------------------
        # Prevent circular hierarchy
        # -----------------------------------------

        current_parent_id = parent_task.id

        while current_parent_id is not None:

            if current_parent_id == task_id:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Circular task hierarchy "
                        "is not allowed"
                    ),
                )

            current_parent = (
                db.query(Task)
                .filter(
                    Task.id == current_parent_id
                )
                .first()
            )

            if current_parent is None:
                break

            current_parent_id = (
                current_parent.parent_task_id
            )

# -----------------------------------------
# Determine proposed parent
# -----------------------------------------

    if "parent_task_id" in task.model_fields_set:
        new_parent_task_id = task.parent_task_id
    else:
        new_parent_task_id = existing_task.parent_task_id

    if new_parent_task_id != old_parent_task_id:
        if new_parent_task_id is not None:
            require_safe_parent(db, parent_task)
        if old_parent_task_id is not None:
            old_parent = db.get(Task, old_parent_task_id)
            if old_parent is not None:
                require_safe_detach(db, old_parent, task_id)

    # Rollups are structural. Unbalanced intermediate sibling weights
    # are allowed during preparation, but no authoritative percentage
    # is returned until the included weights total exactly 100.
    composite = has_children(db, task_id)
    if composite:
        if task.model_fields_set.intersection(SCHEDULE_FIELDS):
            raise HTTPException(
                status_code=409,
                detail="Composite cell dates and duration are calculated from children and cannot be entered directly.",
            )
        if task.progress_type not in (None, "weighted") or task.progress is not None:
            raise HTTPException(
                status_code=409,
                detail="Composite cell progress is calculated from children and cannot be entered directly.",
            )
    else:
        method = task.progress_type if task.progress_type is not None else existing_task.progress_type
        validate_progress_input(method, task.progress)
        if (
            method == "weighted" and existing_task.progress_type != "weighted"
            and has_independent_execution(db, existing_task)
        ):
            raise HTTPException(
                status_code=409,
                detail="Cannot convert a leaf with execution data to an empty weighted placeholder.",
            )

    # -----------------------------------------
    # Update fields
    # -----------------------------------------

    if "parent_task_id" in task.model_fields_set:
        existing_task.parent_task_id = (
        task.parent_task_id
        )

    if task.code is not None:
        existing_task.code = task.code

    if task.name is not None:
        existing_task.name = task.name

    if task.description is not None:
        existing_task.description = (
            task.description
        )

    if task.status is not None:
        existing_task.status = task.status

    if task.priority is not None:
        existing_task.priority = task.priority

    # Do not overwrite the stored legacy method of a composite.
    if not composite and task.progress_type is not None:
        existing_task.progress_type = task.progress_type

    if task.include_in_progress is not None:
        existing_task.include_in_progress = (
            task.include_in_progress
        )

    if "duration" in task.model_fields_set: existing_task.duration = task.duration

    if "planned_start" in task.model_fields_set:
        existing_task.planned_start = task.planned_start

    if "planned_finish" in task.model_fields_set:
        existing_task.planned_finish = task.planned_finish

    new_schedule = (
        existing_task.duration,
        existing_task.planned_start,
        existing_task.planned_finish,
    )

    if new_schedule != old_schedule:
        existing_task.planned_finish = resolve_planned_finish(
            existing_task.planned_start,
            existing_task.duration,
            existing_task.planned_finish,
        )

    if "actual_start" in task.model_fields_set:
        existing_task.actual_start = task.actual_start


    if "actual_finish" in task.model_fields_set:
        existing_task.actual_finish = task.actual_finish
    # -----------------------------------------
    # Update progress + history
    # -----------------------------------------

    if task.progress is not None:

        new_progress = float(task.progress)

        existing_task.progress = new_progress

        if new_progress != old_progress:

            progress_change = (
                new_progress - old_progress
            )

            history = TaskProgressHistory(
                task_id=existing_task.id,
                previous_progress=old_progress,
                recorded_progress=new_progress,
                progress_change=progress_change,
            )

            db.add(history)

    # -----------------------------------------
    # Update weight
    # -----------------------------------------

    if task.weight is not None:
        existing_task.weight = task.weight

    # -----------------------------------------
    # Update notes
    # -----------------------------------------

    if task.notes is not None:
        existing_task.notes = task.notes

    # -----------------------------------------
    # Update execution state
    # -----------------------------------------
# -----------------------------------------
# Update execution state
# -----------------------------------------

    readiness, _ = calculate_task_readiness(
        existing_task,
        db,
    )

    existing_task.execution_state = readiness

    # -----------------------------------------
    # Propagate readiness to successors
    # -----------------------------------------

    refresh_successor_execution_states(
        existing_task,
        db,
    )

    # -----------------------------------------
    # Commit all execution-state changes
    # -----------------------------------------

    db.commit()

    db.refresh(existing_task)

    return serialize_task(existing_task, CellProgress(db, existing_task.project_id))


# =========================================
# Task Progress History
# =========================================

@router.get(
    "/api/tasks/{task_id}/progress-history",
    response_model=list[TaskProgressHistoryResponse],
)
def get_task_progress_history(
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

    history = (
        db.query(TaskProgressHistory)
        .filter(
            TaskProgressHistory.task_id == task_id
        )
        .order_by(
            TaskProgressHistory.recorded_at
        )
        .all()
    )

    return history


# =========================================
# Weighted Task Progress
# =========================================

@router.get(
    "/api/tasks/{task_id}/weighted-progress",
    response_model=WeightedProgressResponse,
)
def get_weighted_task_progress(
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

    cells = CellProgress(db, task.project_id)
    children = cells.children[task.id]
    result = cells.rollup(children)
    return {
        "task_id": task.id,
        "task_name": task.name,
        "progress_type": cells.method(task),
        "progress": result.progress,
        "progress_status": result.status if children else "awaiting_children",
        "total_weight": result.total_weight,
        "children": cells.breakdown(children, result),
    }


# =========================================
# Validate Task Weights
# =========================================

@router.get(
    "/api/tasks/{task_id}/validate-weights",
    response_model=WeightValidationResponse,
)
def validate_task_weights(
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

    children = (
        db.query(Task)
        .filter(
            Task.parent_task_id == task_id,
            Task.include_in_progress.is_(True),
        )
        .order_by(Task.id)
        .all()
    )

    if not children:
        return {
            "task_id": task.id,
            "task_name": task.name,
            "total_weight": 0,
            "is_valid": False,
        }

    total_weight = sum(
        float(child.weight)
        for child in children
    )

    is_valid = (
        round(total_weight, 3) == 100
    )

    return {
        "task_id": task.id,
        "task_name": task.name,
        "total_weight": round(
            total_weight,
            3,
        ),
        "is_valid": is_valid,
    }
