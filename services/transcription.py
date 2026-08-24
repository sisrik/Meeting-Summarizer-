import logging
from pathlib import Path

from openai import APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError, RateLimitError

from config import ASR_TIMEOUT_SECONDS, get_openai_api_key, get_transcription_model
from services.errors import ConfigurationError, TranscriptionError
from services.openai_client import connection_error_message, create_openai_client

logger = logging.getLogger("meetbrief")


def _client():
    api_key = get_openai_api_key()
    if not api_key:
        raise ConfigurationError(
            "MeetBrief needs an OpenAI API key before it can transcribe audio. "
            "Add OPENAI_API_KEY to your .env file and restart the server."
        )
    return create_openai_client(ASR_TIMEOUT_SECONDS)


def transcribe_audio(file_path):
    path = Path(file_path)
    if not path.exists() or path.stat().st_size == 0:
        raise TranscriptionError("The audio file was empty or could not be read.")

    client = _client()
    model = get_transcription_model()
    logger.info("Starting transcription with model %s", model)

    try:
        with path.open("rb") as audio_file:
            kwargs = {
                "model": model,
                "file": audio_file,
            }
            if model.startswith("whisper"):
                kwargs["response_format"] = "verbose_json"
                kwargs["timestamp_granularities"] = ["segment"]
            result = client.audio.transcriptions.create(**kwargs)
    except AuthenticationError:
        raise TranscriptionError(
            "OpenAI rejected the API key. Check OPENAI_API_KEY and try again.",
            status_code=401,
        )
    except RateLimitError:
        raise TranscriptionError(
            "The transcription service is rate-limited right now. Wait a moment and try again.",
            status_code=429,
        )
    except APITimeoutError:
        raise TranscriptionError(
            "Transcription timed out. Try a shorter recording or check your network.",
            status_code=504,
        )
    except APIConnectionError as exc:
        logger.warning("Transcription connection error: %s", exc)
        raise TranscriptionError(
            connection_error_message(exc, "transcribe this recording"),
            status_code=503,
        )
    except APIStatusError as exc:
        message = _friendly_api_message(exc, "We couldn't transcribe this recording.")
        raise TranscriptionError(message, status_code=502)
    except Exception:
        logger.exception("Unexpected transcription failure")
        raise TranscriptionError(
            "We couldn't transcribe this recording. The audio may be unsupported or corrupted."
        )

    text = (getattr(result, "text", None) or "").strip()
    if not text:
        raise TranscriptionError(
            "The transcription came back empty. The recording may be silent or too short."
        )

    segments = _extract_segments(result)
    duration = getattr(result, "duration", None)
    return {
        "text": text,
        "segments": segments,
        "duration_seconds": duration,
        "language": getattr(result, "language", None),
    }


def _extract_segments(result):
    raw_segments = getattr(result, "segments", None) or []
    segments = []
    for item in raw_segments:
        if hasattr(item, "model_dump"):
            data = item.model_dump()
        elif isinstance(item, dict):
            data = item
        else:
            data = {
                "start": getattr(item, "start", None),
                "end": getattr(item, "end", None),
                "text": getattr(item, "text", None),
            }
        text = (data.get("text") or "").strip()
        if not text:
            continue
        segments.append(
            {
                "start": data.get("start"),
                "end": data.get("end"),
                "text": text,
            }
        )
    return segments


def _friendly_api_message(exc, fallback):
    status = getattr(exc, "status_code", None)
    if status == 413:
        return "This recording is too large for the transcription service."
    if status == 400:
        return "The transcription service could not read this audio file. Try MP3, WAV, M4A, MP4, or WEBM."
    if status == 401:
        return "OpenAI rejected the API key. Check OPENAI_API_KEY and try again."
    return fallback
