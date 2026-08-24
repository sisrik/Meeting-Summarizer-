import logging

from database import update_meeting
from services.errors import AppError
from services.summarization import analyze_transcript
from services.transcription import transcribe_audio

logger = logging.getLogger("meetbrief")


def process_meeting(meeting_id, stored_path, original_filename):
    try:
        update_meeting(meeting_id, status="processing", stage="preparing", error_message=None)

        update_meeting(meeting_id, stage="transcribing")
        transcription = transcribe_audio(stored_path)
        update_meeting(
            meeting_id,
            transcript=transcription["text"],
            transcript_segments=transcription["segments"],
            duration_seconds=transcription.get("duration_seconds"),
        )

        update_meeting(meeting_id, stage="analyzing")
        analysis = analyze_transcript(
            transcription["text"],
            original_filename,
            transcription.get("duration_seconds"),
        )

        update_meeting(meeting_id, stage="extracting_decisions", analysis=analysis)
        update_meeting(meeting_id, stage="extracting_actions")

        title = analysis.get("meeting_title") or original_filename
        update_meeting(
            meeting_id,
            stage="finalizing",
            title=title,
            analysis=analysis,
            status="completed",
        )
        update_meeting(meeting_id, stage="completed")
        logger.info("Meeting %s completed", meeting_id)
    except AppError as exc:
        logger.warning("Meeting %s failed: %s", meeting_id, exc.message)
        update_meeting(
            meeting_id,
            status="failed",
            stage="failed",
            error_message=exc.message,
        )
    except Exception:
        logger.exception("Unexpected processing failure for meeting %s", meeting_id)
        update_meeting(
            meeting_id,
            status="failed",
            stage="failed",
            error_message="Something went wrong while processing this meeting. Please try again.",
        )
