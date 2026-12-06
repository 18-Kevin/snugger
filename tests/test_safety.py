from __future__ import annotations

import tempfile
import unittest
from pathlib import Path, PureWindowsPath

from snugger.config import Config
from snugger.knownfolders import desktop, documents
from snugger.safety import (
    Risk,
    SafetyError,
    SafetyGate,
    _check_parts,
    redact_args,
    resolve_read_path,
    resolve_write_path,
)
from snugger.startup import desktop_shortcut_path
from snugger.store import Store
from snugger.tools.base import ToolSpec


def _spec(name: str, risk: Risk = Risk.SAFE) -> ToolSpec:
    return ToolSpec(
        name=name,
        description=f"Test action {name}",
        parameters={"type": "object", "properties": {}},
        handler=lambda _args, _ctx: "ok",
        risk=risk,
    )


class SafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.config = Config(config_dir=root / "config")
        self.store = Store(root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_blocked_credential_folder(self) -> None:
        with self.assertRaises(SafetyError):
            resolve_read_path(Path.home() / ".ssh" / "id_rsa")

    def test_the_apps_own_local_appdata_folder_is_allowed(self) -> None:
        # An installed build stores its data under AppData\Local\Snugger. The
        # folder-name deny list must not block the application's own data.
        _check_parts(
            PureWindowsPath(r"C:\Users\Test\AppData\Local\Snugger\data\notes\memo.txt")
        )
        with self.assertRaises(SafetyError):
            _check_parts(
                PureWindowsPath(r"C:\Users\Test\AppData\Roaming\vendor\credentials\token.txt")
            )

    def test_blocked_key_suffix(self) -> None:
        with self.assertRaises(SafetyError):
            resolve_read_path(Path.home() / "Documents" / "private.pem")

    def test_blocked_secret_file_name(self) -> None:
        with self.assertRaises(SafetyError):
            resolve_read_path(Path.home() / "Documents" / "api_keys.json")
        with self.assertRaises(SafetyError):
            resolve_read_path(Path.home() / "Documents" / ".env")
        with self.assertRaises(SafetyError):
            resolve_read_path(Path.home() / "Downloads" / "atlas-credentials.env")

    def test_write_outside_allowed_folder(self) -> None:
        with self.assertRaises(SafetyError):
            resolve_write_path(Path.home() / "Desktop" / "escape.txt")

    def test_write_defaults_to_documents_snugger(self) -> None:
        path = resolve_write_path("notes.txt")
        self.assertEqual(path.name, "notes.txt")
        self.assertEqual(path.parent.name, "Snugger")
        self.assertEqual(path.parent.parent, documents())

    def test_relative_known_folder_is_resolved(self) -> None:
        self.assertEqual(
            resolve_read_path("Documents/note.txt"),
            (documents() / "note.txt").resolve(),
        )
        self.assertEqual(
            resolve_read_path("Desktop/note.txt"),
            (desktop() / "note.txt").resolve(),
        )

    def test_shortcut_uses_the_real_desktop(self) -> None:
        self.assertEqual(desktop_shortcut_path().parent, desktop())

    def test_redaction(self) -> None:
        clean = redact_args({"password": "hunter2", "query": "x" * 300})
        self.assertEqual(clean["password"], "••••")
        self.assertLessEqual(len(clean["query"]), 241)

    def test_blocked_risk_never_runs(self) -> None:
        gate = SafetyGate(self.config, self.store)
        decision = gate.authorize(_spec("wipe_disk", Risk.BLOCKED), {})
        self.assertFalse(decision.allowed)

    def test_safe_action_runs(self) -> None:
        gate = SafetyGate(self.config, self.store)
        self.assertTrue(gate.authorize(_spec("read_time"), {}).allowed)

    def test_ask_requires_a_yes(self) -> None:
        gate = SafetyGate(self.config, self.store, confirmer=lambda _t, _d: False)
        self.assertFalse(gate.authorize(_spec("close_app", Risk.ASK), {}).allowed)
        gate.set_confirmer(lambda _t, _d: True)
        self.assertTrue(gate.authorize(_spec("close_app", Risk.ASK), {}).allowed)

    def test_ask_without_a_window_is_denied(self) -> None:
        gate = SafetyGate(self.config, self.store)
        self.assertFalse(gate.authorize(_spec("close_app", Risk.ASK), {}).allowed)

    def test_strict_mode_asks_before_safe_actions(self) -> None:
        self.config.set("confirm_actions", "all")
        gate = SafetyGate(self.config, self.store, confirmer=lambda _t, _d: False)
        self.assertFalse(gate.authorize(_spec("read_time"), {}).allowed)
        gate.set_confirmer(lambda _t, _d: True)
        self.assertTrue(gate.authorize(_spec("read_time"), {}).allowed)

    def test_close_window_is_off_before_asking(self) -> None:
        calls: list[bool] = []

        def confirmer(_title: str, _detail: str) -> bool:
            calls.append(True)
            return True

        gate = SafetyGate(self.config, self.store, confirmer=confirmer)
        decision = gate.authorize(_spec("close_window", Risk.ASK), {"title": "Notes"})
        self.assertFalse(decision.allowed)
        self.assertEqual(calls, [])

    def test_send_email_is_off_by_default(self) -> None:
        calls: list[bool] = []

        def confirmer(_title: str, _detail: str) -> bool:
            calls.append(True)
            return True

        gate = SafetyGate(self.config, self.store, confirmer=confirmer)
        decision = gate.authorize(_spec("send_email", Risk.ASK), {})
        self.assertFalse(decision.allowed)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
