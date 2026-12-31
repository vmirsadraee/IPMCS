from access_service import (begin_transaction, visible_projects, project_level, grant_owner)
from auth_routes import Principal, require_user
from datetime import datetime, timezone
from sqlalchemy import func, select

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from database import get_db
from models import (
    Project, ProjectMembership, PersonalDemoProject,
    Task,
    TaskQuantity,
    TaskQuantityHistory,
    TaskProgressHistory,
    TaskDependency,
    TaskExecutionReport,
    TaskExecutionReportHistory,
    TaskExecutionBaseline,
    ProjectScheduleBaseline,
    TaskExecutionConstraint,
    ProjectResource, ProjectResourceSettings, ProjectCostBaseline,
)
from schemas import (
    ProjectCreate,
    ProjectResponse,
    ProjectProgressResponse,
    WBSTaskResponse,
    ProjectWBSResponse,
    ProjectSetupCreate,
    NetworkScheduleResponse,
    ForecastRequest,
)
from task_service import resolve_planned_finish
from cell_service import CellProgress, validate_progress_input
from calendar_service import project_day_from_planned_date
from network_service import load_network, calculate_network
from forecast_service import calculate_forecast
from variance_service import scenario_sensitivity
from baseline_service import digest_of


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
    user: Principal = Depends(require_user),
):
    projects = visible_projects(db, user).order_by(Project.id).all()
    levels = {} if user.administrator else dict(db.query(
        ProjectMembership.project_id, ProjectMembership.access_level
    ).filter(ProjectMembership.user_id == user.id).all())
    for project in projects:
        project.access_level = "administrator" if user.administrator else levels[project.id]
    return projects


# -----------------------------------------
# Dashboard summary
# -----------------------------------------

@router.get("/api/dashboard/summary")
def dashboard_summary(
    db: Session = Depends(get_db),
    user: Principal = Depends(require_user),
):
    projects = visible_projects(db, user).all()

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
    user: Principal = Depends(require_user),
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
        grant_owner(db, user, new_project)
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

    new_project.access_level = "administrator" if user.administrator else "owner"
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
    user: Principal = Depends(require_user),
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

        validate_progress_input(operation.progress_type, operation.progress if operation.progress else None)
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

        grant_owner(db, user, new_project)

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

        new_project.access_level = "administrator" if user.administrator else "owner"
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
    user: Principal = Depends(require_user),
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

    access_level = project_level(db, user, project_id)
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

    existing_project.access_level = access_level
    return existing_project


# =========================================
# Delete a project
# =========================================


@router.delete("/api/projects/{project_id}")
def delete_project(
    project_id: int,
    db: Session = Depends(get_db),
):
    begin_transaction(db, True)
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

    if db.scalar(select(PersonalDemoProject.project_id).where(PersonalDemoProject.project_id == project_id)) is not None:
        raise HTTPException(409, "Use the personal example removal action.")

    # Accepted project baselines are historical records. Do not silently
    # destroy them through the existing project deletion workflow.
    if db.query(ProjectScheduleBaseline.id).filter_by(project_id=project_id).first():
        raise HTTPException(409, "Projects with accepted schedule baselines cannot be deleted.")
    if db.query(ProjectCostBaseline.id).filter_by(project_id=project_id).first():
        raise HTTPException(409, "Projects with accepted cost budgets cannot be deleted.")
    if db.query(ProjectResource.id).filter_by(project_id=project_id).first():
        raise HTTPException(409, "Projects with resource records cannot be deleted. Review resource history first.")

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

        db.query(ProjectResourceSettings).filter_by(project_id=project_id).delete(synchronize_session=False)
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

    cells = CellProgress(db, project.id)
    tasks = cells.children[None]
    if not tasks:
        return {
            "project_id": project.id,
            "project_name": project.name,
            "progress": 0,
            "progress_status": "valid",
            "total_weight": 0,
            "children": [],
        }

    result = cells.rollup(tasks)
    return {
        "project_id": project.id,
        "project_name": project.name,
        "progress": result.progress,
        "progress_status": result.status,
        "total_weight": result.total_weight,
        "children": cells.breakdown(tasks, result),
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

    cells = CellProgress(db, project.id)

    def build_task_tree(task: Task):
        children = cells.children[task.id]

        fields = cells.fields(task)
        return WBSTaskResponse(
            id=task.id,
            project_id=task.project_id,
            parent_task_id=task.parent_task_id,
            code=task.code,
            name=task.name,
            planned_start_day_from_date=project_day_from_planned_date(
                project.start_date, fields["planned_start"],
            ),
            planned_finish_day_from_date=project_day_from_planned_date(
                project.start_date, fields["planned_finish"],
            ),
            status=task.status,
            execution_state=task.execution_state,
            priority=task.priority,
            **fields,
            weight=round(float(task.weight), 3),
            include_in_progress=task.include_in_progress,
            children=[
                build_task_tree(child)
                for child in children
            ],
        )

    root_tasks = cells.children[None]

    return ProjectWBSResponse(
        project_id=project.id,
        project_name=project.name,
        schedule_reference_date=project.start_date,
        tasks=[
            build_task_tree(task)
            for task in root_tasks
        ],
    )



@router.get(
    "/api/projects/{project_id}/network-schedule",
    response_model=NetworkScheduleResponse,
)
def get_project_network_schedule(project_id: int, db: Session = Depends(get_db)):
    """Read-only CPM projection, independent of stored plans and actuals."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    tasks, links = load_network(db, project.id)
    return calculate_network(project, tasks, links)

@router.post("/api/projects/{project_id}/schedule-forecast")
def preview_project_forecast(project_id: int, payload: ForecastRequest, db: Session = Depends(get_db)):
    """POST only transports scenario inputs. Neither the scenario nor dates are written."""
    begin_transaction(db)  # coherent SQLite snapshot
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    tasks, links = load_network(db, project.id)
    inputs = {row.task_id: row for row in payload.inputs}
    ids = {task.id for task in tasks}
    if len(inputs) != len(payload.inputs) or not inputs.keys() <= ids:
        raise HTTPException(422, "Each scenario input must identify a distinct cell in this project.")
    baseline = None
    if payload.baseline_version is not None:
        baseline = db.query(ProjectScheduleBaseline).filter_by(
            project_id=project_id, version=payload.baseline_version,
        ).first()
        if baseline is None:
            raise HTTPException(404, "Schedule baseline not found")
        if (baseline.digest != digest_of(baseline.snapshot)
                or baseline.planned_finish.isoformat() != baseline.snapshot["planned_finish"]):
            raise HTTPException(409, "Baseline integrity check failed.")
    cells = CellProgress(db, project_id)
    open_counts = dict(db.query(TaskExecutionConstraint.task_id, func.count()).join(
        Task, Task.id == TaskExecutionConstraint.task_id,
    ).filter(Task.project_id == project_id, TaskExecutionConstraint.status == "open").group_by(
        TaskExecutionConstraint.task_id,
    ).all())
    day = datetime.now(timezone.utc).date()
    result = calculate_forecast(
        project, tasks, links, cells, open_counts, inputs, day, baseline,
        project_not_before=payload.project_not_before,
    )
    if payload.analyze_sensitivity:
        result["sensitivity"] = scenario_sensitivity(
            project, tasks, links, cells, open_counts, inputs, day, baseline,
            payload.project_not_before, result,
        )
    return result
