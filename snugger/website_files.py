"""Inspect and export the files of a generated static website."""

from __future__ import annotations

import hashlib
import io
import re
from html.parser import HTMLParser
from typing import TypedDict
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

MAX_FILES = 5
MAX_FILE_CHARS = 16_000
MAX_PROJECT_CHARS = 32_000
_FILENAME = re.compile(r"[a-z][a-z0-9-]{0,35}\.(?:html|css|js|md)")
_WINDOWS_NAMES = {"aux", "con", "nul", "prn"}


def allowed_name(name: str) -> bool:
    return bool(_FILENAME.fullmatch(name)) and name.partition(".")[0] not in _WINDOWS_NAMES


class WebsiteCheck(TypedDict):
    page: str
    kind: str
    value: str


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: set[str] = set()
        self.ids: set[str] = set()
        self.duplicate_ids: set[str] = set()
        self.references: list[tuple[bool, str]] = []
        self.problems: set[str] = set()
        self.viewport = False
        self.title: list[str] = []
        self.main_text: list[str] = []
        self._in_title = False
        self._in_main = False
        self._hidden_text = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag)
        attributes = dict(attrs)
        if tag == "title":
            self._in_title = True
        if tag == "main":
            self._in_main = True
        if tag in {"script", "style", "template"}:
            self._hidden_text += 1
        identifier = attributes.get("id")
        if identifier:
            if identifier in self.ids:
                self.duplicate_ids.add(identifier)
            self.ids.add(identifier)
        if tag in {"base", "embed", "iframe", "object"}:
            self.problems.add(f"<{tag}> is outside the static project format.")
        if tag == "meta":
            if (attributes.get("http-equiv") or "").lower() == "refresh":
                self.problems.add("Remove automatic page redirects.")
            if (attributes.get("name") or "").lower() == "viewport":
                self.viewport = bool((attributes.get("content") or "").strip())
        if tag == "img" and "alt" not in attributes:
            self.problems.add("Include an alt attribute on each image.")
        if "srcset" in attributes:
            self.problems.add("Use a single local src instead of srcset.")
        for attr in ("href", "src", "poster", "action", "formaction", "xlink:href"):
            val = attributes.get(attr)
            if val:
                self.references.append((tag == "a" and attr == "href", val.strip()))

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if tag == "main":
            self._in_main = False
        if tag in {"script", "style", "template"}:
            self._hidden_text = max(0, self._hidden_text - 1)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title.append(data)
        if self._in_main and not self._hidden_text:
            self.main_text.append(data)


def _link_issue(
    current: str, is_anchor: bool, value: str, files: dict[str, str], pages: dict[str, _Page],
) -> str:
    try:
        if any(ord(char) < 32 for char in value):
            raise ValueError
        target = urlsplit(value)
    except ValueError:
        return "An HTML reference contains an invalid URL."
    if is_anchor and target.scheme == "https" and target.hostname and "@" not in target.netloc:
        return ""
    if target.scheme or target.netloc:
        return "Use bundled files for resources and HTTPS for external links."
    path = unquote(target.path).removeprefix("./") or current
    if path not in files:
        return f"Missing local reference {path[:80]!r}."
    if is_anchor and target.fragment and path in pages and unquote(target.fragment) not in pages[path].ids:
        return f"Missing page section {target.fragment[:80]!r} in {path}."
    return ""


def check_website(files: dict[str, str], checks: list[WebsiteCheck] | None = None) -> list[str]:
    """Check the entry page, HTML navigation and declared resource paths."""
    if not files or len(files) > MAX_FILES or "index.html" not in files:
        return ["Provide index.html and at most five files."]
    if any(not allowed_name(name) or not source.strip() for name, source in files.items()):
        return ["Use permitted flat filenames and provide nonempty content for every file."]
    if any(len(source) > MAX_FILE_CHARS for source in files.values()) or sum(map(len, files.values())) > MAX_PROJECT_CHARS:
        return ["Reduce the project to the permitted source size."]
    pages: dict[str, _Page] = {}
    findings: list[str] = []
    for name, source in files.items():
        if name.endswith(".html"):
            page = _Page()
            try:
                page.feed(source)
                page.close()
            except (ValueError, AssertionError):
                findings.append(f"{name} could not be parsed as HTML.")
            else:
                pages[name] = page

    for name, page in pages.items():
        problems = set(page.problems)
        if not {"html", "head", "body", "main"} <= page.tags:
            problems.add("Include html, head, body and main elements.")
        if not "".join(page.title).strip() or not page.viewport:
            problems.add("Include a title and responsive viewport metadata.")
        if page.duplicate_ids:
            problems.add("Use unique IDs on each page.")
        for is_anchor, value in page.references:
            problem = _link_issue(name, is_anchor, value, files, pages)
            if problem:
                problems.add(problem)
        findings.extend(f"{name} · {problem}" for problem in sorted(problems))
    for check in checks or ():
        name, kind, value = check["page"], check["kind"], check["value"]
        page = pages.get(name)
        if page is None:
            findings.append(f"{name} · Could not run its acceptance check.")
        elif kind == "section" and value not in page.ids:
            findings.append(f"{name} · Expected page section {value!r}.")
        elif kind == "text":
            normal = " ".join(value.casefold().split())
            actual = " ".join(" ".join(page.main_text).casefold().split())
            if normal not in actual:
                findings.append(f"{name} · Expected text {value!r} in the main content.")
    return findings[:12]


def website_zip(files: dict[str, str], checks: list[WebsiteCheck] | None = None) -> bytes:
    """Build an export with a SHA-256 manifest without writing project files."""
    if issues := check_website(files, checks):
        raise ValueError(issues[0])
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        checksums = []
        for name, text in sorted(files.items()):
            data = text.encode("utf-8")
            archive.writestr(name, data)
            checksums.append(f"{hashlib.sha256(data).hexdigest()}  {name}")
        archive.writestr("SHA256SUMS.txt", "\n".join(checksums) + "\n")
    return buffer.getvalue()
