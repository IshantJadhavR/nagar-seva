"""
Fine-tune MobileNetV3-Large (pretrained on ImageNet) to classify complaint photos
into: Drainage, Garbage, Roads, Streetlight, Unclear.

Run from the ml folder, after build_image_dataset.py:
    python train_image_model.py                 # train + evaluate + save
    python train_image_model.py --predict some_photo.jpg

Steps (same safety idea as the text model):
  1. Phase 1: freeze the pretrained "eyes", train only the new last layer.
  2. Phase 2: unfreeze everything, fine-tune gently.
  3. Pick the epoch with the best validation macro-F1.
  4. Temperature scaling on the validation set so the confidence is honest.
  5. Report accuracy / precision / recall / F1, ECE, coverage vs accuracy
     on the untouched test set.
Outputs: models/image_mobilenetv3.pth, models/image_classes.json,
         reports/image_metrics.json
"""
import argparse
import copy
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.metrics import (classification_report, confusion_matrix, f1_score,
                             precision_recall_fscore_support)
from torch.utils.data import DataLoader
from torchvision import datasets, models, transforms

HERE = Path(__file__).resolve().parent
MEAN, STD = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
SIZE = 224


def seed_all(s=42):
    random.seed(s)
    np.random.seed(s)
    torch.manual_seed(s)
    torch.cuda.manual_seed_all(s)


def make_tfms():
    train = transforms.Compose([
        transforms.RandomResizedCrop(SIZE, scale=(0.6, 1.0)),
        transforms.RandomHorizontalFlip(),
        transforms.ColorJitter(0.25, 0.25, 0.2, 0.02),
        transforms.ToTensor(),
        transforms.Normalize(MEAN, STD),
    ])
    evalt = transforms.Compose([
        transforms.Resize(256),
        transforms.CenterCrop(SIZE),
        transforms.ToTensor(),
        transforms.Normalize(MEAN, STD),
    ])
    return train, evalt


def build_model(n_classes):
    m = models.mobilenet_v3_large(weights=models.MobileNet_V3_Large_Weights.DEFAULT)
    m.classifier[3] = nn.Linear(m.classifier[3].in_features, n_classes)
    return m


@torch.no_grad()
def get_logits(model, loader, device):
    model.eval()
    outs, labs = [], []
    for x, y in loader:
        outs.append(model(x.to(device)).cpu())
        labs.append(y)
    return torch.cat(outs), torch.cat(labs)


def run_epochs(model, loaders, device, params, epochs, lr, weights, tag, best):
    if epochs <= 0:
        return
    opt = torch.optim.AdamW(params, lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    loss_fn = nn.CrossEntropyLoss(weight=weights.to(device), label_smoothing=0.1)
    for ep in range(1, epochs + 1):
        model.train()
        t0, tot, n = time.time(), 0.0, 0
        for x, y in loaders["train"]:
            x, y = x.to(device), y.to(device)
            opt.zero_grad()
            loss = loss_fn(model(x), y)
            loss.backward()
            opt.step()
            tot += loss.item() * len(y)
            n += len(y)
        sched.step()
        lg, lb = get_logits(model, loaders["val"], device)
        pred = lg.argmax(1).numpy()
        f1 = f1_score(lb.numpy(), pred, average="macro")
        acc = (pred == lb.numpy()).mean()
        flag = ""
        if f1 > best["f1"]:
            best["f1"], best["state"] = f1, copy.deepcopy(model.state_dict())
            flag = "  <- best so far"
        print(f"[{tag}] epoch {ep}/{epochs}  loss {tot / n:.4f}  "
              f"val acc {acc:.3f}  val macro-F1 {f1:.3f}  "
              f"({time.time() - t0:.0f}s){flag}", flush=True)


def fit_temperature(logits, labels):
    """one number T so that softmax(logits / T) is calibrated (on validation)."""
    logT = torch.zeros(1, requires_grad=True)
    opt = torch.optim.LBFGS([logT], lr=0.1, max_iter=100)

    def closure():
        opt.zero_grad()
        loss = F.cross_entropy(logits / logT.exp(), labels)
        loss.backward()
        return loss
    opt.step(closure)
    return float(logT.exp().item())


def ece(probs, labels, bins=10):
    conf, pred = probs.max(1)
    correct = (pred == labels).float()
    edges = torch.linspace(0, 1, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            total += m.float().mean().item() * abs(
                correct[m].mean().item() - conf[m].mean().item())
    return total


def predict_one(path, model_dir):
    from PIL import Image
    meta = json.loads((model_dir / "image_classes.json").read_text())
    model = build_model(len(meta["classes"]))
    model.load_state_dict(torch.load(model_dir / "image_mobilenetv3.pth",
                                     map_location="cpu"))
    model.eval()
    _, evalt = make_tfms()
    x = evalt(Image.open(path).convert("RGB")).unsqueeze(0)
    with torch.no_grad():
        p = F.softmax(model(x) / meta["temperature"], dim=1)[0]
    order = p.argsort(descending=True)
    for i in order:
        print(f"{meta['classes'][i]:<12} {p[i].item():.3f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(HERE / "data_images" / "final"))
    ap.add_argument("--models-dir", default=str(HERE / "models"))
    ap.add_argument("--reports-dir", default=str(HERE / "reports"))
    ap.add_argument("--epochs-head", type=int, default=3)
    ap.add_argument("--epochs-ft", type=int, default=8)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--predict", default=None)
    a = ap.parse_args()
    models_dir, reports_dir = Path(a.models_dir), Path(a.reports_dir)

    if a.predict:
        predict_one(a.predict, models_dir)
        return

    seed_all()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("device:", device, flush=True)
    ttf, etf = make_tfms()
    ds = {"train": datasets.ImageFolder(Path(a.data) / "train", ttf),
          "val": datasets.ImageFolder(Path(a.data) / "val", etf),
          "test": datasets.ImageFolder(Path(a.data) / "test", etf)}
    classes = ds["train"].classes
    assert classes == ds["val"].classes == ds["test"].classes, "class folders differ"
    print("classes:", classes)
    print({k: len(v) for k, v in ds.items()})
    loaders = {k: DataLoader(v, batch_size=a.batch, shuffle=(k == "train"),
                             num_workers=a.workers, pin_memory=device.type == "cuda")
               for k, v in ds.items()}

    counts = np.bincount([y for _, y in ds["train"].samples], minlength=len(classes))
    weights = torch.tensor(counts.sum() / (len(classes) * counts), dtype=torch.float32)
    print("class weights:", dict(zip(classes, weights.numpy().round(2))))

    model = build_model(len(classes)).to(device)
    best = {"f1": -1.0, "state": None}

    for p in model.features.parameters():
        p.requires_grad = False
    run_epochs(model, loaders, device, model.classifier.parameters(),
               a.epochs_head, 1e-3, weights, "head", best)
    for p in model.parameters():
        p.requires_grad = True
    run_epochs(model, loaders, device, model.parameters(),
               a.epochs_ft, 1e-4, weights, "finetune", best)

    model.load_state_dict(best["state"])
    vl, vy = get_logits(model, loaders["val"], device)
    T = fit_temperature(vl, vy)
    print(f"\ntemperature (calibration): {T:.3f}")

    tl, ty = get_logits(model, loaders["test"], device)
    p_raw, p_cal = F.softmax(tl, 1), F.softmax(tl / T, 1)
    pred, y = p_cal.argmax(1).numpy(), ty.numpy()
    acc = float((pred == y).mean())
    P, R, F1, _ = precision_recall_fscore_support(y, pred, average="macro",
                                                  zero_division=0)
    rep = classification_report(y, pred, target_names=classes, output_dict=True,
                                zero_division=0)
    cm = confusion_matrix(y, pred).tolist()
    conf = p_cal.max(1).values.numpy()
    cov_acc = {}
    for th in (0.5, 0.6, 0.7, 0.8, 0.9):
        m = conf >= th
        cov_acc[str(th)] = {"coverage": float(m.mean()),
                            "accuracy": float((pred[m] == y[m]).mean()) if m.any() else None}
    metrics = {"test_images": int(len(y)), "accuracy": acc,
               "macro_precision": float(P), "macro_recall": float(R),
               "macro_f1": float(F1), "ece_before": ece(p_raw, ty),
               "ece_after": ece(p_cal, ty), "temperature": T,
               "per_class": {c: rep[c] for c in classes},
               "confusion_matrix": {"labels": classes, "rows_true_cols_pred": cm},
               "coverage_vs_accuracy": cov_acc, "best_val_macro_f1": best["f1"]}

    print(f"\nTEST  accuracy {acc:.3f}  macro P/R/F1 {P:.3f}/{R:.3f}/{F1:.3f}")
    print(f"ECE before {metrics['ece_before']:.3f} -> after {metrics['ece_after']:.3f}")
    print(classification_report(y, pred, target_names=classes, zero_division=0))
    print("confusion matrix (rows = true, cols = predicted):")
    print(classes)
    for row in cm:
        print(row)
    print("coverage vs accuracy:", cov_acc)

    models_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    torch.save(model.cpu().state_dict(), models_dir / "image_mobilenetv3.pth")
    (models_dir / "image_classes.json").write_text(json.dumps(
        {"classes": classes, "temperature": T, "img_size": SIZE}, indent=1))
    (reports_dir / "image_metrics.json").write_text(json.dumps(metrics, indent=1))
    print("\nSaved model + metrics.")


if __name__ == "__main__":
    sys.exit(main())
