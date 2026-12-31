"""One editable disposable project per authenticated account.

Creation/removal is serialized with domain writes. Only a server-side
provenance row authorizes the exceptional removal of frozen demo history.
"""
import re
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from access_service import begin_transaction, grant_owner
from account_audit import record_event
from auth_routes import Principal, require_current_session, require_user
from database import get_db
from demo_template import (TABLES, configured_template, identities, key_of,
                           remap_tables, require)
from models import PersonalDemoProject, Project, ProjectMembership

router = APIRouter(prefix="/api/demo-project", tags=["personal demo"])
TEMPLATE_ERRORS = (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError)


def context(db, request, user, write=False):
    begin_transaction(db, write)
    require_current_session(db, request, user)


def public_demo(db, marker):
    if marker is None:
        return None
    project = db.get(Project, marker.project_id)
    if project is None:
        raise HTTPException(409, "Personal example provenance is inconsistent.")
    return {"id": project.id, "name": project.name, "code": project.code,
            "instance_id": marker.instance_id}


@router.get("")
def demo_status(request: Request, db: Session = Depends(get_db), user: Principal = Depends(require_user)):
    # Avoid holding the database read transaction while validating the file.
    # Never reveal paths, provider data or other accounts' provenance.
    try:
        configured_template()
        available = True
    except TEMPLATE_ERRORS:
        available = False
    context(db, request, user)
    marker = db.get(PersonalDemoProject, user.id)
    return {"available": available, "project": public_demo(db, marker)}


def allocate_maps(connection, data):
    maps = {}
    for table in TABLES:
        if table == "project_resource_settings":
            maps[table] = {r["project_id"]: maps["projects"][r["project_id"]] for r in data[table]}
            continue
        high = connection.exec_driver_sql(f'SELECT COALESCE(MAX(id), 0) FROM "{table}"').scalar_one()
        old = sorted(row["id"] for row in data[table])
        require(high + len(old) < 2**63, "Identity range exhausted.")
        maps[table] = {value: high + i for i, value in enumerate(old, start=1)}
    return maps


def insert_demo(db, data, new_code):
    connection = db.connection()
    maps = allocate_maps(connection, data)
    remapped = remap_tables(data, maps, new_code)
    # Parent IDs may be numerically later than their children in the source.
    # All constraints still apply at commit. Never disable foreign keys.
    connection.exec_driver_sql("PRAGMA defer_foreign_keys=ON")
    for table in TABLES:
        for row in remapped[table]:
            cols = ", ".join(f'"{name}"' for name in row)
            args = ", ".join("?" for _ in row)
            connection.exec_driver_sql(f'INSERT INTO "{table}" ({cols}) VALUES ({args})', tuple(row.values()))
    return db.get(Project, remapped["projects"][0]["id"])


@router.post("", status_code=201)
def create_demo(request: Request, db: Session = Depends(get_db), user: Principal = Depends(require_user)):
    # Parse and validate off the write lock; revalidate authenticated account
    # and existing marker after acquiring the write transaction.
    try:
        data, digest = configured_template()
    except TEMPLATE_ERRORS:
        raise HTTPException(503, "Personal example is not available.") from None
    try:
        context(db, request, user, True)
        existing = db.get(PersonalDemoProject, user.id)
        if existing is not None:
            raise HTTPException(409, "A personal example already exists.")
        instance = secrets.token_hex(16)
        code = "DEMO-RESERVOIR-" + instance[:24]
        project = insert_demo(db, data, code)
        marker = PersonalDemoProject(user_id=user.id, project_id=project.id,
                                     instance_id=instance, template_digest=digest, created_at=int(time.time()))
        db.add(marker)
        grant_owner(db, user, project)
        record_event(db, actor=user.username, action="demo_created", target=user.username, project=project)
        result = public_demo(db, marker)
        db.commit()
        return result
    except HTTPException:
        db.rollback()
        raise
    except TEMPLATE_ERRORS + (IntegrityError, OperationalError):
        db.rollback()
        raise HTTPException(409, "Personal example could not be created. No changes were saved.") from None


def select_project_rows(connection, pid):
    return {table: [dict(row._mapping) for row in connection.exec_driver_sql(
        f'SELECT * FROM "{table}" WHERE {where} ORDER BY "{key_of(table)}"', {"pid": pid})] for table, where in TABLES.items()}


@router.delete("/{instance_id}")
def delete_demo(instance_id: str, request: Request, db: Session = Depends(get_db),
                user: Principal = Depends(require_user)):
    try:
        context(db, request, user, True)
        marker = db.get(PersonalDemoProject, user.id)
        if marker is None or not re.fullmatch(r'[a-f0-9]{32}', instance_id) or not secrets.compare_digest(marker.instance_id, instance_id):
            raise HTTPException(404, "Record not found.")
        project = db.get(Project, marker.project_id)
        if project is None:
            raise HTTPException(409, "Personal example provenance is inconsistent.")
        memberships = db.scalars(select(ProjectMembership).where(ProjectMembership.project_id == project.id)).all()
        # Never remove a project that has acquired someone else's membership
        # through an unexpected out-of-band operation.
        if len(memberships) != 1 or memberships[0].user_id != user.id or memberships[0].access_level != "owner":
            raise HTTPException(409, "Personal example ownership needs review.")
        pid = project.id
        connection = db.connection()
        scoped = select_project_rows(connection, pid)
        # In particular, prevent OR selectors for links/allocations from
        # removing a cross-project row, even in an inconsistent imported DB.
        identities(scoped)
        record_event(db, actor=user.username, action="demo_deleted", target=user.username, project=project)
        db.delete(marker)
        db.flush()
        # Explicitly delete ONLY this example's scoped rows, including accepted
        # baselines. All generic project deletion protections stay in force.
        for table in reversed(TABLES):
            if table == "tasks":
                # One statement handles self-referential parent/child rows.
                connection.exec_driver_sql("DELETE FROM tasks WHERE project_id = :pid", {"pid": pid})
                continue
            key = key_of(table)
            ids = [(row[key],) for row in scoped[table]]
            if ids:
                connection.exec_driver_sql(f'DELETE FROM "{table}" WHERE "{key}" = ?', ids)
        db.commit()
        return {"status": "deleted", "id": pid}
    except HTTPException:
        db.rollback()
        raise
    except TEMPLATE_ERRORS + (IntegrityError, OperationalError):
        db.rollback()
        raise HTTPException(409, "Personal example could not be removed. No changes were saved.") from None
