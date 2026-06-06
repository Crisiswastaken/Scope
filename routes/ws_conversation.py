"""WebSocket conversation route — main voice agent loop."""

import json
import traceback
import uuid
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from agent.pm_agent import PMAgentSession
from routes.prd import register_session

router = APIRouter()


@router.websocket("/ws/conversation")
async def ws_conversation(websocket: WebSocket):
    await websocket.accept()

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
                    # Trigger PRD generation
                    await websocket.send_json({
                        "type": "session_end",
                        "session_id": session_id,
                    })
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
                                await websocket.send_json({
                                    "type": "session_end",
                                    "session_id": session_id,
                                })
                                return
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
                            await websocket.send_json({
                                "type": "session_end",
                                "session_id": session_id,
                            })
                            return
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