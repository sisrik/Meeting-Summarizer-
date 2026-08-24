import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent
ENV_PATH = ROOT_DIR / ".env"

ALLOWED_EXTENSIONS = {".mp3", ".wav", ".m4a", ".mp4", ".webm", ".mpeg", ".mpga", ".ogg"}
ALLOWED_MIME_HINTS = {
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/webm",
    "audio/ogg",
    "video/mp4",
    "video/webm",
    "application/octet-stream",
}

_ENV_KEYS = (
    "OPENAI_API_KEY",
    "OPENAI_TRANSCRIPTION_MODEL",
    "OPENAI_SUMMARY_MODEL",
    "MAX_UPLOAD_MB",
    "FLASK_SECRET_KEY",
    "OPENAI_SSL_VERIFY",
)


def _parse_env_file(path):
    values = {}
    if not path.exists():
        return values
    text = path.read_text(encoding="utf-8-sig")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def refresh_env():
    """Load .env and fill any blank process variables from the file.

    This lets a key added after the server started take effect on the next
    request, and it recovers from an empty OPENAI_API_KEY inherited by the shell.
    Interpolation is disabled so characters in API keys are not rewritten.
    """
    load_dotenv(ENV_PATH, interpolate=False)
    file_vals = _parse_env_file(ENV_PATH)
    for key in _ENV_KEYS:
        current = str(os.getenv(key, "")).strip().strip('"').strip("'")
        if current:
            continue
        file_val = str(file_vals.get(key) or "").strip()
        if file_val:
            os.environ[key] = file_val


def _int_env(name, default):
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def get_openai_api_key():
    refresh_env()
    return os.getenv("OPENAI_API_KEY", "").strip().strip('"').strip("'")


def get_transcription_model():
    refresh_env()
    return os.getenv("OPENAI_TRANSCRIPTION_MODEL", "whisper-1").strip() or "whisper-1"


def get_summary_model():
    refresh_env()
    return os.getenv("OPENAI_SUMMARY_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"


refresh_env()

OPENAI_API_KEY = get_openai_api_key()
OPENAI_TRANSCRIPTION_MODEL = get_transcription_model()
OPENAI_SUMMARY_MODEL = get_summary_model()
MAX_UPLOAD_MB = _int_env("MAX_UPLOAD_MB", 25)
MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024
SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "meetbrief-dev-secret")
UPLOAD_DIR = ROOT_DIR / "uploads"
INSTANCE_DIR = ROOT_DIR / "instance"
DATABASE_PATH = INSTANCE_DIR / "meetbrief.db"
ASR_TIMEOUT_SECONDS = 180
LLM_TIMEOUT_SECONDS = 90
