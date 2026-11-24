import asyncio
from contextlib import asynccontextmanager
import logging
from pathlib import Path
import sys

# Configure Windows asyncio event loop policy for Playwright subprocess compatibility
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as meetings_router, system_router, accounts_router
from app.config import settings
from app.database import db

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
    logger.info(f"Database ready at: {settings.db_file_path}")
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

# API routes
app.include_router(meetings_router)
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


@app.get("/health", tags=["system"])
async def health_check():
    return {
        "status": "ok",
        "bot_name": settings.bot_display_name,
        "database": settings.db_file_path.exists(),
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


