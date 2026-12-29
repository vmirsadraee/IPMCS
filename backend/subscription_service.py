"""Initial entitlement policy. All timestamps are UTC Unix seconds.

Only trusted account creation paths may call this service. Public enrollment
and provider verification are implemented separately.
"""
import time
from sqlalchemy import and_, or_, select
from models import UserSubscription

TRIAL_SECONDS = 7 * 24 * 60 * 60


def assign_initial_subscription(db, account, *, trial=False, now=None):
    """Grant once in the same transaction as account creation."""
    if trial and account.role != "member":
        raise ValueError("Trial accounts must be members.")
    now = int(time.time()) if now is None else now
    db.flush()
    if db.get(UserSubscription, account.id) is not None:
        raise ValueError("Account already has an entitlement.")
    row = UserSubscription(user_id=account.id, plan="trial" if trial else "permanent",
                           starts_at=now, expires_at=now + TRIAL_SECONDS if trial else None)
    db.add(row)
    return row


def subscription_access_condition(now=None):
    """SQL predicate for a valid current entitlement; use in session lookup."""
    now = int(time.time()) if now is None else now
    return and_(
        UserSubscription.starts_at <= now,
        or_(
            and_(UserSubscription.plan == "permanent", UserSubscription.expires_at.is_(None)),
            and_(UserSubscription.plan == "trial", UserSubscription.expires_at > now),
        ),
    )


def subscription_allows_access(db, user_id, *, now=None):
    return db.scalar(select(UserSubscription.user_id).where(
        UserSubscription.user_id == user_id, subscription_access_condition(now)
    )) is not None
