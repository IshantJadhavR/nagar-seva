"""
Fine-tune MuRIL for complaint classification (English / Hindi / Marathi) and
compare it with the TF-IDF + Logistic Regression baseline on the SAME data.

Run from the ml folder:
    pip install transformers torch scikit-learn pandas
    python train_muril.py                 # TF-IDF baseline + MuRIL (needs internet once)
    python train_muril.py --tfidf-only    # only the baseline (fast, no GPU)

Data (ml/data):
    nagarseva_complaints_v2_all.csv       new English/Hindi/Marathi complaints
    complaints_train.csv, complaints_external_pool.csv   old training data
    complaints_test.csv, complaints_external_test.csv    old test sets (never trained on)
Split of the new file: 70% train / 15% validation / 15% test (stratified by
category and language). Validation is used to pick the best epoch, to fit the
calibration temperature, and to choose the routing threshold. The test sets
are only used for the final report.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_recall_fscore_support
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline

HERE = Path(__file__).resolve().parent
LABELS = ["Drainage", "Encroachment", "Garbage", "Other", "Public Health",
          "Roads", "Streetlight", "Water Supply"]
L2I = {l: i for i, l in enumerate(LABELS)}
OTHER = L2I["Other"]
MARGIN = 0.10
SEED = 42


# ---------------------------------------------------------------- data
def read(path):
    df = pd.read_csv(path, encoding="utf-8-sig")
    df = df[["text", "language", "category"]].dropna()
    df["text"] = df["text"].astype(str).str.strip()
    bad = set(df.category) - set(LABELS)
    assert not bad, f"unknown categories in {path}: {bad}"
    return df.reset_index(drop=True)


def norm(t):
    return re.sub(r"\W+", " ", t.lower()).strip()


def load_data(d):
    d = Path(d)
    v2 = read(d / "nagarseva_complaints_v2_all.csv")
    strat = v2.category + "|" + v2.language
    tr, rest = train_test_split(v2, test_size=0.30, stratify=strat, random_state=SEED)
    va, te = train_test_split(rest, test_size=0.50,
                              stratify=rest.category + "|" + rest.language,
                              random_state=SEED)
    old_train = read(d / "complaints_train.csv")
    pool = read(d / "complaints_external_pool.csv")
    tests = {"new_test (EN/HI/MR)": te,
             "old_template_test (EN/HI)": read(d / "complaints_test.csv"),
             "old_external_test (EN/HI)": read(d / "complaints_external_test.csv")}
    train = pd.concat([tr, old_train, pool], ignore_index=True)
    # never let a test sentence leak into training
    banned = {norm(t) for df in list(tests.values()) + [va] for t in df.text}
    keep = ~train.text.map(norm).isin(banned)
    print(f"removed {int((~keep).sum())} training rows that also appear in val/test")
    train = train[keep].reset_index(drop=True)
    print(f"train {len(train)}  val {len(va)}  tests " +
          ", ".join(f"{k}: {len(v)}" for k, v in tests.items()))
    return train, va.reset_index(drop=True), {k: v.reset_index(drop=True) for k, v in tests.items()}


# ---------------------------------------------------------------- metrics
def ece(probs, y, bins=10):
    conf, pred = probs.max(1), probs.argmax(1)
    ok = (pred == y).astype(float)
    edges = np.linspace(0, 1, bins + 1)
    tot = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            tot += m.mean() * abs(ok[m].mean() - conf[m].mean())
    return float(tot)


def gate_mask(probs, tau):
    s = np.sort(probs, 1)
    conf, margin = s[:, -1], s[:, -1] - s[:, -2]
    return (conf >= tau) & (margin >= MARGIN) & (probs.argmax(1) != OTHER)


def pick_tau(probs, y, target=0.90, min_cov=0.30):
    """smallest threshold whose auto-routed accuracy on VALIDATION >= target."""
    pred = probs.argmax(1)
    best_tau, best_acc = None, -1.0
    for tau in np.arange(0.40, 1.0, 0.01):
        m = gate_mask(probs, tau)
        if m.mean() < min_cov:
            continue
        acc = (pred[m] == y[m]).mean()
        if acc >= target:
            return round(float(tau), 2)
        if acc > best_acc:
            best_tau, best_acc = round(float(tau), 2), acc
    if best_tau is None:
        best_tau = 0.50
    print(f"  [note] {target:.0%} routed accuracy not reachable on validation "
          f"(best {best_acc:.1%}); using threshold {best_tau} instead")
    return best_tau


def evaluate(probs, df, tau):
    y = df.category.map(L2I).values
    pred = probs.argmax(1)
    P, R, F, _ = precision_recall_fscore_support(y, pred, average="macro", zero_division=0)
    m = gate_mask(probs, tau)
    out = {"n": int(len(y)), "accuracy": float((pred == y).mean()),
           "macro_precision": float(P), "macro_recall": float(R), "macro_f1": float(F),
           "ece": ece(probs, y), "tau": tau,
           "gate_coverage": float(m.mean()),
           "gate_accuracy": float((pred[m] == y[m]).mean()) if m.any() else None,
           "held_back_accuracy": float((pred[~m] == y[~m]).mean()) if (~m).any() else None,
           "accuracy_by_language": {l: float((pred[(df.language == l).values] == y[(df.language == l).values]).mean())
                                    for l in sorted(df.language.unique())}}
    return out


def report(name, results):
    print(f"\n=== {name}")
    print(f"{'test set':<28}{'n':>5}{'acc':>7}{'macroF1':>9}{'ECE':>7}{'cover':>7}{'routed acc':>12}")
    for k, r in results.items():
        ga = "-" if r["gate_accuracy"] is None else f"{r['gate_accuracy']:.3f}"
        print(f"{k:<28}{r['n']:>5}{r['accuracy']:>7.3f}{r['macro_f1']:>9.3f}"
              f"{r['ece']:>7.3f}{r['gate_coverage']:>7.3f}{ga:>12}")
        print("   by language:", {l: round(v, 3) for l, v in r["accuracy_by_language"].items()})


# ---------------------------------------------------------------- TF-IDF baseline
def run_tfidf(train, val, tests):
    t0 = time.time()
    model = make_pipeline(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=2),
        CalibratedClassifierCV(LogisticRegression(max_iter=2000, class_weight="balanced", C=5),
                               method="sigmoid", cv=5))
    model.fit(train.text.str.lower(), train.category.map(L2I))
    assert list(model.classes_) == list(range(len(LABELS)))
    prob = lambda df: model.predict_proba(df.text.str.lower())
    tau = pick_tau(prob(val), val.category.map(L2I).values)
    res = {k: evaluate(prob(v), v, tau) for k, v in tests.items()}
    report(f"TF-IDF + Logistic Regression (threshold {tau} chosen on validation, "
           f"{time.time() - t0:.0f}s)", res)
    return res


# ---------------------------------------------------------------- MuRIL
def run_muril(train, val, tests, a):
    import copy
    import torch
    import torch.nn.functional as F
    from transformers import (AutoModelForSequenceClassification, AutoTokenizer,
                              get_linear_schedule_with_warmup)
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("\ndevice:", device, "| model:", a.model)
    tok = AutoTokenizer.from_pretrained(a.model)
    model = AutoModelForSequenceClassification.from_pretrained(
        a.model, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)),
        label2id=L2I).to(device)

    def enc(texts):
        return tok(list(texts), truncation=True, max_length=a.max_len,
                   padding=True, return_tensors="pt")

    @torch.no_grad()
    def logits_for(df):
        model.eval()
        out = []
        for i in range(0, len(df), 64):
            b = enc(df.text.iloc[i:i + 64])
            out.append(model(**{k: v.to(device) for k, v in b.items()}).logits.float().cpu())
        return torch.cat(out)

    X = train.text.values
    y = torch.tensor(train.category.map(L2I).values)
    yv = val.category.map(L2I).values
    steps = (len(X) // a.batch + 1) * a.epochs
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01)
    sched = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)
    scaler = torch.cuda.amp.GradScaler(enabled=device.type == "cuda")
    best = {"f1": -1.0, "state": None}
    for ep in range(1, a.epochs + 1):
        model.train()
        perm = np.random.permutation(len(X))
        t0, tot = time.time(), 0.0
        for i in range(0, len(X), a.batch):
            idx = perm[i:i + a.batch]
            b = enc(X[idx])
            b = {k: v.to(device) for k, v in b.items()}
            opt.zero_grad()
            with torch.autocast(device_type=device.type, dtype=torch.float16,
                                enabled=device.type == "cuda"):
                loss = F.cross_entropy(model(**b).logits.float(), y[idx].to(device),
                                       label_smoothing=0.1)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(opt)
            scaler.update()
            sched.step()
            tot += loss.item() * len(idx)
        vp = logits_for(val).argmax(1).numpy()
        f1 = f1_score(yv, vp, average="macro")
        flag = ""
        if f1 > best["f1"]:
            best["f1"] = f1
            best["state"] = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            flag = "  <- best so far"
        print(f"epoch {ep}/{a.epochs}  loss {tot / len(X):.4f}  val acc {(vp == yv).mean():.3f}  "
              f"val macro-F1 {f1:.3f}  ({time.time() - t0:.0f}s){flag}", flush=True)

    model.load_state_dict(best["state"])
    vl = logits_for(val)
    logT = torch.zeros(1, requires_grad=True)
    lb = torch.optim.LBFGS([logT], lr=0.1, max_iter=100)

    def closure():
        lb.zero_grad()
        loss = F.cross_entropy(vl / logT.exp(), torch.tensor(yv))
        loss.backward()
        return loss
    lb.step(closure)
    T = float(logT.exp().item())
    prob = lambda df: F.softmax(logits_for(df) / T, 1).numpy()
    tau = pick_tau(prob(val), yv)
    res = {k: evaluate(prob(v), v, tau) for k, v in tests.items()}
    report(f"MuRIL fine-tuned (T={T:.2f}, threshold {tau} chosen on validation)", res)

    out = Path(a.models_dir) / "muril"
    out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(out)
    tok.save_pretrained(out)
    (out / "muril_meta.json").write_text(json.dumps(
        {"labels": LABELS, "temperature": T, "threshold": tau, "margin": MARGIN,
         "max_len": a.max_len, "base_model": a.model}, indent=1))
    print("saved model to", out)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(HERE / "data"))
    ap.add_argument("--models-dir", default=str(HERE / "models"))
    ap.add_argument("--reports-dir", default=str(HERE / "reports"))
    ap.add_argument("--model", default="google/muril-base-cased")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--max-len", type=int, default=96)
    ap.add_argument("--tfidf-only", action="store_true")
    a = ap.parse_args()

    train, val, tests = load_data(a.data_dir)
    print("train rows by language:", train.language.value_counts().to_dict())
    results = {"tfidf": run_tfidf(train, val, tests)}
    if not a.tfidf_only:
        results["muril"] = run_muril(train, val, tests, a)
    rd = Path(a.reports_dir)
    rd.mkdir(parents=True, exist_ok=True)
    (rd / "muril_vs_tfidf.json").write_text(json.dumps(results, indent=1))
    print("\nsaved", rd / "muril_vs_tfidf.json")


if __name__ == "__main__":
    sys.exit(main())
