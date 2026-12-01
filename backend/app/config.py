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


# ---- first-run accounts. For a public deployment set these (and SEED_DEMO_CITIZEN=0) BEFORE the first start.
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@example.com").strip().lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@123")
OFFICER_PASSWORD = os.getenv("OFFICER_PASSWORD", "Officer@123")
SEED_DEMO_CITIZEN = os.getenv("SEED_DEMO_CITIZEN", "1") == "1"

# ---- deadlines / escalation: a complaint nobody has acted on for this long is reported to the admin
ACT_DAYS = float(os.getenv("ACT_DAYS", "3"))                 # in_review / assigned / reopened: nobody has moved it
ACT_DAYS_HIGH = float(os.getenv("ACT_DAYS_HIGH", "1"))       # same, but for urgent or high-priority complaints
WORK_DAYS = float(os.getenv("WORK_DAYS", "7"))               # in_progress for longer than this is also overdue
BACKGROUND_JOBS = os.getenv("BACKGROUND_JOBS", "1") == "1"   # hourly escalation scan + notification sender
ESCALATION_CHECK_MINUTES = int(os.getenv("ESCALATION_CHECK_MINUTES", "60"))
NOTIFY_POLL_SECONDS = int(os.getenv("NOTIFY_POLL_SECONDS", "30"))

# ---- fake complaints: strike 1 = warning, strike VERIFY = account under verification, strike BLOCK = blocked
FAKE_STRIKES_VERIFY = int(os.getenv("FAKE_STRIKES_VERIFY", "2"))
FAKE_STRIKES_BLOCK = int(os.getenv("FAKE_STRIKES_BLOCK", "3"))

# ---- notifications. Email is free through any SMTP server (for example a Gmail app password).
# With nothing configured the message is only written to the server log and shown in the admin "outbox".
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "") or SMTP_USER
# SMS: "" = log only | "twilio" | "webhook" (POST {"to","message"} to SMS_WEBHOOK_URL: works with most Indian SMS gateways)
SMS_PROVIDER = os.getenv("SMS_PROVIDER", "").lower()
TWILIO_SID = os.getenv("TWILIO_SID", "")
TWILIO_TOKEN = os.getenv("TWILIO_TOKEN", "")
TWILIO_FROM = os.getenv("TWILIO_FROM", "")
SMS_WEBHOOK_URL = os.getenv("SMS_WEBHOOK_URL", "")
SMS_WEBHOOK_TOKEN = os.getenv("SMS_WEBHOOK_TOKEN", "")
PUBLIC_URL = os.getenv("PUBLIC_URL", "")                    # shown at the end of messages, e.g. https://nagar-seva.example
SERVE_FRONTEND = os.getenv("SERVE_FRONTEND", "1") == "1"    # serve frontend/dist from the same server when it has been built
