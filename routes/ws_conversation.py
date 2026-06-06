"""WebSocket conversation route — main voice agent loop."""

import json
import traceback
import uuid
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from agent.pm_agent import PMAgentSession
from routes.prd import finalize_session_prd, register_session

router = APIRouter()


async def _announce(websocket: WebSocket, text: str):
    """Announce index status changes via TTS and JSON transcript."""
    await websocket.send_json({
        "type": "transcript",
        "role": "assistant",
        "text": text,
        "verdict": "neutral"
    })
    try:
        from sarvam.tts import synthesize
        audio = await synthesize(text)
        if audio and len(audio) > 44:
            await websocket.send_bytes(audio)
    except Exception as e:
        print(f"[WS] _announce TTS failed: {e}")


@router.websocket("/ws/conversation")
async def ws_conversation(websocket: WebSocket):
    await websocket.accept()

    # Index verification and potential update
    from pathlib import Path
    import os
    INDEX_DIR = Path(__file__).resolve().parent.parent / "index"
    MASTER_PATH = INDEX_DIR / "master.md"
    METADATA_PATH = INDEX_DIR / "metadata.json"

    need_full = not MASTER_PATH.exists()
    need_incremental = False
    since_sha = ""

    if not need_full:
        last_sha = ""
        if METADATA_PATH.exists():
            try:
                metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
                last_sha = metadata.get("last_commit_sha", "")
            except Exception:
                pass
        
        owner = os.getenv("GITHUB_OWNER", "")
        repo = os.getenv("GITHUB_REPO", "")
        branch = os.getenv("GITHUB_BRANCH", "main")
        token = os.getenv("GITHUB_TOKEN", "")

        if owner and repo:
            try:
                from indexer.github_client import get_latest_commit_sha
                current_sha = await get_latest_commit_sha(owner, repo, branch, token)
                if current_sha and last_sha != current_sha:
                    need_incremental = True
                    since_sha = last_sha
            except Exception as e:
                print(f"[WS] Failed to check commit SHA for incremental index: {e}")

    if need_full:
        msg = "No codebase index found. I am building it now."
        await _announce(websocket, msg)
        await websocket.send_json({
            "type": "index_status",
            "status": "running",
            "message": "Building full index..."
        })
        try:
            from indexer.indexer import run_full_index
            success = await run_full_index()
            if success:
                complete_msg = "Ready"
                await _announce(websocket, complete_msg)
                await websocket.send_json({
                    "type": "index_status",
                    "status": "ready",
                    "message": "Ready"
                })
            else:
                fail_msg = "The indexing run failed. Please check the logs."
                await _announce(websocket, fail_msg)
                await websocket.send_json({
                    "type": "index_status",
                    "status": "failed",
                    "message": "Full indexing failed."
                })
        except Exception as e:
            print(f"[WS] Full index failed: {e}")
            await websocket.send_json({
                "type": "index_status",
                "status": "failed",
                "message": f"Full indexing failed: {e}"
            })

    elif need_incremental:
        msg = "Detected codebase changes. I am updating the index now."
        await _announce(websocket, msg)
        await websocket.send_json({
            "type": "index_status",
            "status": "running",
            "message": "Re-indexing changed files..."
        })
        try:
            from indexer.indexer import run_incremental_index
            success = await run_incremental_index(since_sha)
            if success:
                complete_msg = "Ready"
                await _announce(websocket, complete_msg)
                await websocket.send_json({
                    "type": "index_status",
                    "status": "ready",
                    "message": "Ready"
                })
            else:
                fail_msg = "Incremental re-indexing failed. Proceeding with the existing index."
                await _announce(websocket, fail_msg)
                await websocket.send_json({
                    "type": "index_status",
                    "status": "failed",
                    "message": "Incremental indexing failed."
                })
        except Exception as e:
            print(f"[WS] Incremental index failed: {e}")
            await websocket.send_json({
                "type": "index_status",
                "status": "failed",
                "message": f"Incremental indexing failed: {e}"
            })

    session_id = str(uuid.uuid4())
    session = PMAgentSession(session_id)

    # Register session so PRD generation can find it later
    register_session(session_id, session)

    # Also store on websocket state for convenience
    websocket.state.session = session
    websocket.state.session_id = session_id

    print(f"[WS] New session started: {session_id}")

    try:
        while True:
            try:
                data = await websocket.receive()
            except RuntimeError:
                # "Cannot call receive once a disconnect message has been received"
                print(f"[WS] Client gone (runtime): {session_id}")
                return

            if "text" in data:
                # Text message (JSON event)
                try:
                    msg = json.loads(data["text"])
                except json.JSONDecodeError:
                    print(f"[WS] Invalid JSON received in session {session_id}")
                    continue

                msg_type = msg.get("type", "")

                if msg_type == "end_session":
                    await _handle_session_end(websocket, session)
                    break

                elif msg_type == "text_input":
                    user_text = msg.get("text", "").strip()
                    if not user_text:
                        continue
                    # Fallback text input (no audio)
                    try:
                        async for event in session.process_text(user_text):
                            await _send_event(websocket, event)
                            if event.get("type") == "session_end":
                                await _handle_session_end(websocket, session)
                                return
                    except WebSocketDisconnect:
                        raise
                    except Exception as e:
                        print(f"[WS] Error processing text in {session_id}: {e}")
                        traceback.print_exc()
                        await websocket.send_json({
                            "type": "error",
                            "message": f"Processing error: {str(e)}",
                        })

            elif "bytes" in data:
                # Binary message (audio)
                audio_bytes = data["bytes"]
                if not audio_bytes or len(audio_bytes) < 100:
                    print(f"[WS] Skipping too-small audio ({len(audio_bytes) if audio_bytes else 0} bytes)")
                    continue
                try:
                    async for event in session.process_audio(audio_bytes):
                        await _send_event(websocket, event)
                        if event.get("type") == "session_end":
                            await _handle_session_end(websocket, session)
                            return
                except WebSocketDisconnect:
                    raise
                except Exception as e:
                    print(f"[WS] Error processing audio in {session_id}: {e}")
                    traceback.print_exc()
                    await websocket.send_json({
                        "type": "error",
                        "message": f"Audio processing error: {str(e)}",
                    })

    except WebSocketDisconnect:
        print(f"[WS] Client disconnected: {session_id}")
    except Exception as e:
        print(f"[WS] Fatal error in conversation {session_id}: {e}")
        traceback.print_exc()
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass


async def _send_event(websocket: WebSocket, event: dict):
    """Send an event to the WebSocket client."""
    event_type = event.get("type", "")

    if event_type == "audio":
        # Send audio as binary frame
        audio_bytes = event.get("bytes", b"")
        if audio_bytes:
            await websocket.send_bytes(audio_bytes)
    else:
        # Send as JSON text frame
        await websocket.send_json(event)

        # Emit impact chain if verdict is risky or blocked
        if event_type == "transcript" and event.get("role") == "assistant":
            verdict = event.get("verdict", "")
            if verdict in ("risky", "blocked"):
                try:
                    from pathlib import Path
                    import json
                    dep_map_path = Path(__file__).resolve().parent.parent / "index" / "dependency_map.json"
                    if dep_map_path.exists():
                        dep_map = json.loads(dep_map_path.read_text(encoding="utf-8"))
                        session = getattr(websocket.state, "session", None)
                        if session:
                            impact_map = {}
                            for filepath, info in dep_map.items():
                                parts = filepath.split("/")
                                mod_name = "root" if len(parts) == 1 else parts[0]
                                if mod_name in session.fetched_modules:
                                    impact_map[filepath] = info
                            
                            if impact_map:
                                await websocket.send_json({
                                    "type": "impact_chain",
                                    "verdict": verdict,
                                    "chains": [
                                        {"file": filepath, **info}
                                        for filepath, info in impact_map.items()
                                    ],
                                })
                except Exception as e:
                    print(f"[WS] Error emitting impact chain: {e}")


async def _handle_session_end(websocket: WebSocket, session: PMAgentSession):
    """Generate/save the PRD, announce conflicts if present, then end."""
    try:
        await websocket.send_json({
            "type": "index_status",
            "status": "running",
            "message": "Generating PRD..."
        })
        result = await finalize_session_prd(session.session_id)
        conflicts = result.get("conflicts", "")
        if conflicts:
            await _announce(
                websocket,
                "I found possible conflicts with existing PRDs. I included them in the PRD.",
            )
    except WebSocketDisconnect:
        raise
    except Exception as e:
        print(f"[WS] Session finalization failed: {e}")
        try:
            await websocket.send_json({"type": "error", "message": f"PRD generation failed: {e}"})
        except Exception:
            pass
        return

    try:
        await websocket.send_json({
            "type": "session_end",
            "session_id": session.session_id,
            "conflicts": conflicts,
        })
    except WebSocketDisconnect:
        raise
