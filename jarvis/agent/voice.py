"""ElevenLabs speech in (Scribe) and out (TTS).

The API key lives only here — the browser posts text to /api/speak and
audio to /api/listen, and this module is the only thing that ever sees
ELEVENLABS_API_KEY. Every failure raises VoiceError with a message meant
to be spoken/shown, never swallowed silently (a blocked mic that fails
silent is the worst failure mode — see the build notes).
"""
import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ELEVEN_TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
ELEVEN_STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"

# "Daniel" — calm British male voice from ElevenLabs' premade library.
# Override with ELEVENLABS_VOICE_ID if it's unavailable on your account or
# you just want a different voice (browse elevenlabs.io/app/voice-library).
DEFAULT_VOICE_ID = "onwK4e9ZLuTAKqWW03F9"
TIMEOUT = 25

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def _load_dotenv(path: Path) -> dict:
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip()
    return out


_ENV = _load_dotenv(ENV_PATH)
API_KEY = os.environ.get("ELEVENLABS_API_KEY") or _ENV.get("ELEVENLABS_API_KEY", "")
VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID") or _ENV.get("ELEVENLABS_VOICE_ID") or DEFAULT_VOICE_ID


class VoiceError(Exception):
    """Raised for anything that should degrade loudly: missing key, network
    failure, or an error ElevenLabs sent back."""


def is_configured() -> bool:
    return bool(API_KEY)


def _http_error_message(e: urllib.error.HTTPError) -> str:
    try:
        detail = e.read().decode("utf-8", "replace")
        payload = json.loads(detail)
        msg = payload.get("detail", {})
        if isinstance(msg, dict):
            msg = msg.get("message", detail)
        return str(msg)[:300]
    except Exception:
        return f"HTTP {e.code}"


def speak(text: str) -> bytes:
    """Text -> mp3 bytes."""
    if not API_KEY:
        raise VoiceError("No ElevenLabs key configured — add ELEVENLABS_API_KEY to .env.")
    if not text or not text.strip():
        raise VoiceError("Nothing to say.")

    url = ELEVEN_TTS_URL.format(voice_id=VOICE_ID)
    body = json.dumps({
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"stability": 0.45, "similarity_boost": 0.75},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "xi-api-key": API_KEY,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        raise VoiceError(f"ElevenLabs couldn't speak that ({e.code}): {_http_error_message(e)}")
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise VoiceError(f"Can't reach ElevenLabs right now ({e}).")


def transcribe(audio_bytes: bytes, content_type: str = "audio/webm") -> str:
    """Audio bytes -> transcript text, via Scribe."""
    if not API_KEY:
        raise VoiceError("No ElevenLabs key configured — add ELEVENLABS_API_KEY to .env.")
    if not audio_bytes:
        raise VoiceError("No audio received.")

    boundary = uuid.uuid4().hex
    ext = "webm"
    if "wav" in content_type:
        ext = "wav"
    elif "mp4" in content_type or "m4a" in content_type:
        ext = "mp4"
    elif "ogg" in content_type:
        ext = "ogg"

    body = _multipart(boundary, audio_bytes, f"audio.{ext}", content_type)
    req = urllib.request.Request(ELEVEN_STT_URL, data=body, method="POST", headers={
        "xi-api-key": API_KEY,
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise VoiceError(f"ElevenLabs couldn't transcribe that ({e.code}): {_http_error_message(e)}")
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise VoiceError(f"Can't reach ElevenLabs right now ({e}).")

    return (payload.get("text") or "").strip()


def _multipart(boundary, audio_bytes, filename, content_type):
    parts = [
        (f"--{boundary}\r\n"
         'Content-Disposition: form-data; name="model_id"\r\n\r\n'
         "scribe_v1\r\n").encode("utf-8"),
        (f"--{boundary}\r\n"
         f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
         f"Content-Type: {content_type}\r\n\r\n").encode("utf-8"),
        audio_bytes,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    return b"".join(parts)
