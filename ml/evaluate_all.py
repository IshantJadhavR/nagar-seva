"""Full evaluation of the text models: accuracy, precision, recall, F1 (macro and per class) and confusion matrices.

    python ml/evaluate_all.py                 # MuRIL (needs torch + transformers) and the TF-IDF baseline
    python ml/evaluate_all.py --skip-muril    # only the TF-IDF baseline

It uses exactly the same data split and the same TF-IDF recipe as ml/train_muril.py, so the numbers match
ml/reports/muril_vs_tfidf.json. Results are written to ml/reports/evaluation/:
    EVALUATION_RESULTS.md   all tables in one readable file
    results.json            every number
    <model>_<test>_cm.png   confusion matrix pictures
    <model>_<test>_per_class.csv
The photo model (MobileNetV3) numbers are read from ml/reports/image_metrics.json.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ml"))
import train_muril as tm                                   # noqa: E402  (same split, same labels)

LABELS, L2I, SEED = tm.LABELS, tm.L2I, tm.SEED
OUT = ROOT / "ml" / "reports" / "evaluation"
GATE_THRESHOLD, GATE_MARGIN = 0.85, 0.10                   # the values the running app uses
SHORT = {"Drainage": "Drain", "Encroachment": "Encroach", "Garbage": "Garbage", "Other": "Other",
         "Public Health": "PubHealth", "Roads": "Roads", "Streetlight": "Light", "Water Supply": "Water"}


def muril_probs(df, model_dir, batch=32):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    meta = json.loads((model_dir / "muril_meta.json").read_text())
    assert meta["labels"] == LABELS
    tok = AutoTokenizer.from_pretrained(str(model_dir))
    model = AutoModelForSequenceClassification.from_pretrained(str(model_dir)).eval()
    temp, max_len = float(meta.get("temperature", 1.0)), int(meta.get("max_len", 96))
    texts, out = df.text.tolist(), []
    with torch.no_grad():
        for i in range(0, len(texts), batch):
            enc = tok([t.strip() for t in texts[i:i + batch]], truncation=True, max_length=max_len,
                      padding=True, return_tensors="pt")
            out.append(torch.softmax(model(**enc).logits.float() / temp, dim=-1).numpy())
    return np.vstack(out)


def tfidf_model(train):
    m = make_pipeline(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=2),
        CalibratedClassifierCV(LogisticRegression(max_iter=2000, class_weight="balanced", C=5), method="sigmoid", cv=5))
    m.fit(train.text.str.lower(), train.category.map(L2I))
    return m


def summarize(probs, df):
    y = df.category.map(L2I).values
    pred = probs.argmax(1)
    p, r, f, s = precision_recall_fscore_support(y, pred, labels=range(len(LABELS)), zero_division=0)
    mp, mr, mf, _ = precision_recall_fscore_support(y, pred, average="macro", zero_division=0)
    wp, wr, wf, _ = precision_recall_fscore_support(y, pred, average="weighted", zero_division=0)
    top2 = np.sort(probs, axis=1)[:, -2:]
    routed = (top2[:, 1] >= GATE_THRESHOLD) & (top2[:, 1] - top2[:, 0] >= GATE_MARGIN) & (pred != tm.OTHER)
    cm = confusion_matrix(y, pred, labels=range(len(LABELS)))
    return {
        "n": int(len(y)), "accuracy": float((pred == y).mean()),
        "macro": {"precision": mp, "recall": mr, "f1": mf}, "weighted": {"precision": wp, "recall": wr, "f1": wf},
        "per_class": {l: {"precision": float(p[i]), "recall": float(r[i]), "f1": float(f[i]), "support": int(s[i])}
                      for i, l in enumerate(LABELS)},
        "confusion_matrix": cm.tolist(),
        "gate": {"threshold": GATE_THRESHOLD, "margin": GATE_MARGIN, "auto_routed_share": float(routed.mean()),
                 "auto_routed_accuracy": float((pred[routed] == y[routed]).mean()) if routed.any() else None,
                 "sent_to_human_share": float(1 - routed.mean())},
        "accuracy_by_language": {l: float((pred[(df.language == l).values] == y[(df.language == l).values]).mean())
                                 for l in sorted(df.language.unique())},
    }


def draw_cm(cm, title, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cm = np.array(cm)
    norm = cm / np.maximum(cm.sum(1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=(8.2, 7))
    ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
    names = [SHORT.get(l, l) for l in LABELS] if len(cm) == len(LABELS) else [str(i) for i in range(len(cm))]
    ax.set_xticks(range(len(names)), names, rotation=40, ha="right")
    ax.set_yticks(range(len(names)), names)
    ax.set_xlabel("Predicted"); ax.set_ylabel("True"); ax.set_title(title)
    for i in range(len(cm)):
        for j in range(len(cm)):
            ax.text(j, i, int(cm[i, j]), ha="center", va="center", color="white" if norm[i, j] > 0.5 else "black", fontsize=10)
    fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)


def md_table(rows, head):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(str, r)) + " |" for r in rows])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-muril", action="store_true")
    ap.add_argument("--muril-dir", default=str(ROOT / "ml" / "models" / "muril"))
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    train, val, tests = tm.load_data(ROOT / "ml" / "data")
    results = {}

    t0 = time.time()
    tf = tfidf_model(train)
    results["tfidf"] = {k: summarize(tf.predict_proba(v.text.str.lower()), v) for k, v in tests.items()}
    print(f"TF-IDF done in {time.time() - t0:.0f}s")
    if not a.skip_muril:
        results["muril"] = {}
        for k, v in tests.items():
            t0 = time.time()
            results["muril"][k] = summarize(muril_probs(v, Path(a.muril_dir)), v)
            print(f"MuRIL {k}: n={len(v)} acc={results['muril'][k]['accuracy']:.4f} ({time.time() - t0:.0f}s)")

    md = ["# Evaluation results (generated by ml/evaluate_all.py)\n"]
    for model, per_test in results.items():
        title = "MuRIL (fine-tuned)" if model == "muril" else "TF-IDF + Logistic Regression (baseline)"
        md.append(f"\n## {title}\n")
        md.append(md_table([[k, r["n"], f"{r['accuracy']:.4f}", f"{r['macro']['precision']:.4f}", f"{r['macro']['recall']:.4f}",
                             f"{r['macro']['f1']:.4f}", f"{r['weighted']['f1']:.4f}"] for k, r in per_test.items()],
                            ["Test set", "n", "Accuracy", "Macro precision", "Macro recall", "Macro F1", "Weighted F1"]))
        for k, r in per_test.items():
            md.append(f"\n### {title}: {k}\n")
            md.append(md_table([[l, f"{v['precision']:.3f}", f"{v['recall']:.3f}", f"{v['f1']:.3f}", v["support"]]
                                for l, v in r["per_class"].items()], ["Class", "Precision", "Recall", "F1", "Support"]))
            md.append("\nConfusion matrix (rows = true class, columns = predicted class):\n")
            md.append(md_table([[LABELS[i]] + row for i, row in enumerate(r["confusion_matrix"])], ["True \\ Pred"] + [SHORT[l] for l in LABELS]))
            g = r["gate"]
            md.append(f"\nConfidence gate (>= {g['threshold']} and margin >= {g['margin']}): auto-routed {g['auto_routed_share']:.1%}, "
                      f"accuracy of auto-routed {('%.1f%%' % (100 * g['auto_routed_accuracy'])) if g['auto_routed_accuracy'] is not None else '-'}, "
                      f"sent to a human {g['sent_to_human_share']:.1%}. Accuracy by language: "
                      + ", ".join(f"{l} {v:.1%}" for l, v in r["accuracy_by_language"].items()) + "\n")
            slug = f"{model}_{k.split(' ')[0]}"
            draw_cm(r["confusion_matrix"], f"{title}: {k}", OUT / f"{slug}_cm.png")
            pd.DataFrame(r["per_class"]).T.to_csv(OUT / f"{slug}_per_class.csv")

    img = ROOT / "ml" / "reports" / "image_metrics.json"
    if img.exists():
        im = json.loads(img.read_text())
        md.append("\n## MobileNetV3-Large (photo model), saved results\n")
        md.append(f"Test photos: {im['test_images']}. Accuracy {im['accuracy']:.4f}, macro precision {im['macro_precision']:.4f}, "
                  f"macro recall {im['macro_recall']:.4f}, macro F1 {im['macro_f1']:.4f}.\n")
        md.append(md_table([[c, f"{v['precision']:.3f}", f"{v['recall']:.3f}", f"{v['f1-score']:.3f}", int(v["support"])] for c, v in im["per_class"].items()],
                           ["Class", "Precision", "Recall", "F1", "Support"]))
        cmi = im["confusion_matrix"]
        md.append("\nConfusion matrix (rows = true, columns = predicted):\n")
        md.append(md_table([[cmi["labels"][i]] + row for i, row in enumerate(cmi["rows_true_cols_pred"])], ["True \\ Pred"] + cmi["labels"]))
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        cm = np.array(cmi["rows_true_cols_pred"]); norm = cm / cm.sum(1, keepdims=True)
        fig, ax = plt.subplots(figsize=(6.6, 5.6)); ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
        ax.set_xticks(range(5), cmi["labels"], rotation=30, ha="right"); ax.set_yticks(range(5), cmi["labels"])
        ax.set_xlabel("Predicted"); ax.set_ylabel("True"); ax.set_title("MobileNetV3: photo test set")
        for i in range(5):
            for j in range(5):
                ax.text(j, i, int(cm[i, j]), ha="center", va="center", color="white" if norm[i, j] > 0.5 else "black")
        fig.tight_layout(); fig.savefig(OUT / "photo_mobilenetv3_cm.png", dpi=150); plt.close(fig)

    (OUT / "results.json").write_text(json.dumps(results, indent=1))
    (OUT / "EVALUATION_RESULTS.md").write_text("\n".join(md), encoding="utf-8")
    print("Written to", OUT)


if __name__ == "__main__":
    main()
