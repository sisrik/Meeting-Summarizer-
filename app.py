import logging
import re
import threading
import uuid
from pathlib import Path

from flask import Flask, jsonify, render_template, request

import config
import database
from services.processor import process_meeting

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("meetbrief")

app = Flask(__name__)
app.config["SECRET_KEY"] = config.SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH
app.config["JSON_SORT_KEYS"] = False

STAGE_LABELS = {
    "preparing": "Preparing audio",
    "transcribing": "Transcribing meeting",
    "analyzing": "Analyzing discussion",
    "extracting_decisions": "Extracting decisions",
    "extracting_actions": "Identifying action items",
    "finalizing": "Finalizing meeting brief",
    "completed": "Brief ready",
    "failed": "Processing failed",
}


def public_meeting(meeting):
    if meeting is None:
        return None
    analysis = meeting.get("analysis")
    preview = ""
    if isinstance(analysis, dict):
        preview = (analysis.get("executive_summary") or "")[:180]
    return {
        "id": meeting["id"],
        "title": meeting["title"],
        "original_filename": meeting.get("original_filename"),
        "created_at": meeting["created_at"],
        "status": meeting["status"],
        "stage": meeting.get("stage"),
        "stage_label": STAGE_LABELS.get(meeting.get("stage"), "Working"),
        "error_message": meeting.get("error_message"),
        "transcript": meeting.get("transcript"),
        "transcript_segments": meeting.get("transcript_segments") or [],
        "analysis": analysis,
        "duration_seconds": meeting.get("duration_seconds"),
        "summary_preview": preview,
    }


def json_error(message, status_code=400, code="request_error"):
    return jsonify({"error": {"message": message, "code": code}}), status_code


@app.errorhandler(413)
def too_large(_error):
    return json_error(
        f"That file is too large. Please upload audio under {config.MAX_UPLOAD_MB} MB.",
        413,
        "file_too_large",
    )


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return json_error("The requested resource was not found.", 404, "not_found")
    return error


@app.errorhandler(500)
def server_error(_error):
    logger.exception("Unhandled server error")
    return json_error(
        "Something went wrong on the server. Please try again.",
        500,
        "server_error",
    )


@app.route("/")
def index():
    return render_template("index.html", max_upload_mb=config.MAX_UPLOAD_MB)


@app.route("/api/health")
def health():
    return jsonify(
        {
            "ok": True,
            "api_key_configured": bool(config.get_openai_api_key()),
            "max_upload_mb": config.MAX_UPLOAD_MB,
        }
    )


@app.route("/api/meetings", methods=["GET"])
def list_meetings():
    meetings = [public_meeting(item) for item in database.list_meetings()]
    return jsonify({"meetings": meetings})


@app.route("/api/meetings", methods=["POST"])
def create_meeting():
    uploaded = request.files.get("audio")
    if uploaded is None or not uploaded.filename:
        return json_error("Choose a meeting recording to upload.", 400, "missing_file")

    original_name = Path(uploaded.filename).name
    extension = Path(original_name).suffix.lower()
    if extension not in config.ALLOWED_EXTENSIONS:
        return json_error(
            "Unsupported file type. Use MP3, WAV, M4A, MP4, WEBM, MPEG, or OGG.",
            400,
            "unsupported_type",
        )

    uploaded.stream.seek(0, 2)
    size = uploaded.stream.tell()
    uploaded.stream.seek(0)
    if size == 0:
        return json_error("The selected file is empty.", 400, "empty_file")
    if size > config.MAX_CONTENT_LENGTH:
        return json_error(
            f"That file is too large. Please upload audio under {config.MAX_UPLOAD_MB} MB.",
            413,
            "file_too_large",
        )

    mime = (uploaded.mimetype or "").lower()
    if mime and mime not in config.ALLOWED_MIME_HINTS:
        return json_error(
            "That file does not look like a supported audio recording.",
            400,
            "unsupported_type",
        )

    meeting_id = str(uuid.uuid4())
    stored_name = f"{meeting_id}{extension}"
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored_path = config.UPLOAD_DIR / stored_name
    uploaded.save(stored_path)

    title = _title_from_filename(original_name)
    meeting = database.create_meeting(
        meeting_id=meeting_id,
        title=title,
        original_filename=original_name,
        stored_path=str(stored_path),
    )

    worker = threading.Thread(
        target=process_meeting,
        args=(meeting_id, str(stored_path), original_name),
        daemon=True,
    )
    worker.start()
    return jsonify({"meeting": public_meeting(meeting)}), 202


@app.route("/api/meetings/<meeting_id>", methods=["GET"])
def get_meeting(meeting_id):
    meeting = database.get_meeting(meeting_id)
    if meeting is None:
        return json_error("That meeting could not be found.", 404, "not_found")
    return jsonify({"meeting": public_meeting(meeting)})


@app.route("/api/meetings/<meeting_id>", methods=["DELETE"])
def delete_meeting(meeting_id):
    meeting = database.delete_meeting(meeting_id)
    if meeting is None:
        return json_error("That meeting could not be found.", 404, "not_found")
    return jsonify({"ok": True, "id": meeting_id})


@app.route("/api/meetings/<meeting_id>/export", methods=["GET"])
def export_meeting(meeting_id):
    meeting = database.get_meeting(meeting_id)
    if meeting is None:
        return json_error("That meeting could not be found.", 404, "not_found")
    if meeting.get("status") != "completed":
        return json_error("This meeting is not ready to export yet.", 409, "not_ready")
    markdown = render_markdown_brief(public_meeting(meeting))
    filename = _safe_export_name(meeting.get("title") or "meetbrief")
    return app.response_class(
        markdown,
        mimetype="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.md"'},
    )


def _title_from_filename(filename):
    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    stem = re.sub(r"\s+", " ", stem)
    return stem[:80] if stem else "Untitled meeting"


def _safe_export_name(title):
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower()
    return (cleaned or "meetbrief-notes")[:60]


def render_markdown_brief(meeting):
    analysis = meeting.get("analysis") or {}
    lines = [
        f"# {meeting.get('title') or 'Meeting brief'}",
        "",
        f"- Date: {meeting.get('created_at')}",
        f"- Recording: {meeting.get('original_filename') or 'Unknown file'}",
        "",
        "## Executive summary",
        "",
        analysis.get("executive_summary") or "No summary available.",
        "",
        "## Key decisions",
        "",
    ]
    decisions = analysis.get("decisions") or []
    if decisions:
        lines.extend(f"- {item}" for item in decisions)
    else:
        lines.append("No explicit decisions were recorded in the transcript.")
    lines.extend(["", "## Action items", ""])
    actions = analysis.get("action_items") or []
    if actions:
        for item in actions:
            lines.append(
                f"- {item.get('task')} — Owner: {item.get('owner')}; "
                f"Deadline: {item.get('deadline')}; Priority: {item.get('priority')}"
            )
    else:
        lines.append("No concrete action items were identified.")
    lines.extend(["", "## Open questions", ""])
    questions = analysis.get("open_questions") or []
    if questions:
        lines.extend(f"- {item}" for item in questions)
    else:
        lines.append("No open questions were identified.")
    lines.extend(["", "## Key discussion points", ""])
    points = analysis.get("key_points") or []
    if points:
        lines.extend(f"- {item}" for item in points)
    else:
        lines.append("No additional discussion points were extracted.")
    lines.extend(
        [
            "",
            "## Follow-up",
            "",
            analysis.get("follow_up") or "No follow-up was specified.",
            "",
            "## Transcript",
            "",
            meeting.get("transcript") or "",
            "",
        ]
    )
    return "\n".join(lines)


if __name__ == "__main__":
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    database.init_db()
    logger.info("API key configured: %s", bool(config.get_openai_api_key()))
    app.run(debug=True, host="127.0.0.1", port=5000, threaded=True, use_reloader=False)
else:
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    database.init_db()
