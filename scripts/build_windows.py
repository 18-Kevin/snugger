"""Build the installed Windows application and optional installer.

    python scripts\\build_windows.py
    python scripts\\build_windows.py --installer
    python scripts\\build_windows.py --installer --no-zip

The public build needs no Python on the target machine. It explicitly excludes
Piper (GPL) and uses the Windows SAPI voice. Inno Setup 6.3 or newer is only
needed for ``--installer``; the portable folder and zip are built without it.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
APP_DIR = DIST / "Snugger"
VERSION_INFO = BUILD / "version_info.txt"
LICENSES = ROOT / "packaging" / "licenses"
DOCS = ROOT / "docs"
STAGED_DOCS = ("INSTALL.md", "PRIVACY.md", "PROVIDERS.md", "SECURITY.md", "ETHICS.md")


def version() -> str:
    text = (ROOT / "snugger" / "__init__.py").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("Could not read __version__ from snugger/__init__.py")


def version_parts(raw: str) -> tuple[int, int, int, int]:
    numbers = []
    for piece in raw.split(".")[:4]:
        digits = "".join(char for char in piece if char.isdigit())
        numbers.append(int(digits) if digits else 0)
    while len(numbers) < 4:
        numbers.append(0)
    return tuple(numbers[:4])  # type: ignore[return-value]


def version_info_text(raw: str) -> str:
    major, minor, patch, build = version_parts(raw)
    return f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({major}, {minor}, {patch}, {build}),
    prodvers=({major}, {minor}, {patch}, {build}),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '040904B0',
          [
            StringStruct('CompanyName', 'Snugger'),
            StringStruct('FileDescription', 'Snugger desktop assistant'),
            StringStruct('FileVersion', '{raw}'),
            StringStruct('InternalName', 'Snugger'),
            StringStruct('LegalCopyright', 'Copyright (c) 2026 Kevin. All rights reserved.'),
            StringStruct('OriginalFilename', 'Snugger.exe'),
            StringStruct('ProductName', 'Snugger'),
            StringStruct('ProductVersion', '{raw}')
          ]
        )
      ]
    ),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def write_version_info(raw: str) -> Path:
    BUILD.mkdir(parents=True, exist_ok=True)
    VERSION_INFO.write_text(version_info_text(raw), encoding="utf-8", newline="\n")
    return VERSION_INFO


def find_iscc() -> Path | None:
    found = shutil.which("iscc") or shutil.which("ISCC")
    if found:
        return Path(found)
    locations = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
    ]
    for location in locations:
        for directory in ("Inno Setup 7", "Inno Setup 6"):
            candidate = location / directory / "ISCC.exe"
            if candidate.is_file():
                return candidate
    return None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksum(path: Path) -> Path:
    target = path.with_name(path.name + ".sha256")
    target.write_text(f"{sha256(path)}  {path.name}\n", encoding="utf-8", newline="\n")
    return target


def stage_extras(app_dir: Path) -> None:
    """Ship the licence, notices and human docs with the program."""
    for name in ("LICENSE", "COPYRIGHT", "NOTICE", "SECURITY.md", "README.md"):
        source = ROOT / name
        if source.is_file():
            shutil.copy2(source, app_dir / name)
    target_docs = app_dir / "docs"
    target_docs.mkdir(parents=True, exist_ok=True)
    for name in STAGED_DOCS:
        source = DOCS / name
        if source.is_file():
            shutil.copy2(source, target_docs / name)
    target_licenses = app_dir / "licenses"
    target_licenses.mkdir(parents=True, exist_ok=True)
    for source in sorted(LICENSES.glob("*.txt")):
        shutil.copy2(source, target_licenses / source.name)
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.is_file():
        shutil.copy2(python_license, target_licenses / "PYTHON-2.0.txt")
    for line in (ROOT / "requirements-lock.txt").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#") or "==" not in line:
            continue
        name = line.partition("==")[0].strip()
        distribution = importlib.metadata.distribution(name)
        for entry in distribution.files or ():
            parts = entry.parts
            if len(parts) < 2 or not parts[0].endswith(".dist-info"):
                continue
            if parts[1] != "licenses" and not parts[1].upper().startswith(
                ("LICENSE", "COPYING", "NOTICE")
            ):
                continue
            source = distribution.locate_file(entry)
            if source.is_file():
                destination = target_licenses / "python-packages" / name / Path(*parts[1:])
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)


def check_piper_absent() -> None:
    """Never bundle the GPL voice engine into the public proprietary build."""
    try:
        import importlib.util
    except ImportError:  # pragma: no cover - always available
        return
    if importlib.util.find_spec("piper") is not None:
        print(
            "note: piper is installed in this venv; the public build excludes it."
        )


def run_pyinstaller() -> None:
    if not (ROOT / "packaging" / "snugger.spec").is_file():
        raise SystemExit("packaging/snugger.spec is missing.")
    if APP_DIR.exists():
        shutil.rmtree(APP_DIR)
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(DIST),
        "--workpath",
        str(BUILD / "pyinstaller"),
        str(ROOT / "packaging" / "snugger.spec"),
    ]
    print("Building with PyInstaller…")
    subprocess.run(command, cwd=ROOT, check=True)
    exe = APP_DIR / "Snugger.exe"
    if not exe.is_file():
        raise SystemExit("PyInstaller finished without dist\\Snugger\\Snugger.exe")
    stage_extras(APP_DIR)
    print(f"Application: {exe}")


def build_zip(raw: str) -> Path:
    target = DIST / f"Snugger-{raw}-windows-x64.zip"
    if target.exists():
        target.unlink()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(APP_DIR.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(DIST).as_posix())
    write_checksum(target)
    print(f"Portable zip: {target}")
    return target


def build_installer(raw: str) -> Path:
    compiler = find_iscc()
    if compiler is None:
        raise SystemExit(
            "Inno Setup 6.3 or newer was not found. Install it, or run without --installer."
        )
    command = [
        str(compiler),
        f"/DMyAppVersion={raw}",
        str(ROOT / "packaging" / "snugger.iss"),
    ]
    print(f"Building installer with {compiler}…")
    subprocess.run(command, cwd=ROOT, check=True)
    target = DIST / f"Snugger-{raw}-installer.exe"
    if not target.is_file():
        raise SystemExit("Inno Setup finished without the expected installer.")
    write_checksum(target)
    print(f"Installer: {target}")
    return target


def verify_no_piper(app_dir: Path) -> None:
    offenders = [
        path
        for path in app_dir.rglob("*")
        if path.is_file() and "piper" in path.name.lower()
    ]
    if offenders:
        sample = ", ".join(str(path.relative_to(app_dir)) for path in offenders[:5])
        raise SystemExit(f"Piper files leaked into the public build: {sample}")


def verify_clean_distribution(app_dir: Path) -> None:
    expected = {
        "_internal", "snugger.exe", "docs", "licenses",
        "license", "copyright", "notice", "security.md", "readme.md",
    }
    unexpected = sorted(path.name for path in app_dir.iterdir() if path.name.lower() not in expected)
    if unexpected:
        raise SystemExit("Unexpected items in the frozen app directory: " + ", ".join(unexpected))
    if any(path.is_symlink() or not path.resolve().is_relative_to(app_dir) for path in app_dir.rglob("*")):
        raise SystemExit("The frozen app directory contains a link or external file.")
    verify_no_piper(app_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--installer", action="store_true", help="also compile the Inno Setup installer"
    )
    parser.add_argument("--no-zip", action="store_true", help="skip the portable zip")
    parser.add_argument(
        "--skip-build", action="store_true", help="package an existing dist\\Snugger"
    )
    options = parser.parse_args(argv)

    if sys.platform != "win32":
        raise SystemExit("The Windows installer can only be built on Windows.")
    raw = version()
    DIST.mkdir(parents=True, exist_ok=True)
    write_version_info(raw)
    check_piper_absent()
    if not options.skip_build:
        run_pyinstaller()
    elif not (APP_DIR / "Snugger.exe").is_file():
        raise SystemExit("dist\\Snugger\\Snugger.exe is missing; run a full build.")
    verify_clean_distribution(APP_DIR)

    artifacts: list[Path] = [APP_DIR / "Snugger.exe"]
    if not options.no_zip:
        artifacts.append(build_zip(raw))
    if options.installer:
        artifacts.append(build_installer(raw))
    for path in artifacts:
        print(f"{sha256(path)}  {path.name}")
    print(
        json.dumps(
            {
                "version": raw,
                "artifacts": [
                    {"name": path.name, "sha256": sha256(path)}
                    for path in artifacts
                ],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
