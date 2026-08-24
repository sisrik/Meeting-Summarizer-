import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class ConfigKeyLoadingTests(unittest.TestCase):
    def test_reads_key_from_dotenv_when_process_env_is_blank(self):
        import config

        previous = os.environ.pop("OPENAI_API_KEY", None)
        try:
            os.environ["OPENAI_API_KEY"] = ""
            key = config.get_openai_api_key()
            env_path = ROOT / ".env"
            if env_path.exists() and "OPENAI_API_KEY=" in env_path.read_text(encoding="utf-8"):
                self.assertTrue(key, "Expected .env OPENAI_API_KEY to be picked up when process env is blank")
            else:
                self.assertEqual(key, "")
        finally:
            if previous is None:
                os.environ.pop("OPENAI_API_KEY", None)
            else:
                os.environ["OPENAI_API_KEY"] = previous


if __name__ == "__main__":
    unittest.main()
