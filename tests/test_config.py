import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_automation.config import load_dotenv


class LoadDotenvTests(unittest.TestCase):
    def test_loads_comments_quotes_and_export_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            env_path.write_text(
                "\n".join(
                    [
                        "# local settings",
                        "MODEL_NAME=deepseek-chat",
                        "export MODEL_API_KEY='test-key'",
                        'CUSTOM_VALUE="hello world"',
                    ]
                ),
                encoding="utf-8",
            )

            with patch.dict(os.environ, {}, clear=True):
                load_dotenv(env_path)

                self.assertEqual(os.environ["MODEL_NAME"], "deepseek-chat")
                self.assertEqual(os.environ["MODEL_API_KEY"], "test-key")
                self.assertEqual(os.environ["CUSTOM_VALUE"], "hello world")

    def test_existing_environment_variable_takes_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            env_path.write_text("MODEL_API_KEY=file-key\n", encoding="utf-8")

            with patch.dict(os.environ, {"MODEL_API_KEY": "real-env-key"}, clear=True):
                load_dotenv(env_path)

                self.assertEqual(os.environ["MODEL_API_KEY"], "real-env-key")

    def test_missing_file_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            load_dotenv(Path(directory) / "missing.env")


if __name__ == "__main__":
    unittest.main()
