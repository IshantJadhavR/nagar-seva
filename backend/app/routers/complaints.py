import io
import uuid
from typing import Optional
from pydantic import ValidationError
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import config
from ..auth import get_current_user, require_roles
from ..database import get_db
from ..models import Complaint, User
from ..schemas import ComplaintIn, ConfirmIn, PredictIn, ReopenIn
from ..services import geo
from ..services.classifier import detect_language, get_classifier
from ..services.common import add_history, audit, complaint_out
from ..services.fusion import decide, fuse
from ..services.image_classifier import get_image_classifier
from ..services.priority import location_priority
from ..services.routing import department_for, load_routing_config, pick_officer, route_decision
from ..services.severity import priority_score

router = APIRouter(tags=["complaints"])


def classifier_dep():
    try:
        return get_classifier()
    except RuntimeError as e:
        raise HTTPException(503, str(e))


def image_clf_dep():
    return get_image_classifier()            # None when the photo model is not installed


def _emergency(text: str, category: str):
    """Safety phrase check (live wire, open manhole ...). Not a priority level: it only sends the case to a human."""
    sev = priority_score(text, category)
    return sev["critical_reason"] if sev["critical"] else None


@router.post("/predict")
def predict(body: PredictIn, clf=Depends(classifier_dep), db: Session = Depends(get_db)):
    """Public demo endpoint: category + confidence + department, nothing is stored. (No priority: that needs a location.)"""
    probs = clf.predict(body.text)
    dec = route_decision(probs, load_routing_config(clf))
    emergency = _emergency(body.text, dec["category"])
    dept_id = department_for(db, dec["category"])
    from ..models import Department
    dept = db.get(Department, dept_id) if dept_id else None
    top3 = sorted(probs.items(), key=lambda kv: -kv[1])[:3]
    return {"language": detect_language(body.text), "category": dec["category"],
            "confidence": round(dec["confidence"], 3), "top3": [(k, round(v, 3)) for k, v in top3],
            "department": dept.name if dept else None, "would_auto_route": dec["mode"] == "auto" and not emergency,
            "review_reasons": dec["reasons"] + ([f"CRITICAL: {emergency}"] if emergency else []),
            "secondary_category": dec["secondary"], "model": getattr(clf, "name", "unknown")}


MIN_TEXT = 10


def _save_image(data: bytes, content_type: Optional[str]) -> str:
    ext = config.ALLOWED_IMAGE_TYPES.get(content_type or "")
    if not ext:
        raise HTTPException(415, "Only JPEG, PNG or WebP images are allowed")
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"Image too large (max {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB)")
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}{ext}"                          # never trust the client's file name
    (config.UPLOAD_DIR / name).write_bytes(data)
    return name


def _create(db: Session, user: User, clf, body: ComplaintIn, photo, image_name: Optional[str]) -> Complaint:
    """The whole decision, in one place: text and/or photo -> category -> department -> officer or review queue."""
    text = (body.text or "").strip()
    if text:
        probs = clf.predict(text)
        text_dec = route_decision(probs, load_routing_config(clf))
    else:
        probs, text_dec = {}, None
    dec = decide(text_dec, probs, photo)
    category = dec["category"]

    # the server asks the map itself; we never trust the browser's claim about what is near the pin
    place = geo.analyse(db, body.lat, body.lng, body.address)
    pri = location_priority(place["nearby"], body.near_school, body.near_hospital)

    mode, reasons = dec["mode"], list(dec["reasons"])
    emergency = _emergency(text, category) if text else None
    urgent = bool(emergency)
    if urgent:                       # safety emergencies always go to a human, regardless of confidence
        mode = "review"
        reasons.append(f"CRITICAL: {emergency}")
    if user.account_status == "verification" and mode == "auto":     # repeated false complaints: the admin checks first
        mode = "review"
        reasons.append("Account is under verification (earlier complaints were false): admin must check this one")
    dept_id = department_for(db, category)
    officer = None
    if mode == "auto":
        officer = pick_officer(db, dept_id, body.ward)
        if officer is None:
            mode = "review"
            reasons.append("No officer available in this department")

    geo_check = {k: place[k] for k in ("nearby", "address_distance_m", "address_mismatch", "nearby_checked")}
    location_flag = "check_address" if place["address_mismatch"] else None
    if photo is not None or image_name:
        fus = dec.get("fusion") or fuse(category, photo)
        geo_check["image_ai"] = {**fus, "category_from": dec["source"], "probs": (photo or {}).get("probs")}
    c = Complaint(
        citizen_id=user.id, text=text, language=detect_language(text) if text else "Photo",
        category_pred=category, confidence=dec["confidence"], probs=dec["probs"] or {}, category_final=category,
        department_id=dept_id, secondary_category=dec["secondary"],
        priority_level=pri["level"], priority_score=pri["score"], priority_breakdown=pri,
        urgent=urgent, status="assigned" if mode == "auto" else "in_review", route_mode=mode,
        route_reason="; ".join(reasons), assigned_officer_id=officer.id if officer else None,
        lat=body.lat, lng=body.lng, address=body.address, ward=body.ward, image_path=image_name,
        geo_address=place["geo_address"], geo_check=geo_check, location_flag=location_flag)
    db.add(c); db.flush()
    note = "Complaint submitted" + (" with a photo" if image_name else "")
    add_history(db, c, None, c.status, user.id, note)
    audit(db, user.id, "create_complaint", "complaint", c.id, mode=mode, category=category, source=dec["source"],
          confidence=round(dec["confidence"], 3), priority=pri["level"], model=getattr(clf, "name", "unknown"))
    db.commit(); db.refresh(c)
    return c


@router.post("/complaints", status_code=201)
def create_complaint(body: ComplaintIn, user: User = Depends(require_roles("citizen")),
                     clf=Depends(classifier_dep), db: Session = Depends(get_db)):
    """Text-only complaint (JSON). The website uses /complaints/submit, which also accepts a photo."""
    if len((body.text or "").strip()) < MIN_TEXT:
        raise HTTPException(422, f"Please write at least {MIN_TEXT} characters, or send a photo")
    return complaint_out(_create(db, user, clf, body, None, None), with_history=True, hide_priority=True)


@router.post("/complaints/submit", status_code=201)
async def submit_complaint(text: Optional[str] = Form(None), lat: Optional[float] = Form(None), lng: Optional[float] = Form(None),
                           address: Optional[str] = Form(None), ward: Optional[str] = Form(None),
                           file: Optional[UploadFile] = File(None), user: User = Depends(require_roles("citizen")),
                           clf=Depends(classifier_dep), img_clf=Depends(image_clf_dep), db: Session = Depends(get_db)):
    """What the website sends: a photo and/or a description, plus the pin. Either one is enough."""
    try:
        body = ComplaintIn(text=(text or "").strip() or None, lat=lat, lng=lng,
                           address=(address or "").strip() or None, ward=(ward or "").strip() or None)
    except ValidationError as e:                                 # e.g. the pin is outside the service area
        raise HTTPException(422, e.errors()[0]["msg"].removeprefix("Value error, "))
    data = await file.read(config.MAX_UPLOAD_BYTES + 1) if file is not None and file.filename else b""
    if not data and len((body.text or "").strip()) < MIN_TEXT:
        raise HTTPException(422, f"Add a photo, or write at least {MIN_TEXT} characters")
    image_name = _save_image(data, file.content_type) if data else None
    photo = await run_in_threadpool(img_clf.predict, data) if (data and img_clf) else None
    c = await run_in_threadpool(_create, db, user, clf, body, photo, image_name)
    if image_name:                                               # keep the photo's own GPS check, like /image does
        _record_photo_gps(db, c, data)
    return complaint_out(c, with_history=True, hide_priority=True)


@router.get("/complaints/mine")
def my_complaints(user: User = Depends(require_roles("citizen")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Complaint).where(Complaint.citizen_id == user.id).order_by(Complaint.id.desc())).all()
    return [complaint_out(c, hide_priority=True) for c in rows]


def _can_view(user: User, c: Complaint) -> bool:
    if user.role == "admin":
        return True
    if user.role == "citizen":
        return c.citizen_id == user.id
    return c.assigned_officer_id == user.id or (user.department_id and c.department_id == user.department_id)


@router.get("/complaints/{cid}")
def get_complaint(cid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.get(Complaint, cid)
    if not c or not _can_view(user, c):
        raise HTTPException(404, "Complaint not found")      # same message: do not reveal existence
    return complaint_out(c, with_history=True, viewer=user)


def _apply_photo_gps(c: Complaint, check: dict, data: bytes) -> None:
    """Does the photo's own GPS (EXIF) agree with the pin? Many photos carry none; then we say nothing."""
    gps = geo.photo_gps(io.BytesIO(data))
    if not gps:
        return
    check["photo_gps"] = {"lat": round(gps[0], 6), "lng": round(gps[1], 6)}
    if c.lat is not None:
        dist = round(geo.haversine_m(c.lat, c.lng, gps[0], gps[1]))
        check["photo_distance_m"] = dist
        if dist > geo.PHOTO_MISMATCH_M and c.location_flag in (None, "check_address"):
            c.location_flag = "photo_far"


def _record_photo_gps(db: Session, c: Complaint, data: bytes) -> None:
    check = dict(c.geo_check or {})
    _apply_photo_gps(c, check, data)
    c.geo_check = check
    db.commit(); db.refresh(c)


@router.post("/complaints/{cid}/image")
async def upload_image(cid: int, file: UploadFile = File(...), user: User = Depends(require_roles("citizen")),
                       db: Session = Depends(get_db), img_clf=Depends(image_clf_dep)):
    c = db.get(Complaint, cid)
    if not c or c.citizen_id != user.id:
        raise HTTPException(404, "Complaint not found")
    data = await file.read(config.MAX_UPLOAD_BYTES + 1)
    name = _save_image(data, file.content_type)
    c.image_path = name
    check = dict(c.geo_check or {})
    _apply_photo_gps(c, check, data)

    # what does the photo show, and does it agree with the text? (evidence only; see services/fusion.py)
    photo = await run_in_threadpool(img_clf.predict, data) if img_clf else None
    fus = fuse(c.category_final, photo)
    check["image_ai"] = {**fus, "model": getattr(img_clf, "name", None), "probs": (photo or {}).get("probs")}
    if fus["force_review"] and c.status == "assigned":
        # routed on the text alone and the officer has not started: take it back so a person looks at both
        old_status, c.status, c.route_mode = c.status, "in_review", "review"
        c.assigned_officer_id = None
        c.route_reason = "; ".join(x for x in (c.route_reason, "Photo check: " + fus["note"]) if x)
        add_history(db, c, old_status, c.status, user.id, "Sent to review: " + fus["note"])
    elif fus["force_review"]:
        c.route_reason = "; ".join(x for x in (c.route_reason, "Photo check: " + fus["note"]) if x)
    c.geo_check = check
    audit(db, user.id, "upload_image", "complaint", c.id, photo_check=fus["status"])
    db.commit()
    return {"image_path": name, "photo_gps": check.get("photo_gps"), "photo_distance_m": check.get("photo_distance_m"),
            "photo_check": fus["status"]}


@router.post("/complaints/{cid}/confirm")
def confirm(cid: int, body: ConfirmIn, user: User = Depends(require_roles("citizen")), db: Session = Depends(get_db)):
    c = db.get(Complaint, cid)
    if not c or c.citizen_id != user.id:
        raise HTTPException(404, "Complaint not found")
    if c.status != "resolved":
        raise HTTPException(409, "Only resolved complaints can be confirmed")
    old, c.status = c.status, "closed"
    c.rating, c.feedback = body.rating, body.feedback
    add_history(db, c, old, "closed", user.id, "Citizen confirmed the resolution")
    audit(db, user.id, "confirm", "complaint", c.id)
    db.commit(); db.refresh(c)
    return complaint_out(c, with_history=True, hide_priority=True)


@router.post("/complaints/{cid}/reopen")
def reopen(cid: int, body: ReopenIn, user: User = Depends(require_roles("citizen")), db: Session = Depends(get_db)):
    c = db.get(Complaint, cid)
    if not c or c.citizen_id != user.id:
        raise HTTPException(404, "Complaint not found")
    if c.status != "resolved":
        raise HTTPException(409, "Only resolved complaints can be reopened")
    old, c.status = c.status, "reopened"
    add_history(db, c, old, "reopened", user.id, body.note)
    audit(db, user.id, "reopen", "complaint", c.id)
    db.commit(); db.refresh(c)
    return complaint_out(c, with_history=True, hide_priority=True)
