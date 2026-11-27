"""
Coverage-vs-accuracy curve for the fine-tuned MuRIL model (no retraining).

Run from the ml folder, after train_muril.py:
    python muril_gate_curve.py

It reloads models/muril, re-computes calibrated probabilities on the validation
set and the three test sets, and prints, for each confidence threshold, how many
complaints would be routed automatically (coverage) and how accurate those are.
Use it to choose the routing threshold with open eyes, and as a figure for the paper.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from train_muril import L2I, LABELS, ece, load_data

HERE = Path(__file__).resolve().parent
OTHER = L2I["Other"]


def mask(probs, tau, margin):
    s = np.sort(probs, 1)
    return (s[:, -1] >= tau) & (s[:, -1] - s[:, -2] >= margin) & (probs.argmax(1) != OTHER)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--margin", type=float, default=0.10)
    ap.add_argument("--data-dir", default=str(HERE / "data"))
    ap.add_argument("--model-dir", default=str(HERE / "models" / "muril"))
    ap.add_argument("--reports-dir", default=str(HERE / "reports"))
    a = ap.parse_args()

    _, val, tests = load_data(a.data_dir)
    tok = AutoTokenizer.from_pretrained(a.model_dir)
    model = AutoModelForSequenceClassification.from_pretrained(a.model_dir).eval()
    meta = json.loads((Path(a.model_dir) / "muril_meta.json").read_text())
    max_len = meta.get("max_len", 96)

    @torch.no_grad()
    def logits(df):
        out = []
        for i in range(0, len(df), 64):
            b = tok(list(df.text.iloc[i:i + 64]), truncation=True, max_length=max_len,
                    padding=True, return_tensors="pt")
            out.append(model(**b).logits.float())
        return torch.cat(out)

    sets = {"validation": val, **tests}
    L = {k: logits(v) for k, v in sets.items()}
    yv = torch.tensor(val.category.map(L2I).values)
    logT = torch.zeros(1, requires_grad=True)
    opt = torch.optim.LBFGS([logT], lr=0.1, max_iter=100)

    def closure():
        opt.zero_grad()
        loss = F.cross_entropy(L["validation"] / logT.exp(), yv)
        loss.backward()
        return loss
    opt.step(closure)
    T = float(logT.exp().item())
    print(f"temperature fitted on validation: {T:.3f}  (margin {a.margin})")

    taus = [0.40, 0.50, 0.60, 0.70, 0.80, 0.85, 0.90, 0.95]
    result = {}
    for name, df in sets.items():
        p = F.softmax(L[name] / T, 1).numpy()
        y = df.category.map(L2I).values
        pred = p.argmax(1)
        print(f"\n== {name}  (n={len(df)}, overall accuracy {(pred == y).mean():.3f}, ECE {ece(p, y):.3f})")
        print("  threshold  coverage  routed-accuracy")
        rows = []
        for t in taus:
            m = mask(p, t, a.margin)
            acc = float((pred[m] == y[m]).mean()) if m.any() else None
            rows.append({"tau": t, "coverage": float(m.mean()), "accuracy": acc})
            print(f"  {t:>9.2f}  {m.mean():>8.3f}  {'-' if acc is None else format(acc, '.3f'):>15}")
        result[name] = rows
    rd = Path(a.reports_dir)
    rd.mkdir(parents=True, exist_ok=True)
    (rd / "muril_gate_curve.json").write_text(json.dumps(
        {"temperature": T, "margin": a.margin, "curves": result}, indent=1))
    print("\nsaved", rd / "muril_gate_curve.json")


if __name__ == "__main__":
    sys.exit(main())
