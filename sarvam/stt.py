"""Sarvam AI Speech-to-Text integration."""

import os
import traceback
import aiohttp


SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"


async def transcribe(audio_bytes: bytes, api_key: str | None = None) -> str:
    """Transcribe audio bytes to text using Sarvam STT.

    Args:
        audio_bytes: Raw audio data (webm/opus format from browser MediaRecorder).
        api_key: Sarvam API key (defaults to env).

    Returns:
        Transcribed text string.
    """
    key = api_key or os.getenv("SARVAM_API_KEY", "")
    if not key:
        print("[STT] WARN: No SARVAM_API_KEY set — returning empty transcript")
        return ""

    if not audio_bytes or len(audio_bytes) < 100:
        print(f"[STT] WARN: Audio too small ({len(audio_bytes) if audio_bytes else 0} bytes)")
        return ""

    headers = {
        "api-subscription-key": key,
    }

    # Browser MediaRecorder sends audio/webm;codecs=opus
    # Detect format from bytes
    if audio_bytes[:4] == b'\x1aE\xdf\xa3':
        # WebM format (starts with EBML header)
        content_type = "audio/webm"
        filename = "audio.webm"
    elif audio_bytes[:4] == b'RIFF':
        content_type = "audio/wav"
        filename = "audio.wav"
    else:
        # Default to webm since that's what the browser sends
        content_type = "audio/webm"
        filename = "audio.webm"

    form_data = aiohttp.FormData()
    form_data.add_field(
        "file",
        audio_bytes,
        filename=filename,
        content_type=content_type,
    )
    form_data.add_field("language_code", "unknown")
    form_data.add_field("model", "saaras:v3")

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                SARVAM_STT_URL,
                headers=headers,
                data=form_data,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    print(f"[STT] ERROR ({resp.status}): {body[:500]}")
                    return ""

                data = await resp.json()
                transcript = data.get("transcript", "")
                if transcript:
                    print(f"[STT] Transcribed: {transcript[:100]}...")
                return transcript
    except aiohttp.ClientError as e:
        print(f"[STT] Network error: {e}")
        return ""
    except Exception as e:
        print(f"[STT] Exception: {e}")
        traceback.print_exc()
        return ""