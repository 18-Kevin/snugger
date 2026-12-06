"""Smoke-test the actual Windows executable and optionally its installer."""

from __future__ import annotations

import argparse
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile


def run(command: list[str], env: dict[str, str], timeout: int = 60) -> str:
    result = subprocess.run(
        command, env=env, capture_output=True, encoding="utf-8",
        errors="replace", timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"{Path(command[0]).name} exited with {result.returncode}\n"
            f"{result.stdout}\n{result.stderr}"
        )
    return result.stdout.strip()


def verify_executable(
    exe: Path, version: str, workspace: Path, env: dict[str, str],
    *, portable: bool = False,
) -> None:
    flags = ["--portable"] if portable else []
    prefix = [str(exe), *flags]
    if run([*prefix, "--version"], env) != f"Snugger {version}":
        raise RuntimeError(f"{exe} did not print the expected version.")
    diagnostics = workspace / f"diagnostics-{'portable' if portable else 'installed'}.zip"
    output = run([*prefix, "--diagnostics", str(diagnostics)], env)
    if "Diagnostics written to" not in output:
        raise RuntimeError("The frozen diagnostics command did not report its result.")
    with zipfile.ZipFile(diagnostics) as archive:
        if not {"summary.txt", "packages.txt", "log-tail.txt"} <= set(archive.namelist()):
            raise RuntimeError("The frozen diagnostics bundle is incomplete.")
        if archive.testzip():
            raise RuntimeError("The frozen diagnostics bundle is corrupt.")

    process = subprocess.Popen(prefix, env=env)
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"First launch exited with {process.returncode}.")
            attempt = subprocess.run(
                [*prefix, "--show"], env=env, timeout=15,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            if attempt.returncode == 0:
                print(f"Verified diagnostic output and first launch for {exe}")
                break
            time.sleep(1)
        else:
            raise RuntimeError("The running Snugger window never answered --show.")
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=15)


def verify_installer(installer: Path, version: str, workspace: Path, env: dict[str, str]) -> None:
    app_dir = workspace / "installed"
    silent = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
    setup = [str(installer), *silent, f"/DIR={app_dir}", "/TASKS="]
    run(setup, env, timeout=240)
    exe = app_dir / "Snugger.exe"
    verify_executable(exe, version, workspace, env)

    marker = Path(env["LOCALAPPDATA"]) / "Snugger" / "data" / "preservation-check.txt"
    marker.write_text("keep this user data", encoding="utf-8")
    database = marker.with_name("snugger.db")
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "INSERT INTO notes (title, body, created_at, updated_at) "
            "VALUES ('Preservation test', 'Keep this note', datetime('now'), datetime('now'))"
        )
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    original_database = database.read_bytes()
    run(setup, env, timeout=240)
    if (
        marker.read_text(encoding="utf-8") != "keep this user data"
        or database.read_bytes() != original_database
    ):
        raise RuntimeError("Reinstallation changed stored user data.")
    uninstallers = sorted(app_dir.glob("unins*.exe"))
    if len(uninstallers) != 1:
        raise RuntimeError("Expected exactly one Snugger uninstaller.")
    run([str(uninstallers[0]), *silent], env, timeout=180)
    if (
        exe.exists() or marker.read_text(encoding="utf-8") != "keep this user data"
        or database.read_bytes() != original_database
    ):
        raise RuntimeError("Silent uninstall did not preserve data and remove the app.")
    print("Verified installation, reinstallation and uninstall with user-data preservation.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portable", type=Path, required=True, help="path to Snugger.exe")
    parser.add_argument("--installer", type=Path, help="path to the setup executable")
    parser.add_argument("--version", required=True)
    options = parser.parse_args()
    if sys.platform != "win32":
        parser.error("The frozen smoke test requires Windows.")
    with tempfile.TemporaryDirectory(prefix="snugger-smoke-") as raw:
        workspace = Path(raw)
        env = dict(os.environ)
        env.pop("SNUGGER_HOME", None)
        env.pop("SNUGGER_PROFILE", None)
        env.pop("SNUGGER_PORTABLE_ROOT", None)
        env.update(
            LOCALAPPDATA=str(workspace / "local-app-data"),
            QT_QPA_PLATFORM="offscreen", SNUGGER_NO_HOTKEY="1",
        )
        portable = options.portable.resolve()
        copy = workspace / "portable"
        shutil.copytree(portable.parent, copy)
        verify_executable(copy / portable.name, options.version, workspace, env, portable=True)
        shutil.rmtree(copy)
        if options.installer:
            verify_installer(options.installer.resolve(), options.version, workspace, env)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
