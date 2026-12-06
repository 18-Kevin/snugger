"""Build a clean public source zip with no secrets or personal data.

Run from the project root:

    python scripts\\package_release.py

The zip contains the application, docs, tests and icons. It deliberately leaves
out virtual environments, config, data, profiles, logs, databases, downloaded
voices and anything that looks like a live credential.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"

INCLUDE_DIRS = ("snugger", "docs", "tests", "assets", "packaging")
INCLUDE_FILES = (
    "app.py",
    "requirements.txt",
    "requirements-owner.txt",
    "requirements-lock.txt",
    "README.md",
    "CHANGELOG.md",
    "LICENSE",
    "COPYRIGHT",
    "NOTICE",
    "SECURITY.md",
    ".gitignore",
    ".github/workflows/ci.yml",
    "scripts/make_assets.py",
    "scripts/lock_dependencies.py",
    "scripts/make_sbom.py",
    "scripts/package_release.py",
    "scripts/build_windows.py",
    "scripts/verify_windows.py",
)
EXCLUDE_PARTS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "config",
    "data",
    "profiles",
    "dist",
    "build",
    "assets/voices",
    ".pytest_cache",
    ".mypy_cache",
}
EXCLUDE_SUFFIXES = {
    ".pyc",
    ".pyo",
    ".db",
    ".db-shm",
    ".db-wal",
    ".log",
    ".onnx",
    ".onnx.json",
    ".zip",
    ".sha256",
    ".exe",
    ".dll",
    ".msi",
    ".pem",
    ".key",
    ".wav",
    ".mp3",
}
EXCLUDE_NAMES = {
    "secrets.dat",
    "settings.json",
    "snugger.db",
    "snugger.lock",
    ".env",
}
SECRET_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"sk-or-v1-[0-9A-Za-z]{20,}"),
    re.compile(r"sk-[0-9A-Za-z]{20,}"),
    re.compile(r"gh[pousr]_[0-9A-Za-z]{30,}"),
    re.compile(r"github_pat_[0-9A-Za-z_]{20,}"),
    re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


def version() -> str:
    text = (ROOT / "snugger" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return match.group(1) if match else "0.0.0"


def allowed(path: Path) -> bool:
    if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
        return False
    relative = path.relative_to(ROOT)
    normalized = relative.as_posix().lower()
    if normalized == "assets/voices" or normalized.startswith("assets/voices/"):
        return False
    parts = {part.lower() for part in relative.parts}
    if parts & EXCLUDE_PARTS:
        return False
    if relative.name.lower() in EXCLUDE_NAMES:
        return False
    if relative.suffix.lower() in EXCLUDE_SUFFIXES:
        return False
    if relative.name.lower().startswith(".env"):
        return False
    return True


def collect() -> list[Path]:
    files: list[Path] = []
    for name in INCLUDE_FILES:
        path = ROOT / name
        if path.is_file() and allowed(path):
            files.append(path)
    for folder in INCLUDE_DIRS:
        base = ROOT / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and allowed(path):
                files.append(path)
    return sorted(set(files))


def scan(files: list[Path]) -> None:
    findings: list[str] = []
    for path in files:
        if path.suffix.lower() not in {".py", ".md", ".txt", ".json", ".toml", ".yml", ".yaml", ".ps1"}:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                findings.append(str(path.relative_to(ROOT)))
                break
    if findings:
        raise SystemExit(
            "Refusing to package: possible live credential in "
            + ", ".join(findings)
        )


def build(zip_path: Path, files: list[Path]) -> str:
    digest = hashlib.sha256()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest = [
        f"Snugger {version()}",
        f"Built: {stamp}",
        "License: Snugger Proprietary License 1.1",
        "",
        "SHA-256  Size  Path",
    ]
    for path in files:
        data = path.read_bytes()
        digest.update(path.relative_to(ROOT).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(data)
        manifest.append(
            f"{hashlib.sha256(data).hexdigest()}  {len(data):>8}  "
            f"{path.relative_to(ROOT).as_posix()}"
        )
    manifest_text = "\n".join(manifest) + "\n"

    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
        archive.writestr("MANIFEST.txt", manifest_text)
    return hashlib.sha256(zip_path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DIST)
    args = parser.parse_args()
    out = args.out.resolve()
    files = collect()
    if not files:
        raise SystemExit("No files found to package.")
    scan(files)
    name = f"Snugger-{version()}-source.zip"
    zip_path = out / name
    checksum = build(zip_path, files)
    checksum_path = out / f"{name}.sha256"
    checksum_path.write_text(f"{checksum}  {name}\n", encoding="ascii")
    print(f"Wrote {zip_path}")
    print(f"Wrote {checksum_path}")
    print(f"{len(files)} files, {zip_path.stat().st_size / 1024:.1f} KiB")
    print(f"SHA-256 {checksum}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
