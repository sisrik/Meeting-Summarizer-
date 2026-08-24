import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from config import DATABASE_PATH, INSTANCE_DIR

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS meetings (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    original_filename TEXT,
    stored_path TEXT,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    stage TEXT,
    error_message TEXT,
    transcript TEXT,
    transcript_segments TEXT,
    analysis TEXT,
    duration_seconds REAL
);
"""


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def _connect():
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATABASE_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with _lock:
        conn = _connect()
        try:
            conn.execute(SCHEMA)
            conn.commit()
        finally:
            conn.close()


def _row_to_dict(row):
    if row is None:
        return None
    data = dict(row)
    data["transcript_segments"] = _decode_json(data.get("transcript_segments"), [])
    data["analysis"] = _decode_json(data.get("analysis"), None)
    return data


def _decode_json(value, default):
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def create_meeting(meeting_id, title, original_filename, stored_path):
    record = {
        "id": meeting_id,
        "title": title,
        "original_filename": original_filename,
        "stored_path": stored_path,
        "created_at": utc_now(),
        "status": "processing",
        "stage": "preparing",
        "error_message": None,
        "transcript": None,
        "transcript_segments": None,
        "analysis": None,
        "duration_seconds": None,
    }
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO meetings (
                    id, title, original_filename, stored_path, created_at,
                    status, stage, error_message, transcript, transcript_segments,
                    analysis, duration_seconds
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["id"],
                    record["title"],
                    record["original_filename"],
                    record["stored_path"],
                    record["created_at"],
                    record["status"],
                    record["stage"],
                    record["error_message"],
                    record["transcript"],
                    record["transcript_segments"],
                    record["analysis"],
                    record["duration_seconds"],
                ),
            )
            conn.commit()
        finally:
            conn.close()
    return get_meeting(meeting_id)


def list_meetings():
    with _lock:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT * FROM meetings ORDER BY created_at DESC"
            ).fetchall()
        finally:
            conn.close()
    return [_row_to_dict(row) for row in rows]


def get_meeting(meeting_id):
    with _lock:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT * FROM meetings WHERE id = ?", (meeting_id,)
            ).fetchone()
        finally:
            conn.close()
    return _row_to_dict(row)


ALLOWED_FIELDS = {
    "title",
    "original_filename",
    "stored_path",
    "status",
    "stage",
    "error_message",
    "transcript",
    "transcript_segments",
    "analysis",
    "duration_seconds",
}


def update_meeting(meeting_id, **fields):
    if not fields:
        return get_meeting(meeting_id)

    unknown = set(fields) - ALLOWED_FIELDS
    if unknown:
        raise ValueError(f"Unsupported meeting fields: {', '.join(sorted(unknown))}")

    encoded = dict(fields)
    if "transcript_segments" in encoded and not isinstance(encoded["transcript_segments"], str):
        encoded["transcript_segments"] = json.dumps(encoded["transcript_segments"])
    if "analysis" in encoded and not isinstance(encoded["analysis"], (str, type(None))):
        encoded["analysis"] = json.dumps(encoded["analysis"])

    assignments = ", ".join(f"{key} = ?" for key in encoded)
    values = list(encoded.values()) + [meeting_id]

    with _lock:
        conn = _connect()
        try:
            conn.execute(
                f"UPDATE meetings SET {assignments} WHERE id = ?",
                values,
            )
            conn.commit()
        finally:
            conn.close()
    return get_meeting(meeting_id)


def delete_meeting(meeting_id):
    meeting = get_meeting(meeting_id)
    if meeting is None:
        return None
    stored = meeting.get("stored_path")
    with _lock:
        conn = _connect()
        try:
            conn.execute("DELETE FROM meetings WHERE id = ?", (meeting_id,))
            conn.commit()
        finally:
            conn.close()
    if stored:
        path = Path(stored)
        if path.exists() and path.is_file():
            try:
                path.unlink()
            except OSError:
                pass
    return meeting
