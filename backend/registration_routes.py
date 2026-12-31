"""Email ownership proof and verified trial enrollment; disabled by default."""
import os
import re
import secrets
import time

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from account_audit import record_event
from auth_routes import ALLOWED_ORIGINS, SECURE_COOKIE, password_hash, protect_origin, token_hash
from database import SessionLocal
from models import PendingRegistration, RegistrationMailAttempt, UserAccount
from registration_email import load_mail_configuration, normalize_email, send_registration_email
from subscription_service import assign_initial_subscription

router = APIRouter(prefix="/api/auth/registration", tags=["registration"])
TOKEN_SECONDS = 30 * 60
RESEND_SECONDS = 120
MAIL_WINDOW_SECONDS = 60 * 60
MAIL_LIMIT_PER_WINDOW = 100
START_RESULT = {"status": "email_requested"}
INVALID_PROOF = "Registration link is invalid or expired."


def require_registration():
    # Keep both routes closed until mail delivery, UI and perimeter limits
    # are configured and explicitly enabled by an operator.
    if os.getenv("IPMCS_EMAIL_REGISTRATION_ENABLED") != "1":
        raise HTTPException(404, "Registration is not enabled.")
    try:
        config = load_mail_configuration()
        if not SECURE_COOKIE or config.public_origin not in ALLOWED_ORIGINS:
            raise ValueError("Secure cookies and an explicitly approved origin are required.")
        return config
    except (ValueError, TypeError):
        raise HTTPException(503, "Registration is temporarily unavailable.") from None


class RegistrationStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)


class RegistrationComplete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: SecretStr = Field(min_length=43, max_length=43)
    display_name: str = Field(min_length=1, max_length=120)
    password: SecretStr = Field(min_length=12, max_length=256)


@router.post("/start", status_code=202)
def start_registration(payload: RegistrationStart, request: Request,
                       background_tasks: BackgroundTasks):
    protect_origin(request)
    config = require_registration()
    try:
        email = normalize_email(payload.email)
    except ValueError:
        raise HTTPException(422, "Invalid email address.") from None

    with SessionLocal() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        now = int(time.time())
        db.execute(delete(PendingRegistration).where(PendingRegistration.expires_at <= now))
        db.execute(delete(RegistrationMailAttempt).where(
            RegistrationMailAttempt.requested_at <= now - MAIL_WINDOW_SECONDS))
        # Never use an independent email proof to overwrite existing credentials.
        existing = db.scalar(select(UserAccount.id).where(UserAccount.email == email))
        pending = db.get(PendingRegistration, email)
        attempts = db.scalar(select(func.count()).select_from(RegistrationMailAttempt))
        if (existing is not None or attempts >= MAIL_LIMIT_PER_WINDOW
                or (pending is not None and pending.requested_at + RESEND_SECONDS > now)):
            db.commit()
            return START_RESULT
        token = secrets.token_urlsafe(32)
        if pending is None:
            pending = PendingRegistration(email=email, token_hash=token_hash(token),
                                          requested_at=now, expires_at=now + TOKEN_SECONDS)
            db.add(pending)
        else:
            pending.email = email
            pending.token_hash = token_hash(token)
            pending.requested_at = now
            pending.expires_at = now + TOKEN_SECONDS
        db.add(RegistrationMailAttempt(requested_at=now))
        db.commit()

    # Do not keep the database write lock while delivering mail.
    background_tasks.add_task(send_registration_email, config, email, token)
    return START_RESULT


def find_proof(db, digest, now):
    return db.scalar(select(PendingRegistration).where(
        PendingRegistration.token_hash == digest, PendingRegistration.expires_at > now))


@router.post("/complete", status_code=201)
def complete_registration(payload: RegistrationComplete, request: Request):
    protect_origin(request)
    require_registration()
    token = payload.token.get_secret_value()
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise HTTPException(400, INVALID_PROOF)
    digest = token_hash(token)
    # Reject invalid tokens before performing expensive password hashing.
    with SessionLocal() as db:
        if find_proof(db, digest, int(time.time())) is None:
            raise HTTPException(400, INVALID_PROOF)
    display_name = payload.display_name.strip()
    if not display_name:
        raise HTTPException(422, "Display name is required.")
    hashed = password_hash(payload.password.get_secret_value())
    with SessionLocal() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        now = int(time.time())
        pending = find_proof(db, digest, now)
        if pending is None:
            raise HTTPException(400, INVALID_PROOF)
        if db.scalar(select(UserAccount.id).where(UserAccount.email == pending.email)) is not None:
            # Another trusted enrollment may have claimed this mailbox in the meantime.
            db.delete(pending)
            db.commit()
            raise HTTPException(400, INVALID_PROOF)
        # Keep project membership references based on the immutable internal username.
        username = "member-" + secrets.token_hex(16)
        account = UserAccount(username=username, display_name=display_name,
                              email=pending.email, email_verified_at=now, created_at=now,
                              password_hash=hashed, role="member", is_active=True)
        db.add(account)
        db.delete(pending)
        try:
            assign_initial_subscription(db, account, trial=True, now=now)
            record_event(db, actor="self-registration", action="account_created",
                         target=username, current="member")
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Registration could not be completed. Request a new link.") from None
    # Do not automatically create a session or change the browser's current account.
    return {"status": "registered"}
