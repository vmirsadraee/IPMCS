from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from database import get_db
from models import (
    Project,
    Task,
    TaskQuantity,
    TaskQuantityHistory,
    TaskProgressHistory,
    TaskDependency,
    TaskExecutionReport,
    TaskExecutionReportHistory,
    TaskExecutionBaseline,
)
from schemas import (
    ProjectCreate,
    ProjectResponse,
    ProjectProgressChildResponse,
    ProjectProgressResponse,
    WBSTaskResponse,
    ProjectWBSResponse,
    ProjectSetupCreate,
)
from task_service import resolve_planned_finish, calculate_task_progress


router = APIRouter()


# =========================================
# Projects
# =========================================

# -----------------------------------------
# Get all projects
# -----------------------------------------

@router.get(
    "/api/projects",
    response_model=list[ProjectResponse],
)
def get_projects(
    db: Session = Depends(get_db),
):
    return (
        db.query(Project)
        .order_by(Project.id)
        .all()
    )


# -----------------------------------------
# Dashboard summary
# -----------------------------------------

@router.get("/api/dashboard/summary")
def dashboard_summary(
    db: Session = Depends(get_db),
):
    projects = db.query(Project).all()

    total_projects = len(projects)

    active_projects = sum(
        1
        for project in projects
        if project.status == "active"
    )

    planning_projects = sum(
        1
        for project in projects
        if project.status == "planning"
    )

    completed_projects = sum(
        1
        for project in projects
        if project.status == "completed"
    )

    on_hold_projects = sum(
        1
        for project in projects
        if project.status == "on_hold"
    )

    return {
        "total_projects": total_projects,
        "active_projects": active_projects,
        "planning_projects": planning_projects,
        "completed_projects": completed_projects,
        "on_hold_projects": on_hold_projects,
    }


# =========================================
# Create a new project
# =========================================

@router.post(
    "/api/projects",
    response_model=ProjectResponse,
)
def create_project(
    project: ProjectCreate,
    db: Session = Depends(get_db),
):
    # -----------------------------------------
    # Normalize project code
    # -----------------------------------------

    project_code = project.code.strip()

    if not project_code:
        raise HTTPException(
            status_code=400,
            detail="Project code cannot be empty",
        )

    # -----------------------------------------
    # Check duplicate project code
    # -----------------------------------------

    existing_project = (
        db.query(Project)
        .filter(Project.code == project_code)
        .first()
    )

    if existing_project is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Project code '{project_code}' "
                "already exists."
            ),
        )

    # -----------------------------------------
    # Create project
    # -----------------------------------------

    new_project = Project(
        code=project_code,
        name=project.name.strip(),
        description=project.description,
        status=project.status,
        start_date=project.start_date,
    )

    db.add(new_project)

    try:
        db.commit()

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail=(
                f"Project code '{project_code}' "
                "already exists."
            ),
        )

    db.refresh(new_project)

    return new_project


# =========================================
# Create Project + Main WBS Atomically
# =========================================

@router.post(
    "/api/projects/setup",
    response_model=ProjectResponse,
)
def create_project_setup(
    setup: ProjectSetupCreate,
    db: Session = Depends(get_db),
):
    """
    Create the project and its initial top-level WBS
    operations as one atomic database operation.

    Either everything is created successfully,
    or everything is rolled back.
    """

    # -----------------------------------------
    # Normalize project code
    # -----------------------------------------

    project_code = setup.project.code.strip()

    if not project_code:
        raise HTTPException(
            status_code=400,
            detail="Project code cannot be empty",
        )

    # -----------------------------------------
    # Normalize project name
    # -----------------------------------------

    project_name = setup.project.name.strip()

    if not project_name:
        raise HTTPException(
            status_code=400,
            detail="Project name cannot be empty",
        )

    # -----------------------------------------
    # Check duplicate project code
    # -----------------------------------------

    existing_project = (
        db.query(Project)
        .filter(Project.code == project_code)
        .first()
    )

    if existing_project is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Project code '{project_code}' "
                "already exists."
            ),
        )

    # -----------------------------------------
    # Validate main operations
    # -----------------------------------------

    if not setup.main_operations:
        raise HTTPException(
            status_code=400,
            detail=(
                "At least one main project operation "
                "is required."
            ),
        )

    # -----------------------------------------
    # Validate operation codes and names
    # -----------------------------------------

    operation_codes = set()

    for operation in setup.main_operations:

        operation_code = operation.code.strip()
        operation_name = operation.name.strip()

        if not operation_code:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Every main project operation "
                    "must have a code."
                ),
            )

        if not operation_name:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Every main project operation "
                    "must have a name."
                ),
            )

        if operation_code in operation_codes:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Duplicate main operation code "
                    f"'{operation_code}'."
                ),
            )

        operation_codes.add(operation_code)

    # -----------------------------------------
    # Validate total weight
    # -----------------------------------------

    total_weight = sum(
        float(operation.weight)
        for operation in setup.main_operations
    )

    if round(total_weight, 3) != 100:
        raise HTTPException(
            status_code=400,
            detail=(
                "Top-level task weights must total 100. "
                f"Current total: {total_weight}"
            ),
        )

    # -----------------------------------------
    # Database transaction
    # -----------------------------------------

    try:

        # -------------------------------------
        # Create project
        # -------------------------------------

        new_project = Project(
            code=project_code,
            name=project_name,
            description=setup.project.description,
            status="planning",
            start_date=setup.project.start_date,
        )

        db.add(new_project)

        # -------------------------------------
        # Flush
        # -------------------------------------

        db.flush()

        # -------------------------------------
        # Create top-level WBS operations
        # -------------------------------------

        for operation in setup.main_operations:

            new_task = Task(
                project_id=new_project.id,
                parent_task_id=None,

                code=operation.code.strip(),
                name=operation.name.strip(),
                description=operation.description,

                status=operation.status,
                priority=operation.priority,

                progress_type=operation.progress_type,
                include_in_progress=(
                    operation.include_in_progress
                ),

                duration=operation.duration,
                planned_start=operation.planned_start,
                planned_finish=resolve_planned_finish(
                    operation.planned_start,
                    operation.duration,
                    operation.planned_finish,
                ),

                actual_start=operation.actual_start,
                actual_finish=operation.actual_finish,

                progress=operation.progress,
                weight=operation.weight,

                notes=operation.notes,
            )

            db.add(new_task)

        # -------------------------------------
        # Final database commit
        # -------------------------------------

        db.commit()

        # -------------------------------------
        # Refresh project
        # -------------------------------------

        db.refresh(new_project)

        return new_project

    except IntegrityError as exc:

        db.rollback()

        error_text = str(exc).lower()

        if "code" in error_text:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Project or task code conflict "
                    f"for project '{project_code}'."
                ),
            )

        raise HTTPException(
            status_code=400,
            detail=(
                "Project setup could not be completed "
                "because of a database constraint."
            ),
        )
    except HTTPException:
        db.rollback()
        raise

    except Exception:

        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=(
                "Project setup failed. "
                "No incomplete project data was saved."
            ),
        )


# =========================================
# Update an existing project
# =========================================

@router.put(
    "/api/projects/{project_id}",
    response_model=ProjectResponse,
)
def update_project(
    project_id: int,
    project: ProjectCreate,
    db: Session = Depends(get_db),
):
    existing_project = (
        db.query(Project)
        .filter(Project.id == project_id)
        .first()
    )

    if existing_project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    project_code = project.code.strip()

    if not project_code:
        raise HTTPException(
            status_code=400,
            detail="Project code cannot be empty",
        )

    duplicate_project = (
        db.query(Project)
        .filter(
            Project.code == project_code,
            Project.id != project_id,
        )
        .first()
    )

    if duplicate_project is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Project code '{project_code}' "
                "already exists."
            ),
        )

    existing_project.code = project_code
    existing_project.name = project.name.strip()
    existing_project.description = project.description
    existing_project.status = project.status

    # Legacy clients may omit the new field; only explicit null clears it.
    if "start_date" in project.model_fields_set:
        existing_project.start_date = project.start_date

    try:
        db.commit()

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail=(
                f"Project code '{project_code}' "
                "already exists."
            ),
        )

    db.refresh(existing_project)

    return existing_project


# =========================================
# Delete a project
# =========================================


@router.delete("/api/projects/{project_id}")
def delete_project(
    project_id: int,
    db: Session = Depends(get_db),
):
    existing_project = (
        db.query(Project)
        .filter(Project.id == project_id)
        .first()
    )

    if existing_project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    try:

        # -----------------------------------------
        # Find all project tasks
        # -----------------------------------------

        project_tasks = (
            db.query(Task)
            .filter(
                Task.project_id == project_id
            )
            .all()
        )

        task_ids = [
            task.id
            for task in project_tasks
        ]


        # -----------------------------------------
        # Delete execution report history
        # -----------------------------------------

        if task_ids:

            report_ids = [
                report_id
                for (report_id,) in db.query(
                    TaskExecutionReport.id
                ).filter(
                    TaskExecutionReport.task_id.in_(task_ids)
                ).all()
            ]

            if report_ids:
                db.query(TaskExecutionReportHistory).filter(
                    TaskExecutionReportHistory.report_id.in_(
                        report_ids
                    )
                ).delete(
                    synchronize_session=False
                )

            # -------------------------------------
            # Delete execution reports
            # -------------------------------------

            db.query(TaskExecutionReport).filter(
                TaskExecutionReport.task_id.in_(task_ids)
            ).delete(
                synchronize_session=False
            )

            # -------------------------------------
            # Delete execution baselines
            # -------------------------------------

            db.query(TaskExecutionBaseline).filter(
                TaskExecutionBaseline.task_id.in_(task_ids)
            ).delete(
                synchronize_session=False
            )


        # -----------------------------------------
        # Delete task dependencies
        # -----------------------------------------

        if task_ids:

            db.query(TaskDependency).filter(
                (
                    TaskDependency.predecessor_task_id
                    .in_(task_ids)
                )
                |
                (
                    TaskDependency.successor_task_id
                    .in_(task_ids)
                )
            ).delete(
                synchronize_session=False
            )

        # -----------------------------------------
        # Delete quantity history
        # -----------------------------------------

        if task_ids:

            quantities = (
                db.query(TaskQuantity)
                .filter(
                    TaskQuantity.task_id.in_(task_ids)
                )
                .all()
            )

            quantity_ids = [
                quantity.id
                for quantity in quantities
            ]

            if quantity_ids:

                db.query(TaskQuantityHistory).filter(
                    TaskQuantityHistory.task_quantity_id.in_(
                        quantity_ids
                    )
                ).delete(
                    synchronize_session=False
                )

            # -------------------------------------
            # Delete quantities
            # -------------------------------------

            db.query(TaskQuantity).filter(
                TaskQuantity.task_id.in_(task_ids)
            ).delete(
                synchronize_session=False
            )

            # -------------------------------------
            # Delete progress history
            # -------------------------------------

            db.query(TaskProgressHistory).filter(
                TaskProgressHistory.task_id.in_(task_ids)
            ).delete(
                synchronize_session=False
            )

        # -----------------------------------------
        # Delete all project tasks
        # -----------------------------------------

        if task_ids:

            db.query(Task).filter(
                Task.id.in_(task_ids)
            ).delete(
                synchronize_session=False
            )

        # -----------------------------------------
        # Delete project
        # -----------------------------------------

        db.delete(existing_project)

        # -----------------------------------------
        # Commit transaction
        # -----------------------------------------

        db.commit()

    except Exception:

        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Project could not be deleted.",
        )

    return {
        "message": "Project deleted successfully",
        "id": project_id,
    }

# =========================================
# Project Overall Progress
# =========================================

@router.get(
    "/api/projects/{project_id}/progress",
    response_model=ProjectProgressResponse,
)
def get_project_progress(
    project_id: int,
    db: Session = Depends(get_db),
):
    project = (
        db.query(Project)
        .filter(Project.id == project_id)
        .first()
    )

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    tasks = (
        db.query(Task)
        .filter(
            Task.project_id == project_id,
            Task.parent_task_id.is_(None),
            Task.include_in_progress.is_(True),
        )
        .order_by(Task.id)
        .all()
    )

    if not tasks:
        return {
            "project_id": project.id,
            "project_name": project.name,
            "progress": 0,
            "total_weight": 0,
            "children": [],
        }

    total_weight = sum(
        float(task.weight)
        for task in tasks
    )

    if round(total_weight, 3) != 100:

        raise HTTPException(
            status_code=400,
            detail=(
                "Top-level task weights must total 100. "
                f"Current total: {total_weight}"
            ),
        )

    project_progress = 0
    children_result = []

    for task in tasks:

        task_progress = calculate_task_progress(
            task,
            db,
        )

        task_weight = float(task.weight)

        contribution = (
            task_progress
            * task_weight
            / 100
        )

        project_progress += contribution

        children_result.append(
            ProjectProgressChildResponse(
                task_id=task.id,
                task_name=task.name,
                progress=round(
                    task_progress,
                    2,
                ),
                weight=round(
                    task_weight,
                    2,
                ),
                contribution=round(
                    contribution,
                    2,
                ),
            )
        )

    return {
        "project_id": project.id,
        "project_name": project.name,
        "progress": round(
            project_progress,
            2,
        ),
        "total_weight": round(
            total_weight,
            2,
        ),
        "children": children_result,
    }


# =========================================
# Project WBS Tree
# =========================================

@router.get(
    "/api/projects/{project_id}/wbs",
    response_model=ProjectWBSResponse,
)
def get_project_wbs(
    project_id: int,
    db: Session = Depends(get_db),
):
    project = (
        db.query(Project)
        .filter(Project.id == project_id)
        .first()
    )

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    def build_task_tree(task: Task):

        children = (
            db.query(Task)
            .filter(
                Task.project_id == project_id,
                Task.parent_task_id == task.id,
            )
            .order_by(Task.id)
            .all()
        )

        task_progress = calculate_task_progress(
            task,
            db,
        )

        return WBSTaskResponse(
            id=task.id,
            project_id=task.project_id,
            parent_task_id=task.parent_task_id,
            code=task.code,
            name=task.name,
            duration=task.duration,
            planned_start=task.planned_start,
            planned_finish=task.planned_finish,
            actual_start=task.actual_start,
            actual_finish=task.actual_finish,
            status=task.status,
            execution_state=task.execution_state,
            priority=task.priority,
            progress_type=task.progress_type,
            progress=round(task_progress, 2),
            weight=round(float(task.weight), 3),
            include_in_progress=task.include_in_progress,
            children=[
                build_task_tree(child)
                for child in children
            ],
        )

    root_tasks = (
        db.query(Task)
        .filter(
            Task.project_id == project_id,
            Task.parent_task_id.is_(None),
        )
        .order_by(Task.id)
        .all()
    )

    return ProjectWBSResponse(
        project_id=project.id,
        project_name=project.name,
        tasks=[
            build_task_tree(task)
            for task in root_tasks
        ],
    )
