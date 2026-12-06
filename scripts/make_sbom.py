"""Write a CycloneDX SBOM for the shipped Python runtime.

    python scripts\\make_sbom.py
    python scripts\\make_sbom.py --output dist\\custom-sbom.json
    python scripts\\make_sbom.py --merged dist\\sbom-python.json dist\\sbom-qt.json

The component list follows ``requirements-lock.txt``, so the document describes
the same versions the installer is built from rather than whatever happens to be
installed on the build machine. The merged form accepts several CycloneDX files
(for example, separate Python and Qt reports) and writes one deduplicated BOM.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "requirements-lock.txt"


def _version() -> str:
    text = (ROOT / "snugger" / "__init__.py").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "0.0.0"


def _lock_packages() -> list[tuple[str, str]]:
    packages: list[tuple[str, str]] = []
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "==" not in text:
            continue
        name, version = text.split("==", 1)
        packages.append((name.strip(), version.strip()))
    return packages


def _licence(name: str) -> list[dict]:
    try:
        metadata = importlib.metadata.metadata(name)
    except importlib.metadata.PackageNotFoundError:
        return []
    expression = str(metadata.get("License-Expression") or "").strip()
    if expression:
        return [{"expression": expression}]
    license_text = str(metadata.get("License") or "").strip()
    if license_text and license_text.upper() not in {"UNKNOWN", "NONE"}:
        short = " ".join(license_text.split())
        return [{"license": {"name": short[:200]}}]
    classifiers = metadata.get_all("Classifier") or []
    for classifier in classifiers:
        if classifier.startswith("License :: "):
            return [{"license": {"name": classifier.rsplit(" :: ", 1)[-1]}}]
    return []


def component(name: str, version: str, *, kind: str = "library") -> dict:
    key = canonicalize_name(name)
    body = {
        "type": kind,
        "name": name,
        "version": version,
        "purl": f"pkg:pypi/{key}@{version}",
    }
    licences = _licence(name)
    if licences:
        body["licenses"] = licences
    return body


def build() -> dict:
    version = _version()
    components = [component(name, value) for name, value in _lock_packages()]
    components.append(
        {
            "type": "platform",
            "name": "Python",
            "version": sys.version.split()[0],
            "purl": f"pkg:generic/python@{sys.version.split()[0]}",
        }
    )
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
            "tools": {
                "components": [
                    {
                        "type": "application",
                        "name": "scripts/make_sbom.py",
                        "version": version,
                    }
                ]
            },
            "component": {
                "type": "application",
                "name": "Snugger",
                "version": version,
                "licenses": [{"license": {"name": "Proprietary"}}],
            },
        },
        "components": sorted(components, key=lambda item: item["name"].lower()),
    }


def merge(paths: list[Path]) -> dict:
    if not paths:
        raise SystemExit("No SBOM files were given to --merged.")
    documents = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    for document in documents:
        if document.get("bomFormat") != "CycloneDX":
            raise SystemExit("Every merged file must be CycloneDX JSON.")
    root = documents[0]
    seen: set[tuple[str, str]] = set()
    merged: list[dict] = []
    for document in documents:
        for item in document.get("components", []):
            key = (str(item.get("name")), str(item.get("version")))
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
    root["components"] = sorted(merged, key=lambda item: str(item.get("name")).lower())
    root["serialNumber"] = f"urn:uuid:{uuid.uuid4()}"
    root["metadata"]["timestamp"] = (
        datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )
    return root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--merged", nargs="+", type=Path)
    options = parser.parse_args(argv)

    if options.merged:
        document = merge(options.merged)
        target = options.output or (ROOT / "dist" / f"Snugger-{_version()}-sbom.json")
    else:
        document = build()
        target = options.output or (
            ROOT / "dist" / f"Snugger-{_version()}-sbom.cdx.json"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Wrote {target} ({len(document.get('components', []))} components).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
