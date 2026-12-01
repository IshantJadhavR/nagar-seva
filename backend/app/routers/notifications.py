from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import Notification, User, now

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _row(n: Notification) -> dict:
    return {"id": n.id, "complaint_id": n.complaint_id, "subject": n.subject, "body": n.body,
            "read": n.read_at is not None, "created_at": n.created_at.isoformat()}


@router.get("")
def my_notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The in-app inbox (the 'app' channel). Email/SMS copies are not listed here."""
    base = (Notification.user_id == user.id) & (Notification.channel == "app")
    rows = db.scalars(select(Notification).where(base).order_by(Notification.id.desc()).limit(50)).all()
    unread = db.scalar(select(func.count()).select_from(Notification).where(base, Notification.read_at.is_(None)))
    return {"unread": unread or 0, "items": [_row(n) for n in rows]}


@router.post("/read-all")
def read_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.channel == "app",
                                          Notification.read_at.is_(None)).values(read_at=now()))
    db.commit()
    return {"ok": True}


@router.post("/{nid}/read")
def read_one(nid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, nid)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    n.read_at = n.read_at or now()
    db.commit()
    return {"ok": True}
