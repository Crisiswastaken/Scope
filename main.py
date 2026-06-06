"""Scope — Technical PM Agent. FastAPI entry point."""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from db.database import init_db
from routes.ws_conversation import router as ws_router
from routes.prd import router as prd_router
from routes.sessions import router as sessions_router
from routes.index_status import router as index_router
from routes.dependencies import router as dependencies_router

# Check that index exists
INDEX_DIR = Path(__file__).resolve().parent / "index"
MODULES_DIR = INDEX_DIR / "modules"
MASTER_PATH = INDEX_DIR / "master.md"

app = FastAPI(title="Scope — Technical PM Agent")

# Mount routers
app.include_router(ws_router)
app.include_router(prd_router)
app.include_router(sessions_router)
app.include_router(index_router)
app.include_router(dependencies_router)

# Mount static files
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.on_event("startup")
async def startup():
    """Initialize DB and verify index on startup."""
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    MODULES_DIR.mkdir(parents=True, exist_ok=True)
    await init_db()

    if not MASTER_PATH.exists():
        print()
        print("=" * 60)
        print("  WARNING: index/master.md not found!")
        print("  Run the indexer first: python indexer/indexer.py")
        print("=" * 60)
        print()
    else:
        print(f"[Startup] Master index found: {MASTER_PATH}")


@app.get("/")
async def serve_index():
    """Serve the main voice agent screen."""
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/history")
async def serve_history():
    """Serve the history / PRD viewer screen."""
    return FileResponse(str(STATIC_DIR / "history.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
