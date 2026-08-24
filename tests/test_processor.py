from pathlib import Path
from unittest.mock import patch
import tempfile
import unittest
import sys
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("OPENAI_API_KEY", "")


class ProcessorTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        import database

        self.database = database
        self._orig = database.DATABASE_PATH
        database.DATABASE_PATH = Path(self.tmpdir.name) / "test.db"
        database.init_db()
        self.audio = Path(self.tmpdir.name) / "meeting.wav"
        self.audio.write_bytes(b"RIFF")
        database.create_meeting("m1", "Weekly", "weekly.wav", str(self.audio))

    def tearDown(self):
        self.database.DATABASE_PATH = self._orig
        self.tmpdir.cleanup()

    @patch("services.processor.analyze_transcript")
    @patch("services.processor.transcribe_audio")
    def test_successful_pipeline(self, transcribe, analyze):
        from services.processor import process_meeting

        transcribe.return_value = {
            "text": "We decided to postpone the launch. Alex will email the vendors by Thursday.",
            "segments": [{"start": 0, "end": 4, "text": "We decided to postpone the launch."}],
            "duration_seconds": 12,
        }
        analyze.return_value = {
            "meeting_title": "Launch delay",
            "executive_summary": "The team postponed the launch.",
            "key_points": ["Launch timing"],
            "decisions": ["Postpone the launch"],
            "action_items": [
                {
                    "task": "Email the vendors",
                    "owner": "Alex",
                    "deadline": "Thursday",
                    "priority": "high",
                    "evidence": "Alex will email the vendors by Thursday.",
                }
            ],
            "open_questions": [],
            "follow_up": "No follow-up was specified in the transcript.",
        }
        process_meeting("m1", str(self.audio), "weekly.wav")
        meeting = self.database.get_meeting("m1")
        self.assertEqual(meeting["status"], "completed")
        self.assertEqual(meeting["title"], "Launch delay")
        self.assertEqual(meeting["analysis"]["decisions"][0], "Postpone the launch")

    @patch("services.processor.transcribe_audio")
    def test_missing_key_message(self, transcribe):
        from services.errors import ConfigurationError
        from services.processor import process_meeting

        transcribe.side_effect = ConfigurationError(
            "MeetBrief needs an OpenAI API key before it can transcribe audio. "
            "Add OPENAI_API_KEY to your .env file and restart the server."
        )
        process_meeting("m1", str(self.audio), "weekly.wav")
        meeting = self.database.get_meeting("m1")
        self.assertEqual(meeting["status"], "failed")
        self.assertIn("OPENAI_API_KEY", meeting["error_message"])


if __name__ == "__main__":
    unittest.main()
