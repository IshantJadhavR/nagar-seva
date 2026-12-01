# -*- coding: utf-8 -*-
"""Deadlines/escalation, notifications and fake-complaint strikes."""
from datetime import timedelta

from sqlalchemy import select

from backend.app import config
from backend.app.database import SessionLocal
from backend.app.models import Complaint, Notification, StatusHistory, User, now
from backend.app.services import escalation
from backend.app.services.notify import dispatch_pending
from backend.tests.conftest import login

POTHOLE = "Big pothole on the road near the temple, please repair it soon."


def register(client, email, name="Test Citizen", phone=None):
    body = {"name": name, "email": email, "password": "Secret@123"}
    if phone:
        body["phone"] = phone
    assert client.post("/auth/register", json=body).status_code == 201
    return login(client, email, "Secret@123")


def file_complaint(client, headers, text=POTHOLE):
    r = client.post("/complaints", headers=headers, json={"text": text, "lat": 19.9, "lng": 74.4, "ward": "Ward-1"})
    assert r.status_code == 201, r.text
    return r.json()


def reject(client, admin, cid, fake):
    return client.post(f"/admin/complaints/{cid}/reject", headers=admin, json={"reason": "Nothing was found here", "fake": fake})


# ---------------------------------------------------------------- notifications
def test_status_change_notifies_citizen_in_app_email_and_sms(client, admin):
    h = register(client, "ravi.kale@gmail.com", phone="9822012345")
    c = file_complaint(client, h)
    inbox = client.get("/notifications", headers=h).json()
    assert inbox["unread"] >= 1 and f"#{c['id']}" in inbox["items"][0]["subject"]
    out = [o for o in client.get("/admin/outbox", headers=admin).json() if o["subject"] == inbox["items"][0]["subject"]]
    assert {o["channel"] for o in out} == {"email", "sms"} and all(o["status"] == "pending" for o in out)
    # an admin rejects it: the citizen is told again, with the reason
    assert reject(client, admin, c["id"], fake=False).status_code == 200
    assert "rejected" in client.get("/notifications", headers=h).json()["items"][0]["subject"]
    # mark as read
    nid = client.get("/notifications", headers=h).json()["items"][0]["id"]
    assert client.post(f"/notifications/{nid}/read", headers=h).status_code == 200
    assert client.post("/notifications/read-all", headers=h).status_code == 200
    assert client.get("/notifications", headers=h).json()["unread"] == 0


def test_marathi_complaint_gets_marathi_message(client):
    h = register(client, "sunita.pawar@gmail.com")
    file_complaint(client, h, "आमच्या गल्लीत रस्त्यावर मोठा खड्डा आहे, कृपया दुरुस्त करा")
    assert "तक्रार" in client.get("/notifications", headers=h).json()["items"][0]["subject"]


def test_email_sms_can_be_switched_off(client, admin):
    h = register(client, "quiet.user@gmail.com", phone="9822099999")
    assert client.put("/auth/notifications", headers=h, json={"email": False, "sms": False}).status_code == 200
    assert client.get("/auth/me", headers=h).json()["notify_email"] is False
    c = file_complaint(client, h)
    mine = [o for o in client.get("/admin/outbox", headers=admin).json() if f"#{c['id']}" in o["subject"]]
    assert mine == []                                    # nothing queued for email/SMS
    assert client.get("/notifications", headers=h).json()["unread"] >= 1       # the in-app inbox stays on


def test_demo_example_addresses_are_never_mailed(client, admin):
    h = login(client, "citizen@example.com", "Citizen@123")
    c = file_complaint(client, h)
    assert [o for o in client.get("/admin/outbox", headers=admin).json() if f"#{c['id']}" in o["subject"]] == []


def test_dispatch_logs_when_not_configured_sends_when_configured_and_retries(client, monkeypatch):
    h = register(client, "mail.test@gmail.com")
    file_complaint(client, h)
    db = SessionLocal()
    try:
        assert dispatch_pending(db) >= 1
        row = db.scalars(select(Notification).where(Notification.to_addr == "mail.test@gmail.com")).first()
        assert row.status == "logged"                    # no SMTP configured: only written to the log

        sent = []

        class FakeSMTP:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def starttls(self): pass
            def login(self, u, p): pass
            def send_message(self, m): sent.append(m)
        monkeypatch.setattr(config, "SMTP_HOST", "smtp.test")
        monkeypatch.setattr("backend.app.services.notify.smtplib.SMTP", FakeSMTP)
        row.status = "pending"; db.commit()
        dispatch_pending(db)
        db.refresh(row)
        assert row.status == "sent" and sent and sent[0]["To"] == "mail.test@gmail.com"

        class Broken(FakeSMTP):
            def send_message(self, m): raise OSError("mail server down")
        monkeypatch.setattr("backend.app.services.notify.smtplib.SMTP", Broken)
        row.status, row.attempts = "pending", 0; db.commit()
        for _ in range(3):
            dispatch_pending(db)
        db.refresh(row)
        assert row.status == "failed" and "mail server down" in row.error
    finally:
        db.close()


# ---------------------------------------------------------------- deadlines / escalation
def _age(cid, days):
    db = SessionLocal()
    try:
        c = db.get(Complaint, cid)
        c.created_at = now() - timedelta(days=days)
        for h in db.scalars(select(StatusHistory).where(StatusHistory.complaint_id == cid)):
            h.created_at = now() - timedelta(days=days)
        db.commit()
    finally:
        db.close()


def test_overdue_complaint_is_reported_to_admin_once_per_deadline(client, admin):
    h = register(client, "slow.case@gmail.com")
    c = file_complaint(client, h)
    assert c["id"] not in [x["id"] for x in client.get("/admin/overdue", headers=admin).json()]     # brand new
    _age(c["id"], config.ACT_DAYS + 2)
    overdue = {x["id"]: x for x in client.get("/admin/overdue", headers=admin).json()}
    assert c["id"] in overdue and overdue[c["id"]]["days_waiting"] >= config.ACT_DAYS
    assert client.post("/admin/escalate-now", headers=admin).json()["escalated"] >= 1
    assert client.post("/admin/escalate-now", headers=admin).json()["escalated"] == 0              # not repeated at once
    alerts = client.get("/notifications", headers=admin).json()["items"]
    assert any(f"#{c['id']}" in a["subject"] and "Overdue" in a["subject"] for a in alerts)
    db = SessionLocal()
    try:
        assert db.get(Complaint, c["id"]).escalation_count == 1
        # one more full deadline later it is reported again
        later = now() + timedelta(days=config.ACT_DAYS + 1)
        assert escalation.run_escalation(db, at=later) >= 1
        assert db.get(Complaint, c["id"]).escalation_count == 2
    finally:
        db.close()


def test_urgent_complaints_have_a_shorter_deadline_and_working_ones_a_longer_one(client):
    db = SessionLocal()
    try:
        c = db.scalars(select(Complaint)).first()
        c.status, c.urgent, c.priority_level = "assigned", True, "high"
        assert escalation.deadline(c) == timedelta(days=config.ACT_DAYS_HIGH)
        c.urgent, c.priority_level = False, "normal"
        assert escalation.deadline(c) == timedelta(days=config.ACT_DAYS)
        c.status = "in_progress"
        assert escalation.deadline(c) == timedelta(days=config.WORK_DAYS)
        db.rollback()
    finally:
        db.close()


def test_acting_on_a_complaint_clears_it_from_the_overdue_list(client, admin):
    h = register(client, "resolved.fast@gmail.com")
    c = file_complaint(client, h)
    _age(c["id"], config.ACT_DAYS + 2)
    assert c["id"] in [x["id"] for x in client.get("/admin/overdue", headers=admin).json()]
    assert reject(client, admin, c["id"], fake=False).status_code == 200
    assert c["id"] not in [x["id"] for x in client.get("/admin/overdue", headers=admin).json()]


# ---------------------------------------------------------------- fake complaints
def test_three_false_complaints_warning_then_verification_then_block(client, admin):
    email = "serial.faker@gmail.com"
    h = register(client, email)
    uid = client.get("/auth/me", headers=h).json()["id"]

    # strike 1: only a warning, the account still works as before
    c1 = file_complaint(client, h)
    assert c1["status"] == "assigned"
    assert reject(client, admin, c1["id"], fake=True).status_code == 200
    assert client.get("/auth/me", headers=h).json()["account_status"] == "active"
    assert any("Warning" in n["subject"] for n in client.get("/notifications", headers=h).json()["items"])
    assert reject(client, admin, c1["id"], fake=True).status_code == 409              # cannot be counted twice

    # strike 2: under verification, the next complaint goes to the admin first, not to an officer
    c2 = file_complaint(client, h)
    assert reject(client, admin, c2["id"], fake=True).status_code == 200
    assert client.get("/auth/me", headers=h).json()["account_status"] == "verification"
    c3 = file_complaint(client, h)
    assert c3["status"] == "in_review" and c3["assigned_officer"] is None
    flagged = {u["id"]: u for u in client.get("/admin/users/flagged", headers=admin).json()}
    assert flagged[uid]["status"] == "verification" and flagged[uid]["strikes"] == 2

    # strike 3: blocked. Login is refused, and so is a token that was issued earlier
    assert reject(client, admin, c3["id"], fake=True).status_code == 200
    assert client.get("/admin/users/flagged", headers=admin).json()[0]["status"] == "blocked"
    r = client.post("/auth/login", json={"email": email, "password": "Secret@123"})
    assert r.status_code == 403 and "blocked" in r.json()["detail"]
    assert client.get("/complaints/mine", headers=h).status_code == 403

    # the admin can re-open it: still under verification, one more false complaint blocks again
    assert client.post(f"/admin/users/{uid}/unblock", headers=admin, json={"note": "Called him"}).json()["status"] == "verification"
    h2 = login(client, email, "Secret@123")
    assert client.post(f"/admin/users/{uid}/verify", headers=admin, json={}).json()["status"] == "active"
    c4 = file_complaint(client, h2)
    assert c4["status"] == "assigned"
    assert reject(client, admin, c4["id"], fake=True).status_code == 200
    assert client.post("/auth/login", json={"email": email, "password": "Secret@123"}).status_code == 403


def test_normal_rejection_gives_no_strike_and_admin_can_block_directly(client, admin):
    h = register(client, "duplicate.person@gmail.com")
    uid = client.get("/auth/me", headers=h).json()["id"]
    c = file_complaint(client, h)
    assert reject(client, admin, c["id"], fake=False).status_code == 200
    assert uid not in [u["id"] for u in client.get("/admin/users/flagged", headers=admin).json()]
    assert client.post(f"/admin/users/{uid}/block", headers=admin, json={"note": "Abusive messages"}).json()["status"] == "blocked"
    assert client.post("/auth/login", json={"email": "duplicate.person@gmail.com", "password": "Secret@123"}).status_code == 403
    # only citizens can be managed, and only by an admin
    assert client.post("/admin/users/1/block", headers=admin, json={}).status_code == 404       # id 1 is the admin
    assert client.get("/admin/users/flagged", headers=h).status_code in (401, 403)


def test_officer_can_only_raise_a_suspicion(client, admin):
    h = register(client, "maybe.fake@gmail.com")
    uid = client.get("/auth/me", headers=h).json()["id"]
    c = file_complaint(client, h)
    off = None
    for e in ("public.officer1@example.com", "public.officer2@example.com"):
        t = login(client, e, "Officer@123")
        if any(x["id"] == c["id"] for x in client.get("/officer/complaints", headers=t).json()):
            off = t
    assert off is not None
    r = client.post(f"/officer/complaints/{c['id']}/suspect-fake", headers=off, json={"note": "Road is perfect, no pothole"})
    assert r.status_code == 200
    assert c["id"] in [x["id"] for x in client.get("/admin/suspected-fake", headers=admin).json()]
    assert any("Possible false" in n["subject"] for n in client.get("/notifications", headers=admin).json()["items"])
    # no automatic punishment
    assert uid not in [u["id"] for u in client.get("/admin/users/flagged", headers=admin).json()]
    # the citizen never sees the suspicion
    assert "fake_suspected" not in client.get(f"/complaints/{c['id']}", headers=h).json()


def test_admin_can_dismiss_or_confirm_an_officer_doubt(client, admin):
    h = register(client, "doubt.case@gmail.com")
    uid = client.get("/auth/me", headers=h).json()["id"]
    c = file_complaint(client, h)
    off = None
    for e in ("public.officer1@example.com", "public.officer2@example.com"):
        t = login(client, e, "Officer@123")
        if any(x["id"] == c["id"] for x in client.get("/officer/complaints", headers=t).json()):
            off = t
    assert client.post(f"/officer/complaints/{c['id']}/suspect-fake", headers=off, json={"note": "Nothing at this place"}).status_code == 200
    assert client.post(f"/admin/complaints/{c['id']}/clear-suspicion", headers=admin, json={"note": ""}).status_code == 200
    assert c["id"] not in [x["id"] for x in client.get("/admin/suspected-fake", headers=admin).json()]
    assert client.post(f"/admin/complaints/{c['id']}/clear-suspicion", headers=admin, json={"note": ""}).status_code == 404
    assert uid not in [u["id"] for u in client.get("/admin/users/flagged", headers=admin).json()]
    # a second complaint: the admin agrees it is false, from the same list -> strike
    c2 = file_complaint(client, h)
    off2 = None
    for e in ("public.officer1@example.com", "public.officer2@example.com"):
        t = login(client, e, "Officer@123")
        if any(x["id"] == c2["id"] for x in client.get("/officer/complaints", headers=t).json()):
            off2 = t
    client.post(f"/officer/complaints/{c2['id']}/suspect-fake", headers=off2, json={"note": "Nothing at this place"})
    assert reject(client, admin, c2["id"], fake=True).status_code == 200
    assert client.get("/admin/users/flagged", headers=admin).json()[0]["strikes"] >= 1
