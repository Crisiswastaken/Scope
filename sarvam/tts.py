"""Sarvam AI Text-to-Speech integration."""

import os
import traceback
import aiohttp


SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"

# Sarvam TTS has a character limit per request
MAX_TTS_CHARS = 500


async def synthesize(text: str, api_key: str | None = None) -> bytes:
    """Convert text to speech audio bytes using Sarvam TTS.

    Args:
        text: Text to synthesize.
        api_key: Sarvam API key (defaults to env).

    Returns:
        Raw audio bytes (WAV format).
    """
    key = api_key or os.getenv("SARVAM_API_KEY", "")
    if not key:
        print("[TTS] WARN: No SARVAM_API_KEY set — returning silence")
        return _silence_wav()

    if not text or not text.strip():
        print("[TTS] WARN: Empty text — returning silence")
        return _silence_wav()

    # Truncate long text to stay within API limits
    synth_text = text.strip()
    if len(synth_text) > MAX_TTS_CHARS:
        # Truncate at last sentence boundary before limit
        truncated = synth_text[:MAX_TTS_CHARS]
        last_period = truncated.rfind(".")
        last_question = truncated.rfind("?")
        last_exclaim = truncated.rfind("!")
        best_break = max(last_period, last_question, last_exclaim)
        if best_break > MAX_TTS_CHARS // 2:
            synth_text = truncated[: best_break + 1]
        else:
            synth_text = truncated
        print(f"[TTS] Text truncated from {len(text)} to {len(synth_text)} chars")

    headers = {
        "api-subscription-key": key,
        "Content-Type": "application/json",
    }

    payload = {
        "inputs": [synth_text],
        "target_language_code": "en-IN",
        "speaker": "shubh",
        "pace": 1.0,
        "speech_sample_rate": 24000,
        "model": "bulbul:v3",
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                SARVAM_TTS_URL,
                headers=headers,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    print(f"[TTS] ERROR ({resp.status}): {body[:500]}")
                    return _silence_wav()

                data = await resp.json()
                # Sarvam returns base64-encoded audio
                import base64
                audio_b64 = data.get("audios", [""])[0]
                if audio_b64:
                    audio_bytes = base64.b64decode(audio_b64)
                    print(f"[TTS] Generated {len(audio_bytes)} bytes of audio")
                    return audio_bytes
                return _silence_wav()
    except aiohttp.ClientError as e:
        print(f"[TTS] Network error: {e}")
        return _silence_wav()
    except Exception as e:
        print(f"[TTS] Exception: {e}")
        traceback.print_exc()
        return _silence_wav()


def _silence_wav(duration_ms: int = 100) -> bytes:
    """Generate a minimal silent WAV file as fallback."""
    import struct
    sample_rate = 16000
    num_samples = int(sample_rate * duration_ms / 1000)
    data_size = num_samples * 2  # 16-bit mono
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,  # PCM
        1,  # mono
        sample_rate,
        sample_rate * 2,
        2,  # block align
        16,  # bits per sample
        b"data",
        data_size,
    )
    return header + b"\x00" * data_size