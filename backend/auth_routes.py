"""Local account authentication; opaque, revocable server-side sessions."""
import hashlib
import hmac
import os
import re
import secrets
import time
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import UserAccount, UserSession, UserSubscription
from account_audit import record_event
from registration_email import normalize_email
from subscription_service import assign_initial_subscription, subscription_access_condition, subscription_allows_access

router = APIRouter(prefix="/api/auth", tags=["authentication"])
COOKIE = "ipmcs_session"
SESSION_SECONDS = 12 * 60 * 60
LOCK_SECONDS = 60
MAX_FAILURES = 5
ROUNDS = 600_000
EXTERNAL_ONLY_PASSWORD = 'external-only'
ALLOWED_ORIGINS = [
    "http://localhost:5173", "http://127.0.0.1:5173",
    "http://localhost:4173", "http://127.0.0.1:4173",
] + [item.strip() for item in os.getenv("IPMCS_ALLOWED_ORIGINS", "").split(",") if item.strip()]
SECURE_COOKIE = os.getenv("IPMCS_SECURE_COOKIE") == "1"


def normalize_username(value: str) -> str:
    name = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,63}", name):
        raise ValueError("Username must contain 3–64 ASCII letters, numbers, dots, underscores or hyphens.")
    return name


def password_hash(password: str) -> str:
    if not 12 <= len(password) <= 256:
        raise ValueError("Password must contain 12–256 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ROUNDS)
    return f"pbkdf2_sha256${ROUNDS}${salt.hex()}${digest.hex()}"


def password_matches(password: str, stored: str | None) -> bool:
    # Unknown accounts and external-only accounts cannot authenticate by
    # password; perform comparable hashing without accepting the dummy digest.
    unavailable = stored is None or stored == EXTERNAL_ONLY_PASSWORD
    if unavailable:
        stored = f"pbkdf2_sha256${ROUNDS}${'00' * 16}${'00' * 32}"
    try:
        algorithm, rounds, salt, digest = stored.split("$")
        if algorithm != "pbkdf2_sha256" or int(rounds) != ROUNDS:
            return False
        computed = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        matched = hmac.compare_digest(computed, bytes.fromhex(digest))
        return matched and not unavailable
    except (ValueError, TypeError):
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_account(username: str, display_name: str, password: str, *, reset: bool = False, role: str = "member"):
    """Trusted CLI helper. Web administration has its own restricted API."""
    if role not in {"administrator", "member"}:
        raise ValueError("Invalid account role.")
    username = normalize_username(username)
    display_name = display_name.strip()
    if not 1 <= len(display_name) <= 120:
        raise ValueError("Display name must contain 1–120 characters.")
    hashed = password_hash(password)
    with SessionLocal() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        user = db.scalar(select(UserAccount).where(UserAccount.username == username))
        if reset:
            if user is None:
                raise ValueError("User does not exist.")
            user.password_hash = hashed
            user.failed_attempts = 0
            user.locked_until = 0
            db.execute(delete(UserSession).where(UserSession.user_id == user.id))
            record_event(db, actor="local CLI", action="password_reset", target=user.username)
        else:
            if user is not None:
                raise ValueError("User already exists; use reset-password if needed.")
            user = UserAccount(username=username, display_name=display_name, password_hash=hashed, role=role)
            db.add(user)
            record_event(db, actor="local CLI", action="account_created", target=username, current=role)
        try:
            if not reset:
                assign_initial_subscription(db, user)
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError("Account could not be created; username may already exist.") from exc


def protect_origin(request: Request):
    # Cookie-authenticated mutations reject unexpected browser origins.
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        if (origin is not None and origin not in ALLOWED_ORIGINS) or request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "Untrusted request origin.")


def identity(user: UserAccount):
    return {"username": user.username, "display_name": user.display_name, "role": user.role}


@dataclass(frozen=True)
class Principal:
    id: int
    username: str
    display_name: str
    role: str

    @property
    def administrator(self):
        return self.role == "administrator"

    def public(self):
        return {"username": self.username, "display_name": self.display_name, "role": self.role}


def require_user(request: Request) -> Principal:
    protect_origin(request)
    token = request.cookies.get(COOKIE, "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise HTTPException(401, "Authentication required.")
    # Keep session lookup in its own short read transaction, independent of domain writes.
    now = int(time.time())
    with SessionLocal() as db:
        user = db.scalar(
            select(UserAccount).join(UserSession, UserSession.user_id == UserAccount.id)
            .join(UserSubscription, UserSubscription.user_id == UserAccount.id)
            .where(UserSession.token_hash == token_hash(token), UserSession.expires_at > now,
                   UserAccount.is_active.is_(True), subscription_access_condition(now))
        )
        if user is None:
            raise HTTPException(401, "Authentication required.")
        expected = request.headers.get("X-IPMCS-Account")
        if expected is not None and expected != user.username:
            raise HTTPException(401, "Account changed. Sign in again.")
        if user.role not in {"administrator", "member"}:
            raise HTTPException(403, "Invalid account role.")
        return Principal(user.id, user.username, user.display_name, user.role)


def require_current_session(db, request: Request, user: Principal):
    """Revalidate inside a protected transaction after waiting for its lock."""
    now = int(time.time())
    account_id = db.scalar(
        select(UserSession.user_id).join(UserAccount, UserAccount.id == UserSession.user_id)
        .join(UserSubscription, UserSubscription.user_id == UserAccount.id)
        .where(UserSession.token_hash == token_hash(request.cookies.get(COOKIE, "")),
               UserSession.user_id == user.id, UserSession.expires_at > now,
               UserAccount.is_active.is_(True), UserAccount.role == user.role,
               subscription_access_condition(now))
    )
    if account_id is None:
        raise HTTPException(401, "Authentication required.")


def rotate_session(db, user, now, previous_session_hash=None):
    """Issue the same opaque session for either supported sign-in method."""
    db.execute(delete(UserSession).where(
        (UserSession.expires_at <= now) | (UserSession.user_id == user.id)))
    if previous_session_hash:
        db.execute(delete(UserSession).where(UserSession.token_hash == previous_session_hash))
    token = secrets.token_urlsafe(32)
    db.add(UserSession(token_hash=token_hash(token), user_id=user.id, expires_at=now + SESSION_SECONDS))
    return token


def set_session_cookie(response, token):
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=SECURE_COOKIE, samesite="strict", path="/api")


class Credentials(BaseModel):
    # Retain the username JSON field for existing clients; it also accepts a verified email.
    username: str = Field(max_length=254)
    password: str = Field(max_length=256)


@router.post("/login")
def login(credentials: Credentials, request: Request, response: Response):
    protect_origin(request)
    try:
        if "@" in credentials.username:
            email = normalize_email(credentials.username)
            match = (UserAccount.email == email) & UserAccount.email_verified_at.is_not(None)
        else:
            match = UserAccount.username == normalize_username(credentials.username)
    except ValueError:
        match = UserAccount.username == ""
    now = int(time.time())
    with SessionLocal() as db:
        # Serialize failure counters and session creation against other logins/resets.
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        user = db.scalar(select(UserAccount).where(match))
        password_enabled = user is not None and user.password_hash != EXTERNAL_ONLY_PASSWORD
        if password_enabled and user.is_active and user.locked_until > now:
            raise HTTPException(429, "Too many failed attempts. Try again shortly.")
        verified = password_matches(credentials.password, user.password_hash if user else None)
        if not verified or user is None or not user.is_active:
            if password_enabled and user.is_active:
                user.failed_attempts += 1
                if user.failed_attempts >= MAX_FAILURES:
                    user.failed_attempts = 0
                    user.locked_until = now + LOCK_SECONDS
                db.commit()
            raise HTTPException(401, "Invalid username or password.")
        if not subscription_allows_access(db, user.id, now=now):
            raise HTTPException(403, "Account access has expired or is not enabled.")
        user.failed_attempts = 0
        user.locked_until = 0
        old = request.cookies.get(COOKIE)
        token = rotate_session(db, user, now, token_hash(old) if old else None)
        data = identity(user)
        db.commit()
    set_session_cookie(response, token)
    return data


@router.get("/me")
def me(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return require_user(request).public()


@router.post("/logout")
def logout(request: Request, response: Response):
    protect_origin(request)
    token = request.cookies.get(COOKIE)
    if request.headers.get("X-IPMCS-Account") is not None:
        require_user(request)
    if token:
        with SessionLocal() as db:
            db.execute(delete(UserSession).where(UserSession.token_hash == token_hash(token)))
            db.commit()
    response.delete_cookie(COOKIE, path="/api", httponly=True, secure=SECURE_COOKIE, samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"status": "logged_out"}


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    display_name: str = Field(min_length=1, max_length=120)


class OwnPasswordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: SecretStr = Field(max_length=256)
    new_password: SecretStr = Field(min_length=12, max_length=256)


@router.put("/profile")
def update_profile(payload: ProfileInput, request: Request,
                   user: Principal = Depends(require_user)):
    with SessionLocal() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        require_current_session(db, request, user)
        row = db.get(UserAccount, user.id)
        if row.display_name != payload.display_name:
            row.display_name = payload.display_name
            record_event(db, actor=user.username, action="profile_changed", target=user.username)
        result = identity(row)
        db.commit()
        return result


@router.put("/password")
def change_own_password(payload: OwnPasswordInput, request: Request, response: Response,
                        user: Principal = Depends(require_user)):
    current = payload.current_password.get_secret_value()
    new = payload.new_password.get_secret_value()
    with SessionLocal() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        require_current_session(db, request, user)
        row = db.get(UserAccount, user.id)
        now = int(time.time())
        if row.password_hash == EXTERNAL_ONLY_PASSWORD:
            raise HTTPException(403, "This account has no local password.")
        if row.locked_until > now:
            raise HTTPException(429, "Too many failed attempts. Try again shortly.")
        if not password_matches(current, row.password_hash):
            row.failed_attempts += 1
            if row.failed_attempts >= MAX_FAILURES:
                row.failed_attempts = 0
                row.locked_until = now + LOCK_SECONDS
            db.commit()
            # A wrong current password is not an expired session.
            raise HTTPException(403, "Current password is incorrect.")
        if current == new:
            raise HTTPException(422, "Choose a different new password.")
        row.password_hash = password_hash(new)
        row.failed_attempts = row.locked_until = 0
        db.execute(delete(UserSession).where(UserSession.user_id == row.id))
        record_event(db, actor=user.username, action="password_changed", target=user.username)
        db.commit()
    response.delete_cookie(COOKIE, path="/api", httponly=True, secure=SECURE_COOKIE, samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"status": "password_changed"}
