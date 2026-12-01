"""Deadlines and escalation.

A complaint is OVERDUE when its status has not moved for too long:
  in_review / assigned / reopened : ACT_DAYS (ACT_DAYS_HIGH when it is urgent or high priority)
  in_progress                     : WORK_DAYS
"Moved" means a real status change (an officer's note or a corrected pin does not stop the clock).
Every overdue complaint is reported to all admins and the assigned officer gets a reminder. The same complaint is
reported again only after another full deadline has passed, so nobody is spammed every hour.
"""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..models import Complaint, now
from .common import audit
from .notify import notify_admins, notify_user

WATCHED = ("in_review", "assigned", "in_progress", "reopened")


def last_move(c: Complaint):
    moved = [h.created_at for h in c.history if h.old_status != h.new_status]
    return max(moved) if moved else c.created_at


def deadline(c: Complaint) -> timedelta:
    if c.status == "in_progress":
        return timedelta(days=config.WORK_DAYS)
    high = c.urgent or c.priority_level in ("high", "critical")
    return timedelta(days=config.ACT_DAYS_HIGH if high else config.ACT_DAYS)


def overdue_list(db: Session, at=None) -> list[dict]:
    at = at or now()
    out = []
    for c in db.scalars(select(Complaint).where(Complaint.status.in_(WATCHED))):
        since, limit = last_move(c), deadline(c)
        if at - since >= limit:
            out.append({"complaint": c, "since": since, "limit": limit,
                        "days_waiting": round((at - since).total_seconds() / 86400, 1)})
    out.sort(key=lambda o: o["since"])
    return out


def run_escalation(db: Session, at=None) -> int:
    """Alert the admins about every overdue complaint that has not been reported for this stall yet. Returns how many."""
    at = at or now()
    count = 0
    for o in overdue_list(db, at):
        c = o["complaint"]
        if c.escalated_at is not None and c.escalated_at > o["since"] and at - c.escalated_at < o["limit"]:
            continue                                             # already reported, not yet time to repeat
        c.escalated_at, c.escalation_count = at, (c.escalation_count or 0) + 1
        days = o["days_waiting"]
        who = c.officer.name if c.officer else "no officer yet"
        notify_admins(db, f"Overdue: complaint #{c.id}",
                      f"Complaint #{c.id} ({c.category_final}, {c.status.replace('_', ' ')}) has had no action for {days} days "
                      f"(limit {o['limit'].days or round(o['limit'].total_seconds() / 86400, 1)} days). Assigned to: {who}.", c.id)
        if c.officer:
            notify_user(db, c.officer, f"Reminder: complaint #{c.id}",
                        f"Complaint #{c.id} has been waiting {days} days. Please act on it.", c.id)
        audit(db, None, "escalate", "complaint", c.id, days=days, times=c.escalation_count)
        count += 1
    db.commit()
    return count
