"""Photo model: fine-tuned MobileNetV3-Large -> Drainage / Garbage / Roads / Streetlight / Unclear.

Optional by design. If torch/torchvision or the trained files are missing, `get_image_classifier()` returns None and the
complaint flow works exactly as before, only without the photo check. The model never decides a route; fusion.py
only uses it as evidence next to the text.
"""
import io
import json
import logging
from functools import lru_cache
from typing import Optional

from .. import config

log = logging.getLogger("nagarseva.image")
MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)


class ImageClassifier:
    name = "mobilenetv3-large"

    def __init__(self, model_dir=config.MODEL_DIR):
        import torch
        from torchvision import models, transforms
        meta = json.loads((model_dir / "image_classes.json").read_text())
        self.classes = meta["classes"]
        self.temperature = float(meta.get("temperature", 1.0))
        size = int(meta.get("img_size", 224))
        net = models.mobilenet_v3_large(weights=None)                 # architecture only; our weights are loaded below
        net.classifier[3] = torch.nn.Linear(net.classifier[3].in_features, len(self.classes))
        net.load_state_dict(torch.load(model_dir / "image_mobilenetv3.pth", map_location="cpu"))
        self.net = net.eval()
        self._torch = torch
        self.tfm = transforms.Compose([transforms.Resize(256), transforms.CenterCrop(size),
                                       transforms.ToTensor(), transforms.Normalize(MEAN, STD)])

    def predict(self, data: bytes) -> Optional[dict]:
        """{"label", "confidence", "probs"} for the image bytes, or None if the file is not a readable image.
        The probabilities are the average of the photo and its mirror image (cheap and steadier)."""
        from PIL import Image, ImageOps
        try:
            im = Image.open(io.BytesIO(data))
            try:
                im.draft("RGB", (1024, 1024))                          # fast JPEG decode for big phone photos
            except Exception:
                pass
            img = ImageOps.exif_transpose(im).convert("RGB")
        except Exception:
            return None
        torch = self._torch
        x = torch.stack([self.tfm(img), self.tfm(ImageOps.mirror(img))])
        with torch.no_grad():
            p = torch.softmax(self.net(x) / self.temperature, dim=-1).mean(0).tolist()
        i = max(range(len(p)), key=p.__getitem__)
        return {"label": self.classes[i], "confidence": float(p[i]),
                "probs": {c: round(float(v), 4) for c, v in zip(self.classes, p)}}


@lru_cache(maxsize=1)
def get_image_classifier() -> Optional[ImageClassifier]:
    if config.IMAGE_MODEL == "off":
        return None
    d = config.MODEL_DIR
    if not ((d / "image_mobilenetv3.pth").exists() and (d / "image_classes.json").exists()):
        return None
    try:
        clf = ImageClassifier(d)
        log.info("photo model loaded")
        return clf
    except Exception as e:                                           # no torch, bad file ...: carry on without photos
        log.warning("photo model not available (%s)", e)
        return None
