import os
import tempfile
from pathlib import Path

# Must be set BEFORE the app is imported
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test.db'}"
# Tests must never use the real .env: no real email/SMS, and the demo accounts the tests log in with
for _k, _v in {"SMTP_HOST": "", "SMS_PROVIDER": "", "PUBLIC_URL": "", "ADMIN_EMAIL": "admin@example.com",
               "ADMIN_PASSWORD": "Admin@123", "OFFICER_PASSWORD": "Officer@123", "SEED_DEMO_CITIZEN": "1"}.items():
    os.environ[_k] = _v
os.environ["BACKGROUND_JOBS"] = "0"          # tests call the jobs themselves
os.environ["UPLOAD_DIR"] = str(Path(_tmp) / "uploads")

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.routers.complaints import classifier_dep, image_clf_dep


class StubClassifier:
    """Keyword-based fake model so API tests do not need the trained model."""
    def predict(self, text):
        t = text.lower()
        p = {k: 0.01 for k in ["Roads", "Garbage", "Water Supply", "Drainage", "Streetlight", "Public Health", "Encroachment", "Other"]}
        if "pothole" in t or "road" in t:
            p["Roads"] = 0.90
        elif "garbage" in t:
            p["Garbage"] = 0.90
        elif "pipe" in t or "water" in t:
            p["Water Supply"] = 0.50; p["Drainage"] = 0.45          # ambiguous -> review
        else:
            p["Other"] = 0.90
        s = sum(p.values())
        return {k: v / s for k, v in p.items()}


class StubImageClassifier:
    """Photo model stand-in: the answer is set by the test through `answer`; None = unreadable image."""
    name = "stub-image"
    answer = {"label": "Unclear", "confidence": 0.99, "probs": {}}

    def predict(self, data):
        return StubImageClassifier.answer


@pytest.fixture
def photo_says():
    def _set(label, confidence=0.95):
        StubImageClassifier.answer = {"label": label, "confidence": confidence, "probs": {label: confidence}}
    yield _set
    StubImageClassifier.answer = {"label": "Unclear", "confidence": 0.99, "probs": {}}


@pytest.fixture(autouse=True)
def _map_offline_by_default(monkeypatch):
    """No test may reach the real OpenStreetMap servers. test_geo.fake_map replaces this with a scripted fake."""
    from backend.app.services import geo

    def down(*a, **k):
        raise OSError("offline in tests")
    monkeypatch.setattr(geo, "_http_json", down)


@pytest.fixture(scope="session")
def client():
    app.dependency_overrides[classifier_dep] = lambda: StubClassifier()
    app.dependency_overrides[image_clf_dep] = lambda: StubImageClassifier()
    with TestClient(app) as c:          # runs lifespan -> seeds demo data
        yield c


def login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def citizen(client):
    return login(client, "citizen@example.com", "Citizen@123")


@pytest.fixture(scope="session")
def admin(client):
    return login(client, "admin@example.com", "Admin@123")
