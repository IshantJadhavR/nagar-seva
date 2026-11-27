# -*- coding: utf-8 -*-
"""Location-only priority, photo-vs-text fusion, model selection and the routing gate."""
import io
import pytest
from PIL import Image
from backend.app import config
from backend.app.services import classifier as clf_mod
from backend.app.services.fusion import decide, fuse
from backend.app.services.priority import location_priority, rank
from backend.app.services.routing import RoutingConfig, load_routing_config, route_decision
from backend.tests.conftest import login


# ------------------------------------------------------------------ priority
def _near(**kinds):
    base = {k: None for k in ("school", "hospital", "bus_station", "railway_station", "marketplace", "main_road")}
    base.update({k: {"name": f"{k}-x", "distance_m": d} for k, d in kinds.items()})
    return base


@pytest.mark.parametrize("kind", ["school", "hospital", "bus_station", "railway_station", "marketplace"])
def test_each_public_place_gives_high(kind):
    r = location_priority(_near(**{kind: 120}), radius_m=200)
    assert r["level"] == "high" and r["score"] == 1 and r["basis"] == "map" and r["places"][0]["kind"] == kind
    assert "120 m" in r["reason"] and "based on location" in r["reason"]


def test_radius_edge_and_main_road_does_not_count():
    assert location_priority(_near(school=200), radius_m=200)["level"] == "high"          # on the line counts
    assert location_priority(_near(school=201), radius_m=200)["level"] == "normal"
    assert location_priority(_near(main_road=5), radius_m=200)["level"] == "normal"       # roads are not public places
    assert location_priority(_near(), radius_m=200)["places"] == []


def test_radius_comes_from_config(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_PLACE_RADIUS_M", 100)
    assert location_priority(_near(hospital=150))["level"] == "normal"
    monkeypatch.setattr(config, "PUBLIC_PLACE_RADIUS_M", 300)
    assert location_priority(_near(hospital=150))["level"] == "high"


def test_form_is_only_a_fallback_when_the_map_is_down():
    assert location_priority(None, near_school=True)["basis"] == "form"
    assert location_priority(None, near_hospital=True)["level"] == "high"
    unknown = location_priority(None)
    assert unknown["level"] == "normal" and unknown["basis"] == "unknown"
    # a working map that finds nothing wins over a ticked box
    assert location_priority(_near(), near_school=True)["level"] == "normal"


def test_rank_orders_and_tolerates_legacy_levels():
    assert rank("high") < rank("normal") and rank("critical") < rank("high") and rank("weird") == 9


# ------------------------------------------------------------------ fusion
def P(label, conf=0.95):
    return {"label": label, "confidence": conf}


def test_fusion_statuses():
    assert fuse("Roads", None)["status"] == "not_checked"
    assert fuse("Roads", P("Unclear"))["status"] == "no_signal"
    assert fuse("Roads", P("Garbage", 0.55))["status"] == "no_signal"            # below the 0.60 gate
    agree = fuse("Roads", P("Roads"))
    assert agree["status"] == "agrees" and not agree["force_review"]
    clash = fuse("Roads", P("Garbage"))
    assert clash["status"] == "disagrees" and clash["force_review"] and "Roads" in clash["note"] and "Garbage" in clash["note"]
    for text_cat in ("Water Supply", "Public Health", "Encroachment", "Other"):
        h = fuse(text_cat, P("Drainage"))
        assert h["status"] == "hint" and not h["force_review"]


def _jpg():
    b = io.BytesIO(); Image.new("RGB", (8, 8), "gray").save(b, "JPEG"); return b.getvalue()


def _send(client, who, cid):
    return client.post(f"/complaints/{cid}/image", headers=who, files={"file": ("a.jpg", io.BytesIO(_jpg()), "image/jpeg")})


def _make(client, who, text, ward="Ward-1"):
    return client.post("/complaints", headers=who, json={"text": text, "ward": ward}).json()


def test_photo_that_disagrees_pulls_an_assigned_complaint_back_to_review(client, citizen, admin, photo_says):
    c = _make(client, citizen, "Big pothole on the road near our house, please repair")
    assert c["status"] == "assigned" and c["assigned_officer"]
    photo_says("Garbage")
    r = _send(client, citizen, c["id"])
    assert r.status_code == 200 and r.json()["photo_check"] == "disagrees"
    now = client.get(f"/complaints/{c['id']}", headers=admin).json()
    assert now["status"] == "in_review" and now["route_mode"] == "review" and now["assigned_officer"] is None
    assert "Photo check" in now["route_reason"] and now["history"][-1]["new_status"] == "in_review"
    assert now["geo_check"]["image_ai"]["status"] == "disagrees" and now["geo_check"]["image_ai"]["photo_category"] == "Garbage"
    assert any(x["id"] == c["id"] for x in client.get("/admin/review-queue", headers=admin).json())


def test_photo_that_agrees_or_is_unclear_changes_nothing(client, citizen, admin, photo_says):
    for label, expect in (("Roads", "agrees"), ("Unclear", "no_signal")):
        c = _make(client, citizen, "Big pothole on the road near our house, please repair")
        photo_says(label)
        assert _send(client, citizen, c["id"]).json()["photo_check"] == expect
        now = client.get(f"/complaints/{c['id']}", headers=admin).json()
        assert now["status"] == "assigned" and now["assigned_officer"]
        assert now["geo_check"]["image_ai"]["status"] == expect


def test_photo_hint_for_text_the_model_could_not_place(client, citizen, admin, photo_says):
    c = _make(client, citizen, "Please look into this matter at the earliest, thank you")
    assert c["status"] == "in_review"
    photo_says("Garbage")
    assert _send(client, citizen, c["id"]).json()["photo_check"] == "hint"
    now = client.get(f"/complaints/{c['id']}", headers=admin).json()
    assert now["status"] == "in_review" and now["geo_check"]["image_ai"]["photo_category"] == "Garbage"


def test_citizen_cannot_see_the_photo_analysis_priority_or_urgent(client, citizen, photo_says):
    c = _make(client, citizen, "Big pothole on the road near our house, please repair")
    photo_says("Garbage"); _send(client, citizen, c["id"])
    mine = client.get(f"/complaints/{c['id']}", headers=citizen).json()
    assert not {"priority_level", "priority_score", "priority_breakdown", "urgent"} & set(mine)
    assert all(not {"priority_level", "urgent"} & set(x) for x in client.get("/complaints/mine", headers=citizen).json())


# ------------------------------------------------------------------ language, model choice, gate
def test_language_detection():
    d = clf_mod.detect_language
    assert d("There is a big pothole on the road") == "English"
    assert d("सड़क पर बड़ा गड्ढा हो गया है") == "Hindi"
    assert d("आमच्या गल्लीत कचरा साचला आहे") == "Marathi"
    assert d("12345 !!!") == "English"


def test_auto_model_falls_back_to_tfidf_without_muril(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "MURIL_DIR", tmp_path / "nope")
    monkeypatch.setattr(config, "TEXT_MODEL", "auto")
    assert clf_mod._muril_possible() is False
    clf_mod.get_classifier.cache_clear()
    try:
        assert clf_mod.get_classifier().name == "tfidf-logreg"
    finally:
        clf_mod.get_classifier.cache_clear()


def test_routing_gate_comes_from_the_active_model_and_env_can_override(monkeypatch):
    class M:
        routing = {"threshold": 0.9, "margin": 0.1}
    assert load_routing_config(M()).threshold == 0.9
    monkeypatch.setattr(config, "ROUTE_THRESHOLD", "0.75")
    assert load_routing_config(M()).threshold == 0.75
    monkeypatch.setattr(config, "ROUTE_THRESHOLD", None)
    assert load_routing_config(object()).threshold == 0.64         # falls back to routing_config.json


# ------------------------------------------------------------------ who decides: text, photo or both
CFG = RoutingConfig(threshold=0.85, margin=0.10, secondary_min=0.25)


def _dec(probs):
    return route_decision(probs, CFG), probs


def test_photo_alone_can_route_when_it_is_confident():
    d = decide(None, {}, P("Garbage", 0.80))
    assert d["category"] == "Garbage" and d["mode"] == "auto" and d["source"] == "photo"
    for weak in (P("Unclear", 0.95), P("Roads", 0.45), None):
        d = decide(None, {}, weak)
        assert d["mode"] == "review" and d["reasons"]


def test_vague_text_is_settled_by_the_photo():
    dec, probs = _dec({"Other": 0.70, "Roads": 0.10, "Garbage": 0.10, "Drainage": 0.10})
    d = decide(dec, probs, P("Garbage", 0.80))
    assert d["category"] == "Garbage" and d["mode"] == "auto" and d["source"] == "photo" and d["reasons"] == []


def test_photo_breaks_a_tie_between_the_two_best_text_categories():
    dec, probs = _dec({"Water Supply": 0.50, "Drainage": 0.45, "Other": 0.05})
    d = decide(dec, probs, P("Drainage", 0.75))
    assert d["category"] == "Drainage" and d["mode"] == "auto"
    d = decide(dec, probs, P("Garbage", 0.75))                      # photo names a third category: a person decides
    assert d["mode"] == "review" and d["category"] == "Water Supply" and d["secondary"] == "Garbage"


def test_agreeing_photo_lifts_text_that_was_below_the_gate():
    dec, probs = _dec({"Roads": 0.70, "Garbage": 0.20, "Other": 0.10})
    assert dec["mode"] == "review"
    d = decide(dec, probs, P("Roads", 0.70))
    assert d["mode"] == "auto" and d["category"] == "Roads" and d["source"] == "text+photo"
    weak, wp = _dec({"Roads": 0.35, "Garbage": 0.33, "Water Supply": 0.30, "Other": 0.02})
    assert decide(weak, wp, P("Roads", 0.9))["mode"] == "review"      # text this weak is never rescued


def test_confident_text_against_a_different_photo_goes_to_a_person():
    dec, probs = _dec({"Roads": 0.95, "Garbage": 0.03, "Other": 0.02})
    assert dec["mode"] == "auto"
    d = decide(dec, probs, P("Garbage", 0.90))
    assert d["mode"] == "review" and d["category"] == "Roads" and d["secondary"] == "Garbage"
    assert decide(dec, probs, P("Unclear", 0.9))["mode"] == "auto"       # an unclear photo changes nothing


# ------------------------------------------------------------------ the website's endpoint: photo and/or text
def _submit(client, who, text=None, photo=True, **extra):
    data = {k: v for k, v in {"text": text, **extra}.items() if v is not None}
    files = {"file": ("a.jpg", io.BytesIO(_jpg()), "image/jpeg")} if photo else None
    return client.post("/complaints/submit", headers=who, data=data, files=files)


def test_photo_only_complaint_is_routed_by_the_photo(client, citizen, admin, photo_says):
    photo_says("Garbage", 0.9)
    r = _submit(client, citizen)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["status"] == "assigned" and c["department"] == "Solid Waste Management" and c["image_path"]
    assert not {"confidence", "route_reason", "geo_check", "priority_level", "urgent", "category_pred"} & set(c)
    staff = client.get(f"/complaints/{c['id']}", headers=admin).json()
    assert staff["text"] == "" and staff["geo_check"]["image_ai"]["category_from"] == "photo"
    assert staff["confidence"] >= 0.9


def test_photo_only_with_nothing_clear_goes_to_review(client, citizen, photo_says):
    photo_says("Unclear", 0.9)
    c = _submit(client, citizen).json()
    assert c["status"] == "in_review" and c["assigned_officer"] is None


def test_vague_text_with_photo_uses_the_photo(client, citizen, photo_says):
    photo_says("Roads", 0.8)
    c = _submit(client, citizen, text="please look at this problem soon").json()
    assert c["status"] == "assigned" and c["department"] == "Public Works Department"


def test_conflicting_text_and_photo_goes_to_review(client, citizen, admin, photo_says):
    photo_says("Garbage", 0.9)
    c = _submit(client, citizen, text="Big pothole on the road near our house").json()
    assert c["status"] == "in_review"
    staff = client.get(f"/complaints/{c['id']}", headers=admin).json()
    assert staff["secondary_category"] == "Garbage" and staff["geo_check"]["image_ai"]["status"] == "disagrees"


def test_submit_needs_a_photo_or_enough_text(client, citizen):
    assert _submit(client, citizen, photo=False).status_code == 422
    assert _submit(client, citizen, text="short", photo=False).status_code == 422
    ok = _submit(client, citizen, text="Garbage has not been collected in our lane", photo=False)
    assert ok.status_code == 201 and ok.json()["image_path"] is None
    bad_pin = _submit(client, citizen, text="Garbage has not been collected in our lane", photo=False, lat=28.6, lng=77.2)
    assert bad_pin.status_code == 422 and "outside" in bad_pin.json()["detail"].lower()
    exe = client.post("/complaints/submit", headers=citizen, data={"text": "Garbage in the lane for days"},
                      files={"file": ("x.exe", io.BytesIO(b"MZ"), "application/octet-stream")})
    assert exe.status_code == 415
