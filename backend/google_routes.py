"""Optional Google sign-in; browser-bound state, PKCE and one-use DB records."""
import os
import re
import secrets
import time

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from account_audit import record_event
from auth_routes import (ALLOWED_ORIGINS, COOKIE, SECURE_COOKIE, EXTERNAL_ONLY_PASSWORD,
                         protect_origin, rotate_session, set_session_cookie, token_hash)
from database import SessionLocal
from google_identity import (ISSUER, GoogleSignInError, authenticate_google_code, authorization_url,
                             load_google_configuration)
from models import GoogleOAuthFlow, PendingRegistration, UserAccount, UserIdentity
from subscription_service import assign_initial_subscription, subscription_allows_access

router = APIRouter(prefix="/api/auth/google", tags=["google sign-in"])
FLOW_COOKIE = "ipmcs_google_flow"
FLOW_COOKIE_PATH = "/api/auth/google"
FLOW_SECONDS = 10 * 60
MAX_PENDING_FLOWS = 500


def require_google():
    if os.getenv("IPMCS_GOOGLE_LOGIN_ENABLED") != "1":
        raise HTTPException(404, "Google sign-in is not enabled.")
    try:
        config = load_google_configuration()
        if not SECURE_COOKIE or config.public_origin not in ALLOWED_ORIGINS:
            raise ValueError("Secure cookies and an approved HTTPS origin are required.")
        return config
    except (ValueError, TypeError):
        raise HTTPException(503, "Google sign-in is temporarily unavailable.") from None


def valid_token(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", value) is not None


@router.post("/start")
def start_google(request: Request, response: Response):
    protect_origin(request)
    config = require_google()
    state = secrets.token_urlsafe(32)
    browser = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    old_browser = request.cookies.get(FLOW_COOKIE)
    old_session = request.cookies.get(COOKIE)
    with SessionLocal() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        now = int(time.time())
        db.execute(delete(GoogleOAuthFlow).where(GoogleOAuthFlow.expires_at <= now))
        if valid_token(old_browser):
            db.execute(delete(GoogleOAuthFlow).where(GoogleOAuthFlow.browser_hash == token_hash(old_browser)))
        if db.scalar(select(func.count()).select_from(GoogleOAuthFlow)) >= MAX_PENDING_FLOWS:
            db.commit()
            raise HTTPException(429, "Google sign-in is temporarily busy.")
        db.add(GoogleOAuthFlow(state_hash=token_hash(state), browser_hash=token_hash(browser),
                               nonce_hash=token_hash(nonce), code_verifier=verifier,
                               previous_session_hash=token_hash(old_session) if valid_token(old_session) else None,
                               requested_at=now, expires_at=now + FLOW_SECONDS))
        db.commit()
    # A Lax, narrowly scoped transaction cookie survives the provider's
    # top-level GET redirect. The actual IPMCS session remains Strict.
    response.set_cookie(FLOW_COOKIE, browser, max_age=FLOW_SECONDS, httponly=True,
                        secure=True, samesite="lax", path=FLOW_COOKIE_PATH)
    response.headers["Cache-Control"] = "no-store"
    return {"authorization_url": authorization_url(config, state, nonce, verifier)}


def outcome(config, status, session_token=None):
    response = RedirectResponse(config.public_origin + "/#google=" + status, status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.delete_cookie(FLOW_COOKIE, path=FLOW_COOKIE_PATH, secure=True,
                           httponly=True, samesite="lax")
    if session_token:
        set_session_cookie(response, session_token)
    return response


def consume_flow(state, browser):
    if not valid_token(state) or not valid_token(browser):
        return None
    with SessionLocal() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        now = int(time.time())
        row = db.scalar(select(GoogleOAuthFlow).where(
            GoogleOAuthFlow.state_hash == token_hash(state),
            GoogleOAuthFlow.browser_hash == token_hash(browser),
            GoogleOAuthFlow.expires_at > now))
        if row is None:
            return None
        flow = (row.code_verifier, row.nonce_hash, row.previous_session_hash)
        db.delete(row)
        db.commit()
        return flow


@router.get("/callback")
def google_callback(request: Request):
    config = require_google()
    query = request.query_params
    if len(query.getlist("state")) != 1:
        return outcome(config, "failed")
    flow = consume_flow(query["state"], request.cookies.get(FLOW_COOKIE))
    if flow is None:
        return outcome(config, "failed")
    if "error" in query:
        return outcome(config, "canceled")
    if len(query.getlist("code")) != 1:
        return outcome(config, "failed")
    code = query["code"]
    if not 1 <= len(code) <= 2048 or not code.isascii() or not code.isprintable():
        return outcome(config, "failed")
    verifier, nonce_hash, previous_session_hash = flow
    try:
        verified = authenticate_google_code(config, code, verifier, nonce_hash)
    except GoogleSignInError:
        return outcome(config, "failed")

    # Token exchange occurs outside the database write lock. Only the final
    # verified identity is allowed to reach the account/session transaction.
    with SessionLocal() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        now = int(time.time())
        link = db.scalar(select(UserIdentity).where(
            UserIdentity.issuer == ISSUER, UserIdentity.subject == verified.subject))
        if link is not None:
            user = db.get(UserAccount, link.user_id)
            if link.provider != "google" or user is None or user.role != "member" or not user.is_active:
                return outcome(config, "unavailable")
            if not subscription_allows_access(db, user.id, now=now):
                return outcome(config, "expired")
            # Do not replace an existing account's email or password based on
            # subsequent provider claims; explicit re-verification is future work.
        else:
            if db.scalar(select(UserAccount.id).where(UserAccount.email == verified.email)) is not None:
                # Never auto-link by email, even when Google verifies ownership.
                return outcome(config, "existing-account")
            username = "member-" + secrets.token_hex(16)
            user = UserAccount(username=username, display_name=verified.display_name,
                               email=verified.email, email_verified_at=now, created_at=now,
                               password_hash=EXTERNAL_ONLY_PASSWORD, role="member", is_active=True)
            db.add(user)
            try:
                assign_initial_subscription(db, user, trial=True, now=now)
                db.add(UserIdentity(user_id=user.id, provider="google", issuer=ISSUER,
                                    subject=verified.subject, created_at=now))
                db.execute(delete(PendingRegistration).where(PendingRegistration.email == verified.email))
                record_event(db, actor="google-registration", action="account_created",
                             target=username, current="member")
            except IntegrityError:
                db.rollback()
                return outcome(config, "failed")
        try:
            token = rotate_session(db, user, now, previous_session_hash)
            db.commit()
        except IntegrityError:
            db.rollback()
            return outcome(config, "failed")
    return outcome(config, "success", token)
