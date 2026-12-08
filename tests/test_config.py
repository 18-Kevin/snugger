from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from snugger.config import Config


@unittest.skipUnless(sys.platform == "win32", "DPAPI is Windows-only")
class ConfigTests(unittest.TestCase):
    def test_new_profiles_use_the_signature_tone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(config_dir=Path(tmp))
            self.assertEqual(config.get("voice_style"), "signature")
            self.assertEqual(config.get("mission_max_tasks"), 6)
            self.assertEqual(config.get("mission_max_calls"), 24)

    def test_settings_and_secrets_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = Config(config_dir=root)
            config.update({"user_name": "Alex", "voice_style": "warm"})
            config.set_secret("gemini_api_key", "sk-test-value-1234")
            config.set_secret("email_password", "app-password-5678")

            reopened = Config(config_dir=root)
            self.assertEqual(reopened.get("user_name"), "Alex")
            self.assertEqual(reopened.get("voice_style"), "warm")
            self.assertEqual(reopened.secret("gemini_api_key"), "sk-test-value-1234")
            self.assertEqual(reopened.secret("email_password"), "app-password-5678")
            self.assertTrue(reopened.has_secret("gemini_api_key"))
            self.assertTrue(reopened.masked_secret("gemini_api_key").endswith("1234"))

            settings = (root / "settings.json").read_text(encoding="utf-8")
            self.assertNotIn("sk-test-value-1234", settings)
            secrets = (root / "secrets.dat").read_bytes()
            self.assertNotIn(b"sk-test-value-1234", secrets)
            self.assertNotIn(b"app-password-5678", secrets)

            redacted = reopened.export_redacted()
            self.assertEqual(redacted["secrets"]["gemini_api_key"], "set")

            reopened.clear_secret("gemini_api_key")
            self.assertFalse(reopened.has_secret("gemini_api_key"))

    def test_empty_secret_file_is_removed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = Config(config_dir=root)
            config.set_secret("gemini_api_key", "temporary")
            path = root / "secrets.dat"
            self.assertTrue(path.exists())
            config.clear_secret("gemini_api_key")
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
