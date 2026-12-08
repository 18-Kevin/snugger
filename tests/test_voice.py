from __future__ import annotations

import unittest
from unittest.mock import patch

from snugger.voice import tts


class VoiceFallbackTests(unittest.TestCase):
    def test_piper_is_optional(self) -> None:
        speaker = tts.Speaker(config=None)  # type: ignore[arg-type]
        with patch.object(tts, "_PIPER", False):
            self.assertFalse(tts.piper_available())
            ok, message = speaker.ensure_voice()
        self.assertTrue(ok)
        self.assertIn("Windows voice", message)

    def test_piper_is_detected_when_installed(self) -> None:
        with patch.object(tts, "_PIPER", True):
            self.assertTrue(tts.piper_available())

    def test_signature_tone_is_low_and_measured(self) -> None:
        self.assertEqual(tts.DEFAULT_STYLE, "signature")
        self.assertIn("signature", tts.STYLE_PRESETS)
        self.assertLess(tts._SAPI_PITCH["signature"], 0)
        self.assertLess(
            tts.STYLE_PRESETS["signature"]["pitch"],
            tts.STYLE_PRESETS["natural"]["pitch"],
        )


if __name__ == "__main__":
    unittest.main()
