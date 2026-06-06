"""Index status and management routes."""

import json
import asyncio
from pathlib import Path
from fastapi import APIRouter, HTTPException

from agent.tools import list_available_modules

router = APIRouter()

INDEX_DIR = Path(__file__).resolve().parent.parent / "index"
META_PATH = INDEX_DIR / "meta.json"
MASTER_PATH = INDEX_DIR / "master.md"


@router.get("/api/index/status")
async def index_status():
    """Get index status: last indexed time and available modules."""
    modules = list_available_modules()

    meta = {}
    if META_PATH.exists():
        try:
            meta = json.loads(META_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass

    return {
        "indexed": MASTER_PATH.exists(),
        "last_indexed": meta.get("last_indexed", "never"),
        "project_name": meta.get("project_name", "Unknown"),
        "total_files": meta.get("total_files", 0),
        "modules": modules,
    }


@router.post("/api/index/run")
async def run_index_endpoint():
    """Manually trigger a re-index."""
    try:
        from indexer.indexer import run_index
        # Run in a thread to not block
        success = await asyncio.to_thread(lambda: asyncio.run(run_index()))
        if not success:
            raise HTTPException(status_code=500, detail="Indexing failed")
        return {"status": "ok", "message": "Indexing complete"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Indexing failed: {e}")
