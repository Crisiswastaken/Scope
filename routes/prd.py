"""PRD generation and retrieval routes."""

import os
import re
import traceback
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from agent.prd_generator import generate_prd
from db.database import get_session, save_session

router = APIRouter()

_active_sessions: dict = {}


def register_session(session_id: str, session):
    """Register an active PM agent session for later PRD generation."""
    _active_sessions[session_id] = session
    print(f"[PRD] Registered session: {session_id}")


async def finalize_session_prd(session_id: str) -> dict:
    """Generate and persist the PRD for an active session."""
    session = _active_sessions.pop(session_id, None)
    if not session:
        existing = await get_session(session_id)
        if existing:
            return {
                "session_id": session_id,
                "prd_markdown": existing.get("prd_markdown", ""),
                "conflicts": "",
                "already_saved": True,
            }
        raise HTTPException(status_code=404, detail="Session not found or already processed")

    project_name = os.getenv("PROJECT_NAME", "Unknown")
    transcript = []
    for msg in session.history:
        if isinstance(msg, dict):
            role = msg.get("role", "")
            content = msg.get("content", "")
        else:
            role = getattr(msg, "role", "")
            content = getattr(msg, "content", "")

        if role in ("user", "assistant") and content:
            transcript.append({"role": role, "content": content})

    if not transcript:
        raise HTTPException(status_code=400, detail="No conversation transcript found")

    import db.database as db_module

    prd_md, conflicts_md = await generate_prd(
        transcript=transcript,
        fetched_modules=session.fetched_modules,
        project_name=project_name,
        db=db_module,
    )

    feature_name = ""
    for msg in transcript:
        if msg["role"] == "user":
            feature_name = msg["content"][:80]
            break

    await save_session({
        "id": session_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "feature_name": feature_name,
        "transcript": transcript,
        "fetched_modules": session.fetched_modules,
        "prd_markdown": prd_md,
        "effort_estimate": _extract_effort(prd_md),
    })
    return {"session_id": session_id, "prd_markdown": prd_md, "conflicts": conflicts_md}


@router.post("/api/prd/generate")
async def generate_prd_endpoint(payload: dict):
    """Generate a PRD from a completed conversation session."""
    session_id = payload.get("session_id", "")
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")

    try:
        return await finalize_session_prd(session_id)
    except HTTPException:
        raise
    except Exception as e:
        print(f"[PRD] Generation failed: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"PRD generation failed: {e}")


@router.get("/api/prd/{session_id}")
async def get_prd(session_id: str):
    """Fetch a PRD by session ID."""
    try:
        session = await get_session(session_id)
    except Exception as e:
        print(f"[PRD] DB query failed: {e}")
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return {
        "session_id": session["id"],
        "prd_markdown": session.get("prd_markdown", ""),
        "feature_name": session.get("feature_name", ""),
        "created_at": session.get("created_at", ""),
        "effort_estimate": session.get("effort_estimate", ""),
    }


def _extract_effort(prd_md: str) -> str:
    """Extract S, M, or L from the Effort Estimate section."""
    if not prd_md:
        return "M"

    lines = prd_md.split("\n")
    in_effort_section = False

    for line in lines:
        stripped = line.strip()
        if re.match(r"^#{1,3}\s+Effort\s+Estimate", stripped, re.IGNORECASE):
            in_effort_section = True
            continue

        if in_effort_section:
            if stripped and not stripped.startswith("#"):
                match = re.search(r"\b([SML])\b", stripped.replace("*", "").replace("`", ""))
                if match:
                    return match.group(1)
            if stripped.startswith("#"):
                in_effort_section = False

        if stripped in ("S", "M", "L"):
            return stripped

    return "M"
