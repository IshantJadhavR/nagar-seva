"""Fake-complaint control: strike -> warning -> verification -> block.

  strike 1                      warning message only
  strike FAKE_STRIKES_VERIFY    account goes under VERIFICATION: every new complaint waits in the admin review queue
  strike FAKE_STRIKES_BLOCK     account is BLOCKED: cannot log in or file

A strike is given only by an admin: when rejecting a complaint with "this was fake" ticked. An officer can only
raise a suspicion ("nothing at this place"); the admin decides. A complaint can give one strike at most.
Admin actions: verify (back to normal, strikes are kept so the next fake complaint blocks), block, unblock
(re-opened but still under verification, one strike below the block limit).
"""
from sqlalchemy.orm import Session

from .. import config
from ..models import Complaint, User, now
from .common import audit
from .notify import notify_strike

ACTIVE, VERIFICATION, BLOCKED = "active", "verification", "blocked"


def state(user: User) -> str:
    return user.account_status or ACTIVE


def add_strike(db: Session, user: User, complaint: Complaint, admin: User) -> str:
    """Give one strike for a complaint the admin rejected as fake. Returns the account's new state."""
    user.fake_strikes = n = (user.fake_strikes or 0) + 1
    if n >= config.FAKE_STRIKES_BLOCK:
        user.account_status, kind = BLOCKED, "block"
        user.status_reason = f"Blocked after {n} false complaints"
    elif n >= config.FAKE_STRIKES_VERIFY:
        user.account_status, kind = VERIFICATION, "verify"
        user.status_reason = f"Under verification after {n} false complaints"
    else:
        kind = "warn"
    audit(db, admin.id, "fake_strike", "user", user.id, complaint=complaint.id, strikes=n, state=state(user))
    notify_strike(db, user, kind, complaint.id, n)
    return state(user)


def verify(db: Session, user: User, admin: User, note: str = "") -> None:
    user.account_status, user.verified_at, user.status_reason = ACTIVE, now(), note[:290] or "Verified by the admin"
    audit(db, admin.id, "verify_user", "user", user.id, note=note)
    notify_strike(db, user, "verified", None, user.fake_strikes or 0)


def block(db: Session, user: User, admin: User, note: str = "") -> None:
    user.account_status, user.status_reason = BLOCKED, note[:290] or "Blocked by the admin"
    audit(db, admin.id, "block_user", "user", user.id, note=note)
    notify_strike(db, user, "block", None, user.fake_strikes or 0)


def unblock(db: Session, user: User, admin: User, note: str = "") -> None:
    user.account_status, user.status_reason = VERIFICATION, note[:290] or "Re-opened by the admin, under verification"
    user.fake_strikes = min(user.fake_strikes or 0, max(config.FAKE_STRIKES_BLOCK - 1, 0))
    audit(db, admin.id, "unblock_user", "user", user.id, note=note)
    notify_strike(db, user, "unblocked", None, user.fake_strikes or 0)


def user_row(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "phone": u.phone, "strikes": u.fake_strikes or 0,
            "status": state(u), "reason": u.status_reason,
            "verified_at": u.verified_at.isoformat() if u.verified_at else None,
            "joined": u.created_at.isoformat()}
