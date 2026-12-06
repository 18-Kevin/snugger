"""Distribution checks: installed paths, launch commands and support bundles."""

from __future__ import annotations

import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from app import _apply_portable, _extract_diagnostics
from snugger.diagnostics import (
    collect_diagnostics,
    database_counts,
    packages_text,
    redact,
)
from snugger.paths import PORTABLE_ROOT_ENV, PROJECT_ROOT, app_home, profiles_dir
from snugger.startup import launch_command
from snugger.store import Store


class FrozenPathTests(unittest.TestCase):
    LOCAL = {"LOCALAPPDATA": r"C:\Users\Test\AppData\Local"}

    def test_source_runs_stay_next_to_the_project(self) -> None:
        self.assertEqual(app_home("main", frozen=False, env={}), PROJECT_ROOT)
        self.assertEqual(
            app_home("second", frozen=False, env={}),
            PROJECT_ROOT / "profiles" / "second",
        )
        self.assertEqual(profiles_dir(frozen=False, env={}), PROJECT_ROOT / "profiles")

    def test_installed_runs_use_local_appdata(self) -> None:
        root = Path(self.LOCAL["LOCALAPPDATA"]) / "Snugger"
        self.assertEqual(app_home("main", frozen=True, env=self.LOCAL), root)
        self.assertEqual(
            app_home("second", frozen=True, env=self.LOCAL),
            root / "profiles" / "second",
        )
        self.assertEqual(profiles_dir(frozen=True, env=self.LOCAL), root / "profiles")

    def test_explicit_home_wins_over_frozen_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp).resolve()
            self.assertEqual(
                app_home(
                    "main",
                    frozen=True,
                    env={"LOCALAPPDATA": tmp, "SNUGGER_HOME": tmp},
                ),
                target,
            )

    def test_unsafe_profile_name_is_cleaned(self) -> None:
        self.assertEqual(
            app_home("../bad name!", frozen=False, env={}),
            PROJECT_ROOT / "profiles" / "badname",
        )


class LaunchCommandTests(unittest.TestCase):
    def test_source_command_uses_pythonw_and_app_py(self) -> None:
        target, arguments, workdir = launch_command(
            "second",
            frozen=False,
            executable=Path(r"C:\Python\pythonw.exe"),
            project_root=Path(r"C:\Apps\Snugger"),
        )
        self.assertEqual(target, r"C:\Python\pythonw.exe")
        self.assertIn("app.py", arguments)
        self.assertIn("--profile second", arguments)
        self.assertEqual(workdir, r"C:\Apps\Snugger")

    def test_installed_command_is_the_executable_itself(self) -> None:
        exe = Path(r"C:\Users\Test\AppData\Local\Programs\Snugger\Snugger.exe")
        target, arguments, workdir = launch_command(
            "main", frozen=True, executable=exe
        )
        self.assertEqual(target, str(exe))
        self.assertEqual(arguments, "")
        self.assertEqual(workdir, str(exe.parent))

    def test_installed_command_keeps_named_profiles(self) -> None:
        exe = Path(r"C:\Apps\Snugger\Snugger.exe")
        _target, arguments, _workdir = launch_command(
            "second", frozen=True, executable=exe
        )
        self.assertEqual(arguments, "--profile second")


class CommandLineTests(unittest.TestCase):
    def test_diagnostics_accepts_an_optional_path(self) -> None:
        rest, output = _extract_diagnostics(["--diagnostics", "C:\\tmp\\a.zip"])
        self.assertEqual(rest, [])
        self.assertEqual(output, "C:\\tmp\\a.zip")
        rest, output = _extract_diagnostics(["--diagnostics", "--show"])
        self.assertEqual(rest, ["--show"])
        self.assertEqual(output, "")
        rest, output = _extract_diagnostics(["app.py"])
        self.assertEqual(rest, ["app.py"])
        self.assertIsNone(output)

    def test_portable_uses_separate_profile_data_and_preserves_override(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            rest = _apply_portable(["--portable", "--show"])
            self.assertEqual(rest, ["--show"])
            self.assertEqual(os.environ.get(PORTABLE_ROOT_ENV), str(PROJECT_ROOT))
            self.assertEqual(app_home("main", frozen=True), PROJECT_ROOT)
            self.assertEqual(app_home("studio", frozen=True), PROJECT_ROOT / "profiles/studio")
            self.assertEqual(profiles_dir(frozen=True), PROJECT_ROOT / "profiles")
            self.assertEqual(
                launch_command("studio", frozen=True)[1],
                "--portable --profile studio",
            )
            os.environ["SNUGGER_HOME"] = r"C:\chosen"
            _apply_portable(["--portable"])
            self.assertEqual(os.environ["SNUGGER_HOME"], r"C:\chosen")


class RedactionTests(unittest.TestCase):
    def test_keys_emails_and_home_paths_are_removed(self) -> None:
        gemini = "AIza" + "A" * 35
        openai = "sk-" + "b" * 32
        text = (
            f"{gemini}\n{openai}\nperson@example.com\n"
            f"{Path.home()}\\Documents\\note.txt\npassword=hunter2\n"
        )
        cleaned = redact(text)
        self.assertNotIn(gemini, cleaned)
        self.assertNotIn(openai, cleaned)
        self.assertNotIn("person@example.com", cleaned)
        self.assertNotIn("hunter2", cleaned)
        self.assertNotIn(str(Path.home()), cleaned)
        self.assertIn("<user", cleaned)


class DiagnosticsBundleTests(unittest.TestCase):
    def test_bundle_contains_summary_but_never_a_secret(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "snugger.log"
            token = "AIza" + "Z" * 35
            log.write_text(
                f"starting\nAuthorization: Bearer abcdef123456\n"
                f"mail person@example.com\n{token}\n",
                encoding="utf-8",
            )
            target = collect_diagnostics(
                root / "bundle.zip",
                None,
                db_path=root / "missing.db",
                log_paths=[log],
                packages=[("demo-package", "1.2.3")],
            )
            self.assertEqual(target.suffix, ".zip")
            with zipfile.ZipFile(target) as archive:
                names = set(archive.namelist())
                self.assertEqual(
                    names, {"summary.txt", "packages.txt", "log-tail.txt"}
                )
                body = "\n".join(
                    archive.read(name).decode("utf-8") for name in names
                )
                self.assertNotIn(token, body)
                self.assertNotIn("person@example.com", body)
                self.assertNotIn("Bearer abcdef123456", body)
                self.assertIn("demo-package==1.2.3", body)
                self.assertIn("Snugger diagnostics", body)

    def test_database_counts_do_not_read_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "counts.db")
            try:
                store.add_task("Water the plants")
                store.log_activity("task", "added a task")
                counts = database_counts(store.db_path)
            finally:
                store.close()
            self.assertEqual(counts.get("tasks"), 1)
            self.assertEqual(counts.get("activity"), 1)
            self.assertEqual(counts.get("messages"), 0)

    def test_package_text_is_sorted_and_exact(self) -> None:
        text = packages_text([("Beta", "2"), ("alpha", "1")])
        self.assertEqual(text, "Beta==2\nalpha==1\n")


if __name__ == "__main__":
    unittest.main()
