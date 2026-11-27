"""
Build the final image dataset for the Nagar Seva photo classifier.

Run from the ml folder (needs: pip install pillow imagehash numpy):
    python build_image_dataset.py

What it does
  1. Picks images from the downloaded datasets (data_images/...) and maps them
     to 5 classes: Roads, Garbage, Streetlight, Drainage, Unclear.
  2. Removes near-duplicate photos (also flipped copies) inside each class,
     so copies of one photo can never land in both train and test.
  3. Caps big classes, splits 70/15/15 (train/val/test), resizes to <=512 px.
  4. Writes data_images/final/<split>/<class>/*.jpg and manifest.csv
     (file, class, split, source) so every image can be traced and cited.

"Unclear" means: no complaint is visible. Each problem class gets a matching
"no problem" group from the SAME dataset (so the model learns the problem,
not the camera): pothole/no, garbage/no, working streetlights, normal flood
scenes.
"""
import csv
import os
import random
import shutil
import sys
from pathlib import Path

import imagehash
import numpy as np
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("IMG_ROOT", HERE / "data_images"))
OUT = ROOT / "final"
SEED = 42
CAP = int(os.environ.get("CAP", 700))          # max images per class
HASH_LIMIT = 6                                  # <= this = "same photo"
EXT = {".jpg", ".jpeg", ".png"}
CLASSES = ["Roads", "Garbage", "Streetlight", "Drainage", "Unclear"]

QR = ROOT / "qr4change" / "Urban Civic Issues Image Dataset Potholes and Garb"
SL = ROOT / "streetlight_chennai" / "Street-Light-Dataset-main" / "Raw Dataset"
DR = ROOT / "drain_overflow"
FL = ROOT / "flood10k" / "images" / "Flood10k"
DRAIN_PROBLEM_IDS = {1, 3, 4, 5}   # overflow-repair, open drain (x2), open manhole
# ids 0 (closed manhole) and 2 (fake manhole) are NOT problems -> skipped

rng = random.Random(SEED)


def images(folder):
    folder = Path(folder)
    if not folder.exists():
        print("  [warn] missing folder:", folder)
        return []
    out = []
    for p in sorted(folder.rglob("*")):
        if (p.suffix.lower() in EXT and not p.name.startswith(".")
                and "__MACOSX" not in p.parts):
            out.append(p)
    return out


def take(files, n, over=1.3):
    """random sample of about n (a bit more, because dedupe will drop some)."""
    files = list(files)
    rng.shuffle(files)
    return files[: int(n * over)]


def drain_problem_images():
    found = []
    for split in ("train", "valid", "test"):
        img_dir, lab_dir = DR / split / "images", DR / split / "labels"
        for p in images(img_dir):
            lab = lab_dir / (p.stem + ".txt")
            if not lab.exists():
                continue
            ids = set()
            for line in lab.read_text().splitlines():
                if line.strip():
                    try:
                        ids.add(int(float(line.split()[0])))
                    except ValueError:
                        pass
            if ids & DRAIN_PROBLEM_IDS:
                found.append(p)
    return found


def phash_int(img):
    return int(str(imagehash.phash(img)), 16)


def popcount(x):
    return np.unpackbits(x.view(np.uint8).reshape(-1, 8), axis=1).sum(1)


def load_small(path):
    im = Image.open(path)
    try:
        im.draft("RGB", (1024, 1024))      # fast JPEG decode
    except Exception:
        pass
    im = ImageOps.exif_transpose(im).convert("RGB")
    return im


def dedupe(cands, cap):
    """cands: list of (path, source). Keep one of each near-duplicate group."""
    H, HF, ok = [], [], []
    for path, source in cands:
        try:
            im = load_small(path)
            H.append(phash_int(im))
            HF.append(phash_int(ImageOps.mirror(im)))
            ok.append((path, source))
        except Exception as e:
            print("  [skip unreadable]", path.name, e)
    if not ok:
        return []
    H = np.array(H, dtype=np.uint64)
    HF = np.array(HF, dtype=np.uint64)
    keep = np.ones(len(ok), dtype=bool)
    for i in range(len(ok)):
        if not keep[i]:
            continue
        d1 = popcount(H[i + 1:] ^ H[i])
        d2 = popcount(HF[i + 1:] ^ H[i])
        keep[i + 1:][np.minimum(d1, d2) <= HASH_LIMIT] = False
    kept = [x for x, k in zip(ok, keep) if k]
    return kept[:cap]


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    smoke = os.environ.get("SMOKE")

    print("Collecting candidates ...")
    cands = {c: [] for c in CLASSES}

    for p in take(images(QR / "pothole" / "yes"), CAP):
        cands["Roads"].append((p, "qr4change_pothole"))
    for p in take(images(QR / "garbage" / "yes"), CAP):
        cands["Garbage"].append((p, "qr4change_garbage"))
    for p in images(SL / "Not Working"):
        cands["Streetlight"].append((p, "streetlight_chennai_notworking"))
    for p in drain_problem_images():
        cands["Drainage"].append((p, "drain_overflow"))
    for p in take(images(FL / "flooded"), 100):
        cands["Drainage"].append((p, "flood10k_flooded"))
    # matching "no problem" groups from the same datasets
    for p in take(images(QR / "pothole" / "no"), 250):
        cands["Unclear"].append((p, "qr4change_pothole_no"))
    for p in take(images(QR / "garbage" / "no"), 250):
        cands["Unclear"].append((p, "qr4change_garbage_no"))
    for p in take(images(SL / "Working"), 150):
        cands["Unclear"].append((p, "streetlight_chennai_working"))
    for p in take(images(FL / "normal"), 100):
        cands["Unclear"].append((p, "flood10k_normal"))

    rows = []
    summary = {}
    for cls in CLASSES:
        c = cands[cls]
        if smoke:
            c = c[: int(smoke)]
        rng.shuffle(c)
        print(f"{cls}: {len(c)} candidates -> removing duplicates ...")
        kept = dedupe(c, CAP)
        n = len(kept)
        n_tr, n_va = int(n * 0.70), int(n * 0.15)
        splits = (["train"] * n_tr + ["val"] * n_va
                  + ["test"] * (n - n_tr - n_va))
        summary[cls] = (len(c), n, n_tr, n_va, n - n_tr - n_va)
        for (path, source), split in zip(kept, splits):
            dest_dir = OUT / split / cls
            dest_dir.mkdir(parents=True, exist_ok=True)
            name = f"{source}__{path.stem}.jpg"
            im = load_small(path)
            im.thumbnail((512, 512))
            im.save(dest_dir / name, quality=90)
            rows.append([f"{split}/{cls}/{name}", cls, split, source,
                         str(path.relative_to(ROOT))])

    with open(OUT / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file", "class", "split", "source", "original_path"])
        w.writerows(rows)

    print("\nclass          candidates  kept  train  val  test")
    for cls, (a, b, t, v, s) in summary.items():
        print(f"{cls:<14} {a:>9} {b:>6} {t:>6} {v:>4} {s:>5}")
    print("\nDone. Output:", OUT)
    print("Next: python train_image_model.py")


if __name__ == "__main__":
    sys.exit(main())
