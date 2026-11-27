# -*- coding: utf-8 -*-
"""Checks the MuRIL loading/prediction CODE with a tiny random BERT (not the 950 MB model, so no accuracy claims).
Skipped automatically where torch / transformers are not installed."""
import json
import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")

from backend.app import config
from backend.app.services import classifier as clf_mod
from backend.app.services.routing import load_routing_config

LABELS = ["Drainage", "Encroachment", "Garbage", "Other", "Public Health", "Roads", "Streetlight", "Water Supply"]


@pytest.fixture
def tiny_muril(tmp_path):
    words = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", "pothole", "road", "garbage", "सड़क", "गड्ढा"]
    (tmp_path / "vocab.txt").write_text("\n".join(words), encoding="utf-8")
    tok = transformers.BertTokenizer(str(tmp_path / "vocab.txt"), do_lower_case=False)
    cfg = transformers.BertConfig(vocab_size=len(words), hidden_size=16, num_hidden_layers=1, num_attention_heads=2,
                                  intermediate_size=32, max_position_embeddings=32, num_labels=len(LABELS))
    torch.manual_seed(0)
    transformers.BertForSequenceClassification(cfg).save_pretrained(tmp_path)
    tok.save_pretrained(tmp_path)
    (tmp_path / "muril_meta.json").write_text(json.dumps(
        {"labels": LABELS, "temperature": 1.5, "threshold": 0.88, "margin": 0.12, "max_len": 16, "base_model": "tiny"}))
    return tmp_path


def test_muril_predict_returns_a_probability_per_label(tiny_muril):
    m = clf_mod.MurilClassifier(tiny_muril)
    p = m.predict("pothole on the road सड़क गड्ढा")
    assert set(p) == set(LABELS) and abs(sum(p.values()) - 1) < 1e-5 and all(0 <= v <= 1 for v in p.values())
    assert m.name == "muril" and m.predict("garbage") != p


def test_muril_gate_values_come_from_its_meta_file(tiny_muril):
    m = clf_mod.MurilClassifier(tiny_muril)
    cfg = load_routing_config(m)
    assert cfg.threshold == 0.88 and cfg.margin == 0.12


def test_auto_mode_picks_muril_when_folder_exists(tiny_muril, monkeypatch):
    monkeypatch.setattr(config, "MURIL_DIR", tiny_muril)
    monkeypatch.setattr(config, "TEXT_MODEL", "auto")
    clf_mod.get_classifier.cache_clear()
    try:
        assert clf_mod._muril_possible() and clf_mod.get_classifier().name == "muril"
        monkeypatch.setattr(config, "TEXT_MODEL", "tfidf")
        clf_mod.get_classifier.cache_clear()
        assert clf_mod.get_classifier().name == "tfidf-logreg"
    finally:
        clf_mod.get_classifier.cache_clear()


def test_auto_mode_survives_a_broken_muril_folder(tiny_muril, monkeypatch):
    (tiny_muril / "model.safetensors").unlink()
    monkeypatch.setattr(config, "MURIL_DIR", tiny_muril)
    monkeypatch.setattr(config, "TEXT_MODEL", "auto")
    clf_mod.get_classifier.cache_clear()
    try:
        assert clf_mod.get_classifier().name == "tfidf-logreg"          # falls back instead of taking the site down
        monkeypatch.setattr(config, "TEXT_MODEL", "muril")
        clf_mod.get_classifier.cache_clear()
        with pytest.raises(RuntimeError):
            clf_mod.get_classifier()                                       # but an explicit choice fails loudly
    finally:
        clf_mod.get_classifier.cache_clear()
