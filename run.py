"""Launcher for AI Meeting Bot server."""
import asyncio
import sys

# Configure Windows asyncio event loop policy for Playwright subprocess compatibility
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

import uvicorn
from app.config import settings

if __name__ == "__main__":
    print(f"Starting AI Meeting Bot on http://{settings.app_host}:{settings.app_port}")
    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=False,
    )
