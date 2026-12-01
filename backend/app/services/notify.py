"""Notifications: in-app inbox + email + SMS, written as rows first (an "outbox") and delivered by a background sender.

Why an outbox: a slow or broken mail server must never slow down or break the request that changed a status.
Delivery rules:
  * app   - always stored, shown in the bell/list inside the website (works with no setup)
  * email - sent through any SMTP server (SMTP_HOST ...). Without SMTP settings the row is marked "logged".
  * sms   - Twilio or a generic webhook (SMS_PROVIDER ...). Without settings the row is marked "logged".
Each citizen can switch email / SMS off in the profile page.
"""
import base64
import json
import logging
import re
import smtplib
import urllib.parse
import urllib.request
from email.message import EmailMessage
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..models import Complaint, Notification, User, now

log = logging.getLogger("nagarseva.notify")
RESERVED_DOMAINS = ("example.com", "example.org", "example.net", "localhost", "invalid", "test")

# --- wording (English / Hindi / Marathi). Citizens get the language they wrote the complaint in.
LANG = {"Hindi": "hi", "Marathi": "mr"}
STATUS_WORD = {
    "en": {"in_review": "under review", "assigned": "assigned to an officer", "in_progress": "being worked on",
           "resolved": "resolved", "reopened": "reopened", "closed": "closed", "rejected": "rejected"},
    "hi": {"in_review": "समीक्षा में", "assigned": "अधिकारी को सौंपी गई", "in_progress": "पर काम चल रहा है",
           "resolved": "हल हो गई", "reopened": "फिर से खोली गई", "closed": "बंद", "rejected": "अस्वीकृत"},
    "mr": {"in_review": "तपासणीत", "assigned": "अधिकाऱ्याकडे सोपवली", "in_progress": "काम सुरू आहे",
           "resolved": "सोडवली", "reopened": "पुन्हा उघडली", "closed": "बंद", "rejected": "नाकारली"},
}
T = {
    "en": {"received": "Complaint #{id} received", "received_b": "We received your complaint #{id}. Status: {st}.",
           "changed": "Complaint #{id}: {st}", "changed_b": "Your complaint #{id} is now {st}.",
           "note": "Note: {note}", "title_prefix": "Nagar Seva"},
    "hi": {"received": "शिकायत #{id} मिली", "received_b": "आपकी शिकायत #{id} मिल गई है। स्थिति: {st}।",
           "changed": "शिकायत #{id}: {st}", "changed_b": "आपकी शिकायत #{id} अब {st}।",
           "note": "टिप्पणी: {note}", "title_prefix": "नगर सेवा"},
    "mr": {"received": "तक्रार #{id} मिळाली", "received_b": "तुमची तक्रार #{id} मिळाली आहे. स्थिती: {st}.",
           "changed": "तक्रार #{id}: {st}", "changed_b": "तुमची तक्रार #{id} आता {st}.",
           "note": "टीप: {note}", "title_prefix": "नगर सेवा"},
}
STRIKE = {
    "en": {"warn": ("Warning: complaint rejected as false",
                    "Your complaint #{id} was found to be false. This is warning {n} of {block}. After {verify} such "
                    "complaints your account is put under verification, and after {block} it is blocked."),
           "verify": ("Your account is under verification",
                      "Because {n} of your complaints were found to be false, your account is under verification. "
                      "Your new complaints will be checked by the admin before any action. One more false complaint "
                      "will block the account."),
           "block": ("Your account has been blocked",
                     "Because {n} of your complaints were found to be false, your account has been blocked. "
                     "Please contact the municipal office if you think this is a mistake."),
           "verified": ("Your account is verified", "The admin has verified your account. You can use the service normally."),
           "unblocked": ("Your account is open again",
                         "The admin has re-opened your account. It stays under verification for now, so new complaints are checked first.")},
    "hi": {"warn": ("चेतावनी: शिकायत झूठी पाई गई", "आपकी शिकायत #{id} झूठी पाई गई। यह {block} में से चेतावनी {n} है। "
                    "{verify} ऐसी शिकायतों पर खाता सत्यापन में जाता है और {block} पर बंद हो जाता है।"),
           "verify": ("आपका खाता सत्यापन में है", "आपकी {n} शिकायतें झूठी पाई गईं, इसलिए खाता सत्यापन में है। नई शिकायतें पहले एडमिन जाँचेगा। "
                      "एक और झूठी शिकायत पर खाता बंद हो जाएगा।"),
           "block": ("आपका खाता बंद कर दिया गया है", "आपकी {n} शिकायतें झूठी पाई गईं, इसलिए खाता बंद कर दिया गया है। गलती लगे तो नगर कार्यालय से संपर्क करें।"),
           "verified": ("आपका खाता सत्यापित है", "एडमिन ने आपका खाता सत्यापित कर दिया है। आप सामान्य रूप से सेवा का उपयोग कर सकते हैं।"),
           "unblocked": ("आपका खाता फिर से खुल गया है", "एडमिन ने आपका खाता फिर खोल दिया है। अभी वह सत्यापन में है, इसलिए नई शिकायतें पहले जाँची जाएँगी।")},
    "mr": {"warn": ("इशारा: तक्रार खोटी आढळली", "तुमची तक्रार #{id} खोटी आढळली. हा {block} पैकी इशारा {n} आहे. "
                    "{verify} अशा तक्रारींनंतर खाते पडताळणीत जाते आणि {block} नंतर बंद होते."),
           "verify": ("तुमचे खाते पडताळणीत आहे", "तुमच्या {n} तक्रारी खोट्या आढळल्या, म्हणून खाते पडताळणीत आहे. नवीन तक्रारी आधी अ‍ॅडमिन तपासेल. "
                      "आणखी एक खोटी तक्रार आल्यास खाते बंद होईल."),
           "block": ("तुमचे खाते बंद केले आहे", "तुमच्या {n} तक्रारी खोट्या आढळल्या, म्हणून खाते बंद केले आहे. चूक वाटत असल्यास नगर कार्यालयाशी संपर्क करा."),
           "verified": ("तुमचे खाते पडताळले आहे", "अ‍ॅडमिनने तुमचे खाते पडताळले आहे. तुम्ही सेवा नेहमीप्रमाणे वापरू शकता."),
           "unblocked": ("तुमचे खाते पुन्हा सुरू झाले", "अ‍ॅडमिनने तुमचे खाते पुन्हा सुरू केले आहे. ते सध्या पडताळणीत आहे, म्हणून नवीन तक्रारी आधी तपासल्या जातील.")},
}


def _lang(c: Optional[Complaint]) -> str:
    return LANG.get(c.language, "en") if c is not None and c.language else "en"


def _email_ok(addr: Optional[str]) -> bool:
    if not addr or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", addr):
        return False
    return addr.rsplit("@", 1)[1].lower() not in RESERVED_DOMAINS     # demo accounts never get real mail


def _footer() -> str:
    return f"\n\n{config.PUBLIC_URL}" if config.PUBLIC_URL else ""


def notify_user(db: Session, user: Optional[User], subject: str, body: str, complaint_id: Optional[int] = None) -> None:
    """Queue one message on every channel the user can receive. Never raises, never commits (the caller commits)."""
    if user is None:
        return
    db.add(Notification(user_id=user.id, complaint_id=complaint_id, channel="app", subject=subject, body=body,
                        status="sent", sent_at=now()))
    if user.notify_email is not False and _email_ok(user.email):
        db.add(Notification(user_id=user.id, complaint_id=complaint_id, channel="email", to_addr=user.email,
                            subject=subject, body=body + _footer()))
    if user.notify_sms is not False and user.phone:
        db.add(Notification(user_id=user.id, complaint_id=complaint_id, channel="sms", to_addr=user.phone,
                            subject=subject, body=f"{subject}. {body}"[:300]))


def notify_status_change(db: Session, c: Complaint, old, new, actor_id, note: str = "") -> None:
    """Called from add_history for every status change (and for the first status of a new complaint)."""
    lang = _lang(c)
    t, words = T[lang], STATUS_WORD[lang]
    st = words.get(new, new)
    citizen = c.citizen
    if citizen is not None and actor_id != citizen.id or (old is None and citizen is not None):
        if old is None:
            subject, body = t["received"].format(id=c.id), t["received_b"].format(id=c.id, st=st)
        else:
            subject, body = t["changed"].format(id=c.id, st=st), t["changed_b"].format(id=c.id, st=st)
            if new in ("resolved", "rejected") and note:
                body += " " + t["note"].format(note=note[:180])
        notify_user(db, citizen, subject, body, c.id)
    if new == "assigned" and c.officer is not None and actor_id != c.officer.id:
        notify_user(db, c.officer, f"New complaint #{c.id}", f"Complaint #{c.id} ({c.category_final}) has been assigned to you.", c.id)


def notify_strike(db: Session, user: User, kind: str, complaint_id: Optional[int] = None, n: int = 0) -> None:
    lang = "en"
    c = db.get(Complaint, complaint_id) if complaint_id else None
    lang = _lang(c)
    subject, body = STRIKE[lang][kind]
    body = body.format(id=complaint_id, n=n, verify=config.FAKE_STRIKES_VERIFY, block=config.FAKE_STRIKES_BLOCK)
    notify_user(db, user, subject, body, complaint_id)


def notify_admins(db: Session, subject: str, body: str, complaint_id: Optional[int] = None) -> None:
    for admin in db.scalars(select(User).where(User.role == "admin")):
        notify_user(db, admin, subject, body, complaint_id)


# ------------------------------------------------------------------ delivery
def _send_email(to: str, subject: str, body: str) -> str:
    if not config.SMTP_HOST:
        log.warning("[email not configured] to=%s subject=%s", to, subject)
        return "logged"
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.SMTP_FROM or config.SMTP_USER, to, f"Nagar Seva: {subject}"
    msg.set_content(body)
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as s:
        s.starttls()
        if config.SMTP_USER:
            s.login(config.SMTP_USER, config.SMTP_PASSWORD)
        s.send_message(msg)
    return "sent"


def _post(url: str, data: bytes, headers: dict) -> None:
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        if r.status >= 300:
            raise RuntimeError(f"gateway answered {r.status}")


def _send_sms(to: str, text: str) -> str:
    p = config.SMS_PROVIDER
    if p == "twilio" and config.TWILIO_SID:
        auth = base64.b64encode(f"{config.TWILIO_SID}:{config.TWILIO_TOKEN}".encode()).decode()
        _post(f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_SID}/Messages.json",
              urllib.parse.urlencode({"To": to if to.startswith("+") else "+91" + to[-10:], "From": config.TWILIO_FROM, "Body": text}).encode(),
              {"Authorization": "Basic " + auth, "Content-Type": "application/x-www-form-urlencoded"})
        return "sent"
    if p == "webhook" and config.SMS_WEBHOOK_URL:
        headers = {"Content-Type": "application/json"}
        if config.SMS_WEBHOOK_TOKEN:
            headers["Authorization"] = "Bearer " + config.SMS_WEBHOOK_TOKEN
        _post(config.SMS_WEBHOOK_URL, json.dumps({"to": to, "message": text}).encode(), headers)
        return "sent"
    log.warning("[sms not configured] to=%s text=%s", to, text)
    return "logged"


def dispatch_pending(db: Session, limit: int = 50) -> int:
    """Deliver queued email/SMS rows. A failure is kept (status 'failed', retried up to 3 times); it never raises."""
    rows = db.scalars(select(Notification).where(Notification.status == "pending")
                      .where(Notification.channel != "app").order_by(Notification.id).limit(limit)).all()
    for n in rows:
        n.attempts = (n.attempts or 0) + 1
        try:
            n.status = _send_email(n.to_addr, n.subject, n.body) if n.channel == "email" else _send_sms(n.to_addr, n.body)
            n.error, n.sent_at = None, now()
        except Exception as e:                                     # network, wrong password, bad number ...
            n.error = str(e)[:290]
            n.status = "pending" if n.attempts < 3 else "failed"
            log.warning("notification %s failed (%s): %s", n.id, n.channel, e)
    db.commit()
    return len(rows)
