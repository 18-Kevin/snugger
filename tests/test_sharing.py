from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from snugger.safety import SafetyError
from snugger.tools.files import prepare_share_copy


class SharingTests(unittest.TestCase):
    def test_share_copy_never_overwrites_an_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "holiday.jpg"
            source.write_text("original photo", encoding="utf-8")
            shared = root / "Shared"
            shared.mkdir()
            existing = shared / "holiday.jpg"
            existing.write_text("keep this copy", encoding="utf-8")

            with patch(
                "snugger.tools.files.resolve_read_path", return_value=source
            ), patch(
                "snugger.tools.files.resolve_write_path", return_value=shared
            ):
                message = prepare_share_copy({"path": str(source)}, None)  # type: ignore[arg-type]

            self.assertIn("Made a shareable copy", message)
            self.assertEqual(existing.read_text(encoding="utf-8"), "keep this copy")
            copies = [path for path in shared.iterdir() if path != existing]
            self.assertEqual(len(copies), 1)
            self.assertEqual(copies[0].read_text(encoding="utf-8"), "original photo")

    def test_share_copy_refuses_credential_files(self) -> None:
        with self.assertRaises(SafetyError):
            prepare_share_copy(
                {"path": str(Path.home() / "Downloads" / ".env")},
                None,  # type: ignore[arg-type]
            )

    def test_share_copy_refuses_paths_outside_the_allowed_folders(self) -> None:
        with self.assertRaises(SafetyError):
            prepare_share_copy(
                {"path": str(Path.home() / ".ssh" / "id_ed25519")},
                None,  # type: ignore[arg-type]
            )


if __name__ == "__main__":
    unittest.main()
