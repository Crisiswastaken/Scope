"""Session listing routes."""

from fastapi import APIRouter

from db.database import list_sessions

router = APIRouter()


@router.get("/api/sessions")
async def get_sessions():
    """List all sessions, newest first."""
    sessions = await list_sessions()
    return {"sessions": sessions}