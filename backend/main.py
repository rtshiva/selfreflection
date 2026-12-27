import hmac
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api import router as api_router
from backend.config import get_lan_pin
from backend.db.repository import backup_db, init_db

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    backup_db()
    yield


app = FastAPI(
    title="Judgment & Forecasting App",
    version="0.3.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def optional_pin_middleware(request: Request, call_next):
    pin = get_lan_pin()
    is_api = request.url.path.startswith("/api/")
    if pin and is_api and request.url.path != "/api/health":
        provided = request.headers.get("X-Judgment-Pin") or ""
        if not hmac.compare_digest(provided, pin):
            return JSONResponse(status_code=401, content={"detail": "Invalid or missing PIN"})
    response = await call_next(request)
    if is_api:
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(api_router)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/manifest.webmanifest")
def serve_manifest():
    return FileResponse(
        str(STATIC_DIR / "manifest.webmanifest"),
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
def serve_sw():
    return FileResponse(
        str(STATIC_DIR / "sw.js"),
        media_type="application/javascript",
    )
