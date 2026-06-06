"""Dependency map API routes."""

import json
from pathlib import Path
from fastapi import APIRouter

router = APIRouter()

INDEX_DIR = Path(__file__).resolve().parent.parent / "index"
DEP_MAP_PATH = INDEX_DIR / "dependency_map.json"


def _load_dep_map() -> dict:
    """Load the dependency map from disk."""
    if not DEP_MAP_PATH.exists():
        return {}
    try:
        return json.loads(DEP_MAP_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


@router.get("/api/dependencies/{module_name}")
async def get_dependencies(module_name: str):
    """Return dependency chain for a given module or file."""
    dep_map = _load_dep_map()
    if not dep_map:
        return {"error": "dependency map not built yet"}
    # Filter to entries matching this module
    relevant = {k: v for k, v in dep_map.items() if module_name in k}
    return relevant


@router.get("/api/dependencies")
async def get_all_dependencies():
    """Return the full dependency map."""
    return _load_dep_map()
