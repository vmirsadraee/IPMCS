"""Project-level authorization for all domain routes; independent of the UI.

A member sees only explicitly assigned projects. The guard checks project
membership within the same database transaction used by the endpoint, so
revocation cannot race a protected write. Existence and denied access share
the same 404 response. New collection endpoints require explicit review.
"""
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth_routes import Principal, require_user, require_current_session
from account_audit import record_event
from database import get_db
from models import (Project, ProjectMembership, Task, TaskDependency, TaskExecutionConstraint,
                    TaskExecutionReport, TaskQuantity)


def begin_transaction(db, write=False):
    """SQLite transaction shared by authorization and existing domain services."""
    connection = db.connection()
    if not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")


def not_found():
    raise HTTPException(404, "Record not found.")


def visible_project_ids(user: Principal):
    return select(ProjectMembership.project_id).where(ProjectMembership.user_id == user.id)


def visible_projects(db, user: Principal):
    query = db.query(Project)
    if not user.administrator:
        query = query.filter(Project.id.in_(visible_project_ids(user)))
    return query


def project_level(db, user: Principal, project_id: int) -> str:
    if user.administrator:
        return "administrator"
    row = db.get(ProjectMembership, (project_id, user.id))
    if row is None:
        not_found()
    return row.access_level


def expose_project_level(db, user: Principal, project):
    project.access_level = project_level(db, user, project.id)
    return project


def grant_owner(db, user: Principal, project):
    db.flush()
    db.add(ProjectMembership(project_id=project.id, user_id=user.id, access_level="owner"))
    record_event(db, actor=user.username, action="membership_granted", target=user.username, project=project, current="owner")


# Existing "member" grants retain their prior edit + approval authority.
# New editor has no acceptance authority, viewer cannot write, and manager
# can delegate only lower-level access on their assigned projects.
PROJECT_PERMISSIONS = {
    "administrator": frozenset({"read","edit","approve","manage","delete"}),
    "owner": frozenset({"read","edit","approve","manage","delete"}),
    "manager": frozenset({"read","edit","approve","manage"}),
    "member": frozenset({"read","edit","approve"}),
    "editor": frozenset({"read","edit"}),
    "viewer": frozenset({"read"}),
}


def require_project_permission(db, user: Principal, project_id: int, permission: str = "read"):
    level = project_level(db, user, project_id)
    if permission not in PROJECT_PERMISSIONS.get(level, ()):
        raise HTTPException(403, "Project permission denied.")
    return level


def require_owned_project(db, user: Principal, project_id: int):
    require_project_permission(db, user, project_id, "delete")


def require_task_access(db, user: Principal, task_id: int, permission: str = "read"):
    if user.administrator:
        return
    project_id = db.scalar(select(Task.project_id).where(Task.id == task_id))
    if project_id is None:
        not_found()
    require_project_permission(db, user, project_id, permission)


# Project approvals are explicit operations, not general editing.
APPROVAL_ROUTES = {
    "/api/projects/{project_id}/schedule-baselines",
    "/api/projects/{project_id}/cost-budgets",
}


# Collections with no path identifier must scope their list or validate
# body identifiers inside their endpoint. Unknown collection routes fail closed.
COLLECTIONS = {
    ("GET", "/api/projects"), ("GET", "/api/dashboard/summary"),
    ("POST", "/api/projects"), ("POST", "/api/projects/setup"),
    ("GET", "/api/tasks"), ("POST", "/api/tasks"),
    ("POST", "/api/task-dependencies"),
    ("GET", "/api/task-quantities"), ("POST", "/api/task-quantities"),
}

# Indirect IDs: protect the owning task, not just the URL requested by the UI.
INDIRECT = {
    "quantity_id": (TaskQuantity, TaskQuantity.task_id),
    "task_quantity_id": (TaskQuantity, TaskQuantity.task_id),
    "report_id": (TaskExecutionReport, TaskExecutionReport.task_id),
    "constraint_id": (TaskExecutionConstraint, TaskExecutionConstraint.task_id),
}


def authorize_domain(request: Request, db: Session = Depends(get_db),
                     user: Principal = Depends(require_user)):
    if user.administrator:
        return
    if user.role != "member":
        raise HTTPException(403, "Access denied.")
    # Reads get a coherent snapshot; all mutations hold the SQLite write lock
    # until commit/rollback. Forecast POST is read-only.
    path = request.scope["route"].path
    write = request.method not in {"GET", "HEAD", "OPTIONS"} and path != "/api/projects/{project_id}/schedule-forecast"
    begin_transaction(db, write)
    require_current_session(db, request, user)
    permission = "edit" if write else "read"
    if request.method == "POST" and path in APPROVAL_ROUTES:
        permission = "approve"
    if request.method == "DELETE" and path == "/api/projects/{project_id}":
        permission = "delete"
    params = request.path_params
    try:
        # Nested resource, budget and baseline routes also verify nested IDs
        # against this same project in their existing domain service.
        if "project_id" in params:
            require_project_permission(db, user, int(params["project_id"]), permission)
            return
        if "task_id" in params:
            require_task_access(db, user, int(params["task_id"]), permission)
            return
        for key, (model, task_column) in INDIRECT.items():
            if key in params:
                task_id = db.scalar(select(task_column).where(model.id == int(params[key])))
                if task_id is None:
                    not_found()
                require_task_access(db, user, task_id, permission)
                return
        if "dependency_id" in params:
            row = db.get(TaskDependency, int(params["dependency_id"]))
            if row is None:
                not_found()
            require_task_access(db, user, row.predecessor_task_id, permission)
            require_task_access(db, user, row.successor_task_id, permission)
            return
    except (ValueError, TypeError, OverflowError):
        not_found()
    if (request.method, path) not in COLLECTIONS:
        raise HTTPException(403, "Access scope not configured.")
