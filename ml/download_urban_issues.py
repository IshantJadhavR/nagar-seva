from datasets import load_dataset
from pathlib import Path

ds = load_dataset("Programmer-RD-AI/road-issues-detection-dataset")
print(ds)                       # shows the splits and sizes
split = list(ds.keys())[0]
print(ds[split].features)       # shows the column names and class names

feat = ds[split].features
img_col = [c for c, f in feat.items() if f.__class__.__name__ == "Image"][0]
lab_col = [c for c, f in feat.items() if f.__class__.__name__ == "ClassLabel"][0]
names = feat[lab_col].names
print("Classes:", names)

out = Path("data_images/urban_issues")
for sp in ds.keys():
    for i, row in enumerate(ds[sp]):
        cls = names[row[lab_col]].replace("/", "-").replace(" ", "_")
        d = out / sp / cls
        d.mkdir(parents=True, exist_ok=True)
        row[img_col].convert("RGB").save(d / f"{sp}_{i:05d}.jpg")
print("Done. Saved to", out.resolve())