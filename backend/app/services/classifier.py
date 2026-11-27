"""Loads the text model once and returns category probabilities.

Two interchangeable models behind the same `predict(text) -> {category: probability}`:
  * MurilClassifier  - fine-tuned google/muril-base-cased (English, Hindi, Marathi), temperature-scaled.
  * TfidfClassifier  - character TF-IDF + calibrated Logistic Regression (small, no GPU libraries needed).

TEXT_MODEL=auto (default) uses MuRIL when its folder exists and torch + transformers import, otherwise TF-IDF.
Each classifier carries `.name` and `.routing` (threshold, margin) saved next to the model it belongs to.
"""
import json
import logging
import re
from functools import lru_cache
from .. import config

log = logging.getLogger("nagarseva.classifier")
_DEV = re.compile(r"[ऀ-ॿ]")
# words that are Marathi and not Hindi (Hindi writes नहीं / में / से / है)
_MARATHI = re.compile(r"आहे|आहेत|नाही|आमच्या|आमचा|आमची|माझ्या|तुमच्या|मध्ये|पासून|झाला|झाली|झाले|करावी|कृपया करा|नाहीत")


def detect_language(text: str) -> str:
    """Script first (Devanagari vs Latin); inside Devanagari, a few Marathi-only words separate Marathi from Hindi."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "English"
    dev = sum(1 for c in letters if _DEV.match(c))
    if dev / len(letters) <= 0.5:
        return "English"
    return "Marathi" if _MARATHI.search(text) else "Hindi"


class TfidfClassifier:
    name = "tfidf-logreg"

    def __init__(self, model_dir=None):
        import joblib
        model_dir = model_dir or config.MODEL_DIR
        path = model_dir / "model.joblib"
        if not path.exists():
            raise RuntimeError(f"Model not found at {path}. Train it first:  python ml/src/train_baseline.py")
        self.model = joblib.load(path)
        cfg_path = model_dir / "routing_config.json"
        self.cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
        self.routing = {k: self.cfg[k] for k in ("threshold", "margin", "secondary_min") if k in self.cfg}

    def predict(self, text: str) -> dict:
        proba = self.model.predict_proba([text.strip()])[0]
        return {str(c): float(p) for c, p in zip(self.model.classes_, proba)}


Classifier = TfidfClassifier            # old name, kept for code that imported it


class MurilClassifier:
    name = "muril"

    def __init__(self, model_dir=None):
        model_dir = model_dir or config.MURIL_DIR
        import torch                                           # heavy imports only when MuRIL is really used
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        meta_path = model_dir / "muril_meta.json"
        if not meta_path.exists():
            raise RuntimeError(f"MuRIL model not found at {model_dir}. Train it first:  python ml/train_muril.py")
        self._torch = torch
        meta = json.loads(meta_path.read_text())
        self.labels = meta["labels"]
        self.temperature = float(meta.get("temperature", 1.0))
        self.max_len = int(meta.get("max_len", 96))
        self.routing = {"threshold": float(meta.get("threshold", 0.64)), "margin": float(meta.get("margin", 0.10))}
        self.tok = AutoTokenizer.from_pretrained(str(model_dir))
        self.model = AutoModelForSequenceClassification.from_pretrained(str(model_dir)).eval()
        self.cfg = meta

    def predict(self, text: str) -> dict:
        torch = self._torch
        enc = self.tok(text.strip(), truncation=True, max_length=self.max_len, return_tensors="pt")
        with torch.no_grad():
            logits = self.model(**enc).logits[0].float()
        p = torch.softmax(logits / self.temperature, dim=-1).tolist()
        return {lab: float(v) for lab, v in zip(self.labels, p)}


def _muril_possible() -> bool:
    if not (config.MURIL_DIR / "muril_meta.json").exists():
        return False
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        return True
    except ImportError:
        return False


@lru_cache(maxsize=1)
def get_classifier():
    mode = config.TEXT_MODEL
    if mode == "muril" or (mode == "auto" and _muril_possible()):
        try:
            clf = MurilClassifier()
            log.info("text model: MuRIL")
            return clf
        except Exception as e:                                 # auto mode must never leave the site without a model
            if mode == "muril":
                raise RuntimeError(f"MuRIL could not be loaded: {e}")
            log.warning("MuRIL failed to load (%s); using TF-IDF instead", e)
    clf = TfidfClassifier()
    log.info("text model: TF-IDF + Logistic Regression")
    return clf
