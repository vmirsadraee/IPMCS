"""Administrator accounts and scoped project delegation.

Global account operations are administrator-only. Scoped project managers
can manage editors/viewers, never peers, approvers, owners or global roles.
No password/hash/session token is returned by this API.
"""
from typing import Literal
import time
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from access_service import begin_transaction, require_project_permission
from auth_routes import Principal, normalize_username, password_hash, require_user, require_current_session, ProfileInput
from database import get_db
from models import AccountAuditEvent, Project, ProjectMembership, PersonalDemoProject, UserAccount, UserSession
from account_audit import event_data, record_event
from subscription_service import assign_initial_subscription

router = APIRouter(prefix="/api/user-management", tags=["user management"])
GRANTABLE = {"manager", "member", "editor", "viewer"}
DELEGATED = {"editor", "viewer"}


class AccountInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=64)
    display_name: str = Field(max_length=120)
    password: SecretStr


class PasswordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr


class ActiveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool = Field(strict=True)


class GrantInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=64)
    access_level: Literal["manager","member","editor","viewer"]


def account_data(user):
    return {"id": user.id, "username": user.username, "display_name": user.display_name,
            "role": user.role, "is_active": user.is_active}


def require_admin(user=Depends(require_user)):
    if not user.administrator:
        raise HTTPException(403, "Administrator access required.")
    return user


def normalized(value):
    try:
        return normalize_username(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def hashed(value: SecretStr):
    try:
        return password_hash(value.get_secret_value())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def member_account(db, user_id):
    account = db.get(UserAccount, user_id)
    if account is None:
        raise HTTPException(404, "Account not found.")
    # Admin creation/reset remains a trusted local CLI operation. The web
    # panel cannot disable, delete or change any global administrator.
    if account.role != "member":
        raise HTTPException(403, "Administrator accounts are managed through the local CLI.")
    return account


def management_scope(db, request, user, project_id, *, write=False):
    begin_transaction(db, write)
    require_current_session(db, request, user)
    level = require_project_permission(db, user, project_id, "manage")
    if db.get(Project, project_id) is None:
        raise HTTPException(404, "Record not found.")
    if write and db.scalar(select(PersonalDemoProject.project_id).where(PersonalDemoProject.project_id == project_id)) is not None:
        raise HTTPException(403, "Personal example memberships cannot be changed.")
    return level


@router.get("/accounts")
def list_accounts(request: Request, db: Session = Depends(get_db), user: Principal = Depends(require_admin)):
    begin_transaction(db)
    require_current_session(db, request, user)
    return [account_data(row) for row in db.scalars(select(UserAccount).order_by(UserAccount.username))]


@router.get("/accounts/{user_id}")
def account_details(user_id: int, request: Request, db: Session = Depends(get_db),
                    user: Principal = Depends(require_admin)):
    begin_transaction(db)
    require_current_session(db, request, user)
    row = db.get(UserAccount, user_id)
    if row is None:
        raise HTTPException(404, "Account not found.")
    now = int(time.time())
    active_session = db.scalar(select(exists().where(
        UserSession.user_id == row.id, UserSession.expires_at > now)))
    projects = db.execute(select(Project, ProjectMembership)
                          .join(ProjectMembership, ProjectMembership.project_id == Project.id)
                          .where(ProjectMembership.user_id == row.id).order_by(Project.code))
    return {
        **account_data(row), "has_active_session": bool(active_session),
        "locked": row.locked_until > now, "all_projects": row.role == "administrator",
        "memberships": [{"project_id": project.id, "code": project.code, "name": project.name,
                         "access_level": membership.access_level}
                        for project, membership in projects],
    }


@router.put("/accounts/{user_id}/profile")
def edit_member_profile(user_id: int, payload: ProfileInput, request: Request,
                        db: Session = Depends(get_db), user: Principal = Depends(require_admin)):
    begin_transaction(db, True)
    require_current_session(db, request, user)
    row = member_account(db, user_id)
    if row.display_name != payload.display_name:
        row.display_name = payload.display_name
        record_event(db, actor=user.username, action="profile_changed", target=row.username)
    result = account_data(row)
    db.commit()
    return result


@router.post("/accounts/{user_id}/unlock")
def unlock_account(user_id: int, request: Request, db: Session = Depends(get_db),
                   user: Principal = Depends(require_admin)):
    begin_transaction(db, True)
    require_current_session(db, request, user)
    row = member_account(db, user_id)
    if row.failed_attempts or row.locked_until:
        row.failed_attempts = row.locked_until = 0
        record_event(db, actor=user.username, action="account_unlocked", target=row.username)
    db.commit()
    return {"status": "ok"}


@router.post("/accounts/{user_id}/revoke-session")
def revoke_session(user_id: int, request: Request, db: Session = Depends(get_db),
                   user: Principal = Depends(require_admin)):
    begin_transaction(db, True)
    require_current_session(db, request, user)
    row = member_account(db, user_id)
    removed = db.execute(delete(UserSession).where(UserSession.user_id == row.id)).rowcount
    if removed:
        record_event(db, actor=user.username, action="session_revoked", target=row.username)
    db.commit()
    return {"status": "ok"}


@router.get("/audit")
def audit_events(request: Request, before_id: int | None = Query(None, gt=0),
                 limit: int = Query(50, ge=1, le=100),
                 target: str | None = Query(None, max_length=64),
                 db: Session = Depends(get_db), user: Principal = Depends(require_admin)):
    begin_transaction(db)
    require_current_session(db, request, user)
    query = select(AccountAuditEvent)
    if before_id is not None:
        query = query.where(AccountAuditEvent.id < before_id)
    if target:
        query = query.where(AccountAuditEvent.target == normalized(target))
    rows = db.scalars(query.order_by(AccountAuditEvent.id.desc()).limit(limit + 1)).all()
    return {"events": [event_data(row) for row in rows[:limit]],
            "next_before_id": rows[limit - 1].id if len(rows) > limit else None}


@router.post("/accounts", status_code=201)
def create_member(payload: AccountInput, request: Request, db: Session = Depends(get_db), user: Principal = Depends(require_admin)):
    username = normalized(payload.username)
    display_name = payload.display_name.strip()
    if not display_name:
        raise HTTPException(422, "Display name is required.")
    digest = hashed(payload.password)
    begin_transaction(db, True)
    require_current_session(db, request, user)
    if db.scalar(select(UserAccount.id).where(UserAccount.username == username)) is not None:
        raise HTTPException(409, "Username already exists.")
    row = UserAccount(username=username, display_name=display_name, password_hash=digest, role="member", is_active=True)
    db.add(row)
    assign_initial_subscription(db, row)
    record_event(db, actor=user.username, action="account_created", target=row.username, current="member")
    result = account_data(row)
    db.commit()
    return result


@router.put("/accounts/{user_id}/password")
def reset_password(user_id: int, payload: PasswordInput, request: Request, db: Session = Depends(get_db), user: Principal = Depends(require_admin)):
    digest = hashed(payload.password)
    begin_transaction(db, True)
    require_current_session(db, request, user)
    row = member_account(db, user_id)
    row.password_hash = digest
    row.failed_attempts = row.locked_until = 0
    db.execute(delete(UserSession).where(UserSession.user_id == row.id))
    record_event(db, actor=user.username, action="password_reset", target=row.username)
    db.commit()
    return {"status": "ok"}


@router.put("/accounts/{user_id}/active")
def set_active(user_id: int, payload: ActiveInput, request: Request, db: Session = Depends(get_db), user: Principal = Depends(require_admin)):
    begin_transaction(db, True)
    require_current_session(db, request, user)
    row = member_account(db, user_id)
    if row.is_active != payload.is_active:
        record_event(db, actor=user.username, action="account_activated" if payload.is_active else "account_disabled",
                     target=row.username)
    else:
        return account_data(row)
    row.is_active = payload.is_active
    # Both transitions invalidate any old sessions; restoring never signs in.
    row.failed_attempts = row.locked_until = 0
    db.execute(delete(UserSession).where(UserSession.user_id == row.id))
    result = account_data(row)
    db.commit()
    return result


@router.get("/projects/{project_id}/members")
def list_members(project_id: int, request: Request, db: Session = Depends(get_db), user: Principal = Depends(require_user)):
    management_scope(db, request, user, project_id)
    rows = db.execute(select(ProjectMembership, UserAccount)
                      .join(UserAccount, UserAccount.id == ProjectMembership.user_id)
                      .where(ProjectMembership.project_id == project_id)
                      .order_by(UserAccount.username))
    personal = db.scalar(select(PersonalDemoProject.project_id).where(PersonalDemoProject.project_id == project_id)) is not None
    return {"grantable": [] if personal else sorted(GRANTABLE if user.administrator else DELEGATED),
            "members": [{**account_data(account), "access_level": row.access_level,
                         "can_change": not personal and account.role == "member" and row.access_level != "owner"
                         and (user.administrator or row.access_level in DELEGATED)}
                        for row, account in rows]}


@router.put("/projects/{project_id}/members")
def grant(project_id: int, payload: GrantInput, request: Request, db: Session = Depends(get_db), user: Principal = Depends(require_user)):
    management_scope(db, request, user, project_id, write=True)
    if payload.access_level not in (GRANTABLE if user.administrator else DELEGATED):
        raise HTTPException(403, "Cannot delegate this permission.")
    target = db.scalar(select(UserAccount).where(UserAccount.username == normalized(payload.username)))
    if target is None or target.role != "member" or not target.is_active:
        raise HTTPException(404, "Active member account not found.")
    row = db.get(ProjectMembership, (project_id, target.id))
    previous = row.access_level if row else None
    if row is not None:
        if row.access_level == "owner" or (not user.administrator and row.access_level not in DELEGATED):
            raise HTTPException(403, "Cannot change this membership.")
        row.access_level = payload.access_level
    else:
        db.add(ProjectMembership(project_id=project_id, user_id=target.id, access_level=payload.access_level))
    if previous != payload.access_level:
        record_event(db, actor=user.username, action="membership_granted" if previous is None else "membership_changed",
                     target=target.username, project=db.get(Project, project_id), previous=previous, current=payload.access_level)
    db.commit()
    return {"status": "ok"}


@router.delete("/projects/{project_id}/members/{user_id}")
def revoke(project_id: int, user_id: int, request: Request, db: Session = Depends(get_db), user: Principal = Depends(require_user)):
    management_scope(db, request, user, project_id, write=True)
    row = db.get(ProjectMembership, (project_id, user_id))
    if row is None:
        raise HTTPException(404, "Record not found.")
    target = db.get(UserAccount, user_id)
    if target is None or target.role != "member" or row.access_level == "owner" or (not user.administrator and row.access_level not in DELEGATED):
        raise HTTPException(403, "Cannot change this membership.")
    record_event(db, actor=user.username, action="membership_revoked", target=target.username,
                 project=db.get(Project, project_id), previous=row.access_level)
    db.delete(row)
    db.commit()
    return {"status": "ok"}
