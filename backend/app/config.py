import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # project root
try:                                                # optional: read settings from a .env file in the project root
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass
MODEL_DIR = Path(os.getenv("MODEL_DIR", ROOT / "ml" / "models"))
# Default = SQLite file (zero setup). For PostgreSQL set e.g.
#   DATABASE_URL=postgresql+psycopg2://user:pass@localhost:5432/complaints
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'backend' / 'complaints.db'}")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")   # set a real one in .env for deployment
TOKEN_MINUTES = int(os.getenv("TOKEN_MINUTES", "480"))
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", ROOT / "backend" / "uploads"))
MAX_UPLOAD_BYTES = 10 * 1024 * 1024        # phone photos are often 3-8 MB
ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")

# ---- text model: "auto" = fine-tuned MuRIL if its folder exists and torch/transformers are installed, else TF-IDF
TEXT_MODEL = os.getenv("TEXT_MODEL", "auto").lower()                # auto | muril | tfidf
MURIL_DIR = Path(os.getenv("MURIL_DIR", MODEL_DIR / "muril"))
# optional overrides of the routing gate (otherwise the values saved next to the trained model are used)
ROUTE_THRESHOLD = os.getenv("ROUTE_THRESHOLD")
ROUTE_MARGIN = os.getenv("ROUTE_MARGIN")

# ---- photo model (MobileNetV3). Optional: without torch or the .pth file the photo is stored but not analysed.
IMAGE_MODEL = os.getenv("IMAGE_MODEL", "auto").lower()               # auto | off
IMAGE_MIN_CONF = float(os.getenv("IMAGE_MIN_CONF", "0.60"))          # below this the photo gives no signal

# ---- priority: ONLY "is the pin within this many metres of a public place?"
PUBLIC_PLACE_RADIUS_M = int(os.getenv("PUBLIC_PLACE_RADIUS_M", "200"))
