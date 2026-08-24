import io
import json
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("OPENAI_API_KEY", "")


def make_wav_bytes(duration=0.2):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * int(16000 * duration))
    return buffer.getvalue()


class MeetBriefAppTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        tmp = Path(self.tmpdir.name)
        self.db_path = tmp / "test.db"
        self.upload_dir = tmp / "uploads"
        self.upload_dir.mkdir()

        import config
        import database
        import app as app_module

        self.config = config
        self.database = database
        self.app_module = app_module
        self._orig_db = database.DATABASE_PATH
        self._orig_uploads = config.UPLOAD_DIR
        database.DATABASE_PATH = self.db_path
        config.UPLOAD_DIR = self.upload_dir
        database.init_db()
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.database.DATABASE_PATH = self._orig_db
        self.config.UPLOAD_DIR = self._orig_uploads
        self.tmpdir.cleanup()

    def test_homepage_loads(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"MeetBrief", response.data)

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["ok"])

    def test_empty_history(self):
        response = self.client.get("/api/meetings")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["meetings"], [])

    def test_missing_meeting(self):
        response = self.client.get("/api/meetings/does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertIn("could not be found", response.get_json()["error"]["message"])

    def test_empty_file_rejected(self):
        response = self.client.post(
            "/api/meetings",
            data={"audio": (io.BytesIO(b""), "silence.wav")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "empty_file")

    def test_unsupported_file_rejected(self):
        response = self.client.post(
            "/api/meetings",
            data={"audio": (io.BytesIO(b"not audio"), "notes.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "unsupported_type")

    def test_missing_file_rejected(self):
        response = self.client.post("/api/meetings")
        self.assertEqual(response.status_code, 400)

    @patch("app.process_meeting")
    def test_valid_audio_enters_pipeline(self, process_meeting):
        wav = make_wav_bytes()
        response = self.client.post(
            "/api/meetings",
            data={"audio": (io.BytesIO(wav), "standup.wav")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 202)
        meeting = response.get_json()["meeting"]
        self.assertEqual(meeting["status"], "processing")
        self.assertTrue(process_meeting.called)
        stored = self.database.get_meeting(meeting["id"])
        self.assertIsNotNone(stored)
        self.assertTrue(Path(stored["stored_path"]).exists())

    def test_history_and_delete(self):
        created = self.database.create_meeting(
            "abc123",
            "Sprint review",
            "review.mp3",
            str(self.upload_dir / "abc123.mp3"),
        )
        Path(created["stored_path"]).write_bytes(b"x")
        self.database.update_meeting(
            "abc123",
            status="completed",
            stage="completed",
            transcript="We decided to ship on Friday. Priya will send the notes.",
            analysis={
                "meeting_title": "Sprint review",
                "executive_summary": "The team agreed to ship on Friday.",
                "key_points": ["Release timing"],
                "decisions": ["Ship on Friday"],
                "action_items": [
                    {
                        "task": "Send the notes",
                        "owner": "Priya",
                        "deadline": "Not specified",
                        "priority": "medium",
                        "evidence": "Priya will send the notes",
                    }
                ],
                "open_questions": [],
                "follow_up": "No follow-up was specified in the transcript.",
            },
        )
        listed = self.client.get("/api/meetings").get_json()["meetings"]
        self.assertEqual(len(listed), 1)
        detail = self.client.get("/api/meetings/abc123")
        self.assertEqual(detail.status_code, 200)
        export = self.client.get("/api/meetings/abc123/export")
        self.assertEqual(export.status_code, 200)
        self.assertIn(b"Ship on Friday", export.data)
        deleted = self.client.delete("/api/meetings/abc123")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get("/api/meetings/abc123").status_code, 404)

    def test_export_not_ready(self):
        self.database.create_meeting("queued1", "Draft", "a.wav", str(self.upload_dir / "a.wav"))
        response = self.client.get("/api/meetings/queued1/export")
        self.assertEqual(response.status_code, 409)


class AnalysisParsingTests(unittest.TestCase):
    def test_normalizes_unknown_owner_and_deadline(self):
        from services.summarization import normalize_analysis

        result = normalize_analysis(
            {
                "meeting_title": "Budget review",
                "executive_summary": "The group discussed the Q3 budget.",
                "key_points": ["Budget"],
                "decisions": ["Keep the current vendor"],
                "action_items": [
                    {
                        "task": "Share the spreadsheet",
                        "owner": "unknown",
                        "deadline": "n/a",
                        "priority": "urgent",
                        "evidence": "Can someone share the spreadsheet?",
                    }
                ],
                "open_questions": ["When is finance available?"],
                "follow_up": "",
            }
        )
        item = result["action_items"][0]
        self.assertEqual(item["owner"], "Unassigned")
        self.assertEqual(item["deadline"], "Not specified")
        self.assertEqual(item["priority"], "medium")

    def test_malformed_json_is_rejected(self):
        from services.errors import AnalysisError
        from services.summarization import parse_analysis_payload

        with self.assertRaises(AnalysisError):
            parse_analysis_payload("this is not json")

    def test_json_embedded_in_text(self):
        from services.summarization import parse_analysis_payload

        payload = parse_analysis_payload('prefix {"meeting_title": "OK", "x": 1} suffix')
        self.assertEqual(payload["meeting_title"], "OK")


if __name__ == "__main__":
    unittest.main()
