import asyncio
from contextlib import asynccontextmanager
import logging
from pathlib import Path
import sys

# Configure Windows asyncio event loop policy for Playwright subprocess compatibility
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from fastapi import FastAPI, Request, status
from fastapi.exception_handlers import http_exception_handler as fastapi_http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import router as meetings_router, system_router, accounts_router, uploads_router
from app.api.notepad_routes import (
    notepad_router, chat_router, templates_router, folders_router,
)
from app.config import settings
from app.database import db
from app.processing import delete_old_audio, delete_old_incoming

logging.basicConfig(
    level=logging.INFO if not settings.debug else logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("ai_meeting_bot")

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing AI Meeting Bot database and storage directories...")
    db.init_db()
    logger.info(f"Database ready: {settings.database_label}")
    try:
        stuck = db.fail_stuck_meetings()
        if stuck:
            logger.warning(f"Marked {stuck} meeting(s) as ERROR: processing was interrupted by a restart.")
    except Exception as e:
        logger.error(f"Could not check for interrupted meetings: {e}")
    try:
        removed = delete_old_audio(settings.audio_retention_days)
        if removed > 0:
            logger.info(f"Audio retention removed {removed} old audio file(s).")
    except Exception as e:
        logger.error(f"Could not clean up old audio files: {e}")
    try:
        removed_incoming = delete_old_incoming(2)
        if removed_incoming > 0:
            logger.info(f"Incoming cleanup removed {removed_incoming} old upload folder(s).")
    except Exception as e:
        logger.error(f"Could not clean up old incoming folders: {e}")
    logger.info(f"Meetings directory: {settings.meetings_dir}")
    logger.info(f"Browser profile directory: {settings.browser_profile_dir}")
    yield
    logger.info("Shutting down AI Meeting Bot.")


app = FastAPI(
    title="AI Meeting Bot for Google Meet",
    description="Local-first, privacy-respecting AI Meeting Bot for Google Meet.",
    version="0.1.0",
    lifespan=lifespan,
)

# Allow local CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def no_stale_frontend(request: Request, call_next):
    """Pages and static assets always revalidate so UI changes show up on a normal refresh.
    Hashed bundles under /app/assets are safe to cache forever."""
    response = await call_next(request)
    path = request.url.path
    ctype = response.headers.get("content-type", "")
    if path.startswith("/app/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif "text/html" in ctype or path.startswith("/static/") or path.startswith("/app"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


# API routes
app.include_router(notepad_router)
app.include_router(chat_router)
app.include_router(templates_router)
app.include_router(folders_router)
app.include_router(meetings_router)
app.include_router(uploads_router)
app.include_router(accounts_router)
app.include_router(system_router)

# Mount static assets
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_dashboard():
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {"message": "AI Meeting Bot API is running. Frontend not found."}


# React web app (built by webapp/ into frontend/app). SPA fallback for client-side routes.
APP_DIR = FRONTEND_DIR / "app"


@app.api_route("/app", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/app/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_web_app(path: str = ""):
    candidate = (APP_DIR / path).resolve()
    if path and candidate.is_file() and APP_DIR.resolve() in candidate.parents:
        return FileResponse(candidate)
    if Path(path).suffix:  # a missing asset must 404, not fall back to the SPA shell
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    index_file = APP_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return JSONResponse({"detail": "Web app not built. Run: cd webapp && npm install && npm run build"}, status_code=404)


@app.api_route("/features", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_features():
    path = FRONTEND_DIR / "features.html"
    return FileResponse(path) if path.exists() else FileResponse(FRONTEND_DIR / "index.html")


@app.api_route("/platforms", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_platforms():
    path = FRONTEND_DIR / "platforms.html"
    return FileResponse(path) if path.exists() else FileResponse(FRONTEND_DIR / "index.html")


@app.api_route("/how-it-works", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_how_it_works():
    path = FRONTEND_DIR / "how-it-works.html"
    return FileResponse(path) if path.exists() else FileResponse(FRONTEND_DIR / "index.html")


@app.api_route("/pricing", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_pricing():
    path = FRONTEND_DIR / "pricing.html"
    return FileResponse(path) if path.exists() else FileResponse(FRONTEND_DIR / "index.html")


@app.api_route("/login", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_login():
    path = FRONTEND_DIR / "login.html"
    return FileResponse(path) if path.exists() else FileResponse(FRONTEND_DIR / "index.html")


@app.api_route("/get-started", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_get_started():
    return RedirectResponse(url="/signup", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@app.api_route("/signup", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_signup():
    path = FRONTEND_DIR / "signup.html"
    return FileResponse(path) if path.exists() else FileResponse(FRONTEND_DIR / "index.html")


@app.api_route("/profile", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_profile():
    path = FRONTEND_DIR / "profile.html"
    return FileResponse(path) if path.exists() else FileResponse(FRONTEND_DIR / "index.html")


PAGE_SLUGS = {"features", "platforms", "how-it-works", "pricing", "login", "signup", "profile"}
API_PREFIXES = ("/meetings", "/accounts", "/system", "/health", "/static", "/docs", "/openapi.json", "/redoc")


@app.api_route("/index.html", methods=["GET", "HEAD"], include_in_schema=False)
async def redirect_index_html():
    return RedirectResponse(url="/", status_code=status.HTTP_301_MOVED_PERMANENTLY)


@app.api_route("/{slug}.html", methods=["GET", "HEAD"], include_in_schema=False)
async def redirect_html_pages(slug: str):
    if slug in PAGE_SLUGS:
        return RedirectResponse(url=f"/{slug}", status_code=status.HTTP_301_MOVED_PERMANENTLY)
    return await _not_found_page()


async def _not_found_page():
    page = FRONTEND_DIR / "404.html"
    if page.exists():
        return FileResponse(page, status_code=404)
    return JSONResponse({"detail": "Not Found"}, status_code=404)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Browser navigations to unknown pages get the 404 page; API clients keep JSON errors."""
    wants_html = "text/html" in request.headers.get("accept", "")
    is_api = request.url.path.startswith(API_PREFIXES)
    if exc.status_code == 404 and wants_html and not is_api:
        return await _not_found_page()
    return await fastapi_http_exception_handler(request, exc)


def _db_ok() -> bool:
    try:
        db.get_user("__health__")
        return True
    except Exception:
        return False


@app.get("/health", tags=["system"])
async def health_check():
    return {
        "status": "ok",
        "bot_name": settings.bot_display_name,
        "database": _db_ok(),
        "stt_provider": settings.stt_provider,
        "ollama_url": settings.ollama_base_url,
    }


if __name__ == "__main__":
    import uvicorn
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=False,
        loop="asyncio",
    )


