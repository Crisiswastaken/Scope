"""SQLite database layer using aiosqlite."""

import os
import json
import aiosqlite
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "Scope.db"


def _decode_session_row(row) -> dict:
    """Convert an aiosqlite row and deserialize JSON columns."""
    result = dict(row)
    for key in ("transcript", "fetched_modules"):
        if isinstance(result.get(key), str):
            try:
                result[key] = json.loads(result[key])
            except json.JSONDecodeError:
                result[key] = []
    return result


async def get_db() -> aiosqlite.Connection:
    """Get a database connection (context manager)."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(str(DB_PATH))
    db.row_factory = aiosqlite.Row
    return db


async def init_db():
    """Initialize database tables."""
    db = await get_db()
    try:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                created_at TEXT,
                feature_name TEXT,
                transcript JSON,
                fetched_modules JSON,
                prd_markdown TEXT,
                effort_estimate TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS index_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ran_at TEXT,
                modules_indexed JSON,
                total_files INTEGER,
                cost_estimate REAL
            )
        """)
        await db.commit()
    finally:
        await db.close()


async def save_session(session_data: dict) -> str:
    """Save a session and return its ID."""
    db = await get_db()
    try:
        await db.execute(
            """
            INSERT OR REPLACE INTO sessions
                (id, created_at, feature_name, transcript, fetched_modules, prd_markdown, effort_estimate)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_data["id"],
                session_data.get("created_at", datetime.now(timezone.utc).isoformat()),
                session_data.get("feature_name", ""),
                json.dumps(session_data.get("transcript", [])),
                json.dumps(session_data.get("fetched_modules", [])),
                session_data.get("prd_markdown", ""),
                session_data.get("effort_estimate", ""),
            ),
        )
        await db.commit()
    finally:
        await db.close()
    return session_data["id"]


async def get_session(session_id: str) -> dict | None:
    """Get a session by ID."""
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
        row = await cursor.fetchone()
        if row is None:
            return None
        return _decode_session_row(row)
    finally:
        await db.close()


async def list_sessions() -> list[dict]:
    """List all sessions, newest first."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT id, created_at, feature_name, effort_estimate FROM sessions ORDER BY created_at DESC"
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        await db.close()


async def list_sessions_with_prd() -> list[dict]:
    """List all sessions including their PRD markdown and transcripts, newest first."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT id, created_at, feature_name, transcript, fetched_modules, prd_markdown, effort_estimate FROM sessions ORDER BY created_at DESC"
        )
        rows = await cursor.fetchall()
        return [_decode_session_row(row) for row in rows]
    finally:
        await db.close()


async def save_index_run(modules_indexed: list[str], total_files: int, cost_estimate: float = 0.0):
    """Record an index run."""
    db = await get_db()
    try:
        await db.execute(
            """
            INSERT INTO index_runs (ran_at, modules_indexed, total_files, cost_estimate)
            VALUES (?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                json.dumps(modules_indexed),
                total_files,
                cost_estimate,
            ),
        )
        await db.commit()
    finally:
        await db.close()
