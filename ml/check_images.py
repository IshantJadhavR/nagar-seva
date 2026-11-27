from pathlib import Path
from PIL import Image
import random

root = Path("data_images/urban_issues/train")
random.seed(1)
for cls in sorted(p for p in root.iterdir() if p.is_dir()):
    files = list(cls.glob("*.jpg"))
    print(f"{cls.name}: {len(files)} images")
    pick = random.sample(files, min(16, len(files)))
    sheet = Image.new("RGB", (4 * 200, 4 * 200), "white")
    for i, f in enumerate(pick):
        im = Image.open(f).convert("RGB").resize((200, 200))
        sheet.paste(im, ((i % 4) * 200, (i // 4) * 200))
    sheet.save(f"sample_{cls.name[:20].replace(' ', '_')}.jpg")
print("Sample pictures saved in the ml folder.")