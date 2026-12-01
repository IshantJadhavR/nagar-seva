import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from . import config
from .routers import admin, auth_router, complaints, geo_router, notifications, officer, public
from . import jobs
from .seed import seed


@asynccontextmanager
async def lifespan(app: FastAPI):
    if config.SECRET_KEY == "dev-secret-change-me":
        logging.getLogger("nagarseva").warning("SECRET_KEY is the default. Set a long random value in .env before real use.")
    seed()          # creates tables and demo data on first run (idempotent)
    task = asyncio.create_task(jobs.loop()) if config.BACKGROUND_JOBS else None     # email/SMS sender + hourly escalation
    yield
    if task:
        task.cancel()


config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
app = FastAPI(title="Multilingual Civic Complaint Triage", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(auth_router.router)
app.include_router(complaints.router)
app.include_router(officer.router)
app.include_router(admin.router)
app.include_router(public.router)
app.include_router(geo_router.router)
app.include_router(notifications.router)


@app.get("/health")
def health():
    return {"status": "ok"}


DIST = config.ROOT / "frontend" / "dist"
SERVE_SITE = config.SERVE_FRONTEND and (DIST / "index.html").exists()      # one URL for website + API after `npm run build`


@app.get("/", include_in_schema=False)
def root():
    return FileResponse(DIST / "index.html") if SERVE_SITE else RedirectResponse("/docs")


# Photos are served by their random (uuid) file name. Fine for a demo;
# for production use an authenticated endpoint or signed URLs.
app.mount("/uploads", StaticFiles(directory=config.UPLOAD_DIR), name="uploads")


if SERVE_SITE:
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        """Any other address belongs to the React app (for example /login or /admin/queue after a page refresh)."""
        file = (DIST / path).resolve()
        if path and DIST in file.parents and file.is_file():
            return FileResponse(file)
        return FileResponse(DIST / "index.html")
