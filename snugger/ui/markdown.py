"""Render a safe, theme-aware subset of Markdown for chat bubbles.

Qt has a Markdown reader, but its HTML output is not safe to put straight into
a QLabel: raw HTML is interpreted and an image URL would be fetched by the
view. This module converts prose with Qt and builds fenced code blocks itself,
so no remote content is ever loaded and code can be highlighted without a
third-party package.
"""

from __future__ import annotations

import html
import re
from functools import lru_cache
from pathlib import PureWindowsPath

from PySide6.QtGui import QFont, QTextDocument

from .theme import BODY_FAMILY, MONO_FAMILY, PALETTE

_FENCE = re.compile(
    r"(?ms)^[ \t]*```([^\n`]*)\n(.*?)(?:^[ \t]*```[ \t]*$|\Z)"
)
_IMAGE = re.compile(
    r"!\[([^\]]*)\]\(\s*([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\s*\)"
)
_ANCHOR = re.compile(r"<a href=\"([^\"]*)\">(.*?)</a>", re.S)
_LINK_BLUE = re.compile(r"color:\s*#0000ff", re.I)
_MONO_SPAN = re.compile(
    r"<span style=\" font-family:'monospace';\">(.*?)</span>", re.S
)
_BODY = re.compile(r"<body[^>]*>(.*?)</body>", re.S)
_HEAD = re.compile(r"<head>.*?</head>", re.S)
_HEADING = re.compile(r"<h([1-6])([^>]*)>", re.I)
_FONT_SIZE = re.compile(
    r"font-size:\s*(xx-large|x-large|large|small|x-small)", re.I
)
_ATTACHMENT_MARKER = "\n\nThe user attached these local files:\n"
_ATTACHMENT_INSTRUCTION = "use the read_document tool"

_KEYWORDS = {
    "python": (
        "and as assert async await break class continue def del elif else "
        "except False finally for from global if import in is lambda None nonlocal "
        "not or pass raise return True try while with yield match case"
    ),
    "javascript": (
        "async await break case catch class const continue debugger default delete "
        "do else export extends false finally for from function get if import in "
        "instanceof let new null of return set static super switch this throw true "
        "try typeof undefined var void while with yield"
    ),
    "json": "true false null",
    "shell": (
        "case do done elif else esac fi for function if in select then time until "
        "while"
    ),
    "sql": (
        "select from where and or not null insert into update delete create table "
        "drop alter join left right inner outer on as group by order having limit "
        "offset distinct union all values primary key foreign references"
    ),
    "generic": (
        "break case catch class const continue default do else enum export extends "
        "false finally for function if import in interface let new null private "
        "protected public return static super switch this throw true try typeof var "
        "void while with yield"
    ),
}

_LANGUAGE_ALIASES = {
    "py": "python",
    "python3": "python",
    "js": "javascript",
    "jsx": "javascript",
    "ts": "javascript",
    "tsx": "javascript",
    "typescript": "javascript",
    "node": "javascript",
    "sh": "shell",
    "bash": "shell",
    "zsh": "shell",
    "ps1": "shell",
    "powershell": "shell",
    "cmd": "shell",
    "bat": "shell",
    "yml": "yaml",
    "md": "markdown",
    "htm": "html",
    "xml": "html",
    "svg": "html",
    "cs": "csharp",
    "c#": "csharp",
    "c++": "cpp",
}

_LANGUAGE_LABELS = {
    "python": "Python",
    "javascript": "JavaScript / TypeScript",
    "json": "JSON",
    "shell": "Shell",
    "sql": "SQL",
    "html": "HTML",
    "css": "CSS",
    "cpp": "C / C++",
    "csharp": "C#",
    "java": "Java",
    "go": "Go",
    "rust": "Rust",
    "yaml": "YAML",
    "markdown": "Markdown",
    "generic": "Code",
    "text": "Text",
}


def _language(raw: str) -> str:
    # An info string can carry a title after the language, e.g.
    # ```python title="example.py".
    value = (raw.strip().split() or [""])[0].lower().lstrip(".")
    value = _LANGUAGE_ALIASES.get(value, value)
    if value in _LANGUAGE_LABELS or value in {"generic"}:
        return value
    return "generic" if value else "text"


def _colour(name: str, fallback: str) -> str:
    return PALETTE.get(name, fallback)


def friendly_user_text(text: str) -> str:
    """Hide the attachment instructions Snugger adds to the model prompt.

    The stored message keeps the full local paths so follow-up turns can still
    use ``read_document``. The bubble and its copy button show the person's
    words plus the attachment names instead.
    """
    source = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if _ATTACHMENT_MARKER not in source:
        return source
    head, rest = source.split(_ATTACHMENT_MARKER, 1)
    names: list[str] = []
    for line in rest.splitlines():
        stripped = line.strip()
        if stripped.startswith("- "):
            raw = stripped[2:].strip().strip('"')
            if raw:
                names.append(PureWindowsPath(raw).name)
            continue
        if not stripped:
            continue
        if stripped.lower().startswith(_ATTACHMENT_INSTRUCTION):
            break
    if not names:
        return head.rstrip()
    return head.rstrip() + "\n\nAttached: " + ", ".join(names)


def _preserve_line_breaks(text: str) -> str:
    """Keep single newlines in a reply instead of joining them with spaces.

    CommonMark treats a lone newline as a soft break. Chat replies are written
    line-by-line, so mark those lines as hard breaks before Qt sees them.
    """
    lines = text.split("\n")
    for index in range(len(lines) - 1):
        current = lines[index]
        following = lines[index + 1]
        if current.strip() and following.strip() and not current.endswith("  "):
            lines[index] = current + "  "
    return "\n".join(lines)


def _tidy_headings(body: str) -> str:
    """Keep Markdown headings inside a bubble instead of poster-sized."""
    sizes = {
        "xx-large": "17px",
        "x-large": "16px",
        "large": "15px",
        "small": "11px",
        "x-small": "10px",
    }
    body = _FONT_SIZE.sub(
        lambda match: f"font-size:{sizes[match.group(1).lower()]}", body
    )

    def margins(match: re.Match[str]) -> str:
        attrs = match.group(2)
        attrs = attrs.replace("margin-top:0px;", "margin-top:8px;")
        attrs = attrs.replace("margin-bottom:0px;", "margin-bottom:3px;")
        return f"<h{match.group(1)}{attrs}>"

    return _HEADING.sub(margins, body)


def _prose_html(text: str) -> str:
    """Convert one prose segment with Qt, with raw HTML disabled.

    Escaping the angle brackets before Qt sees the Markdown means a model
    cannot smuggle an ``<img>`` or a tag into a reply. Markdown syntax still
    works because it uses punctuation, not raw tags.
    """
    # Never fetch remote images. Leave a plain note instead of a link so a
    # stray click cannot open the image URL either.
    cleaned = _IMAGE.sub(
        lambda m: f"Image: {m.group(1) or m.group(2)} (not loaded)", text
    )
    cleaned = _preserve_line_breaks(cleaned)
    cleaned = html.escape(cleaned, quote=False)
    document = QTextDocument()
    font = QFont(BODY_FAMILY)
    font.setPixelSize(13)
    document.setDefaultFont(font)
    document.setMarkdown(cleaned)
    output = document.toHtml()
    output = _HEAD.sub("", output)
    match = _BODY.search(output)
    body = match.group(1) if match else output

    # Qt colours links with the platform blue, which does not belong to the
    # cream/terracotta palette. Re-colour them and keep only safe schemes.
    body = _LINK_BLUE.sub(
        f"color:{_colour('accent_dark', '#8E4025')}", body
    )
    body = _ANCHOR.sub(_safe_anchor, body)
    body = _MONO_SPAN.sub(
        lambda m: (
            f"<span style=\"font-family:'{MONO_FAMILY}'; "
            f"color:{_colour('ink_soft', '#4E463C')};\">{m.group(1)}</span>"
        ),
        body,
    )
    return _tidy_headings(body).strip()


def _safe_anchor(match: re.Match[str]) -> str:
    href = html.unescape(match.group(1)).strip()
    label = match.group(2)
    if not re.match(r"^(https?://|mailto:)", href, re.I):
        return label
    return (
        f'<a href="{html.escape(href, quote=True)}" '
        f'style="color:{_colour("accent_dark", "#8E4025")}; '
        'text-decoration:none;">'
        f"{label}</a>"
    )


def _keywords(language: str) -> str:
    """Turn the keyword list into a regex alternation.

    The lists are stored space-separated for readability; regex needs an
    explicit ``|`` between alternatives.
    """
    return "|".join(_KEYWORDS.get(language, "").split())


def _token_pattern(language: str) -> re.Pattern[str] | None:
    if language == "html":
        return re.compile(r"(?P<tag></?[A-Za-z][^>]*>)")
    if language == "css":
        return re.compile(
            r"(?P<comment>/\*.*?\*/)|"
            r"(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')|"
            r"(?P<number>#[0-9A-Fa-f]{3,8}\b|\b\d+(?:\.\d+)?(?:px|rem|em|%|s|ms)?\b)|"
            r"(?P<keyword>@[A-Za-z-]+)",
            re.S,
        )
    if language == "json":
        return re.compile(
            r"(?P<string>\"(?:\\.|[^\"\\])*\")|"
            r"(?P<number>-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)|"
            r"(?P<keyword>\b(?:true|false|null)\b)"
        )
    if language == "python":
        return re.compile(
            r"(?P<comment>#.*?$)|"
            r"(?P<string>\"\"\".*?\"\"\"|'''.*?'''|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')|"
            r"(?P<number>\b\d+(?:\.\d+)?\b)|"
            r"(?P<keyword>\b(?:" + _keywords("python") + r")\b)",
            re.M | re.S,
        )
    if language == "javascript":
        return re.compile(
            r"(?P<comment>//.*?$|/\*.*?\*/)|"
            r"(?P<string>`(?:\\.|[^`\\])*`|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')|"
            r"(?P<number>\b\d+(?:\.\d+)?\b)|"
            r"(?P<keyword>\b(?:" + _keywords("javascript") + r")\b)",
            re.M | re.S,
        )
    if language == "shell":
        return re.compile(
            r"(?P<comment>#.*?$)|"
            r"(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')|"
            r"(?P<number>\b\d+(?:\.\d+)?\b)|"
            r"(?P<keyword>\b(?:" + _keywords("shell") + r")\b)",
            re.M,
        )
    if language == "sql":
        return re.compile(
            r"(?P<comment>--.*?$|/\*.*?\*/)|"
            r"(?P<string>'(?:''|[^'])*')|"
            r"(?P<number>\b\d+(?:\.\d+)?\b)|"
            r"(?P<keyword>\b(?:" + _keywords("sql") + r")\b)",
            re.M | re.S | re.I,
        )
    if language in {"generic", "text"}:
        return None
    return re.compile(
        r"(?P<comment>//.*?$|#.*?$|/\*.*?\*/)|"
        r"(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')|"
        r"(?P<number>\b\d+(?:\.\d+)?\b)|"
        r"(?P<keyword>\b(?:" + _keywords("generic") + r")\b)",
        re.M | re.S,
    )


_COLOUR_FOR = {
    "comment": ("muted", "#8A7F70"),
    "string": ("sage", "#6F8064"),
    "number": ("gold", "#B88B45"),
    "keyword": ("accent_dark", "#8E4025"),
    "tag": ("accent", "#B45632"),
}


def highlight_code(code: str, language: str = "") -> str:
    """Return escaped HTML for a fenced code block."""
    pattern = _token_pattern(language)
    if pattern is None:
        return html.escape(code, quote=False)

    parts: list[str] = []
    position = 0
    for match in pattern.finditer(code):
        if match.start() > position:
            parts.append(html.escape(code[position:match.start()], quote=False))
        token = html.escape(match.group(0), quote=False)
        kind = match.lastgroup or "keyword"
        role, fallback = _COLOUR_FOR.get(kind, ("ink", "#231F1A"))
        extra = " font-weight:600;" if kind == "keyword" else ""
        if kind == "comment":
            extra = " font-style:italic;"
        parts.append(
            f'<span style="color:{_colour(role, fallback)};{extra}">{token}</span>'
        )
        position = match.end()
    parts.append(html.escape(code[position:], quote=False))
    return "".join(parts)


def _code_html(language: str, code: str) -> str:
    label = _LANGUAGE_LABELS.get(language, language.title() or "Code")
    highlighted = highlight_code(code, language)
    return (
        f'<table width="100%" cellpadding="0" cellspacing="0" '
        f'style="margin:7px 0;">'
        f'<tr><td style="background-color:{_colour("card_alt", "#FBF7EF")}; '
        f'border:1px solid {_colour("line", "#E1D7C7")}; border-radius:8px; '
        'padding:8px 10px;">'
        f'<div style="color:{_colour("muted", "#8A7F70")}; '
        f'font-family:\'{BODY_FAMILY}\'; font-size:9px; margin-bottom:4px;">'
        f"{label}</div>"
        f'<pre style="margin:0; font-family:\'{MONO_FAMILY}\'; font-size:11px; '
        f'color:{_colour("ink", "#231F1A")}; white-space:pre-wrap;">'
        f"{highlighted}</pre>"
        "</td></tr></table>"
    )


def _render(text: str) -> str:
    source = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not source.strip():
        return ""
    pieces: list[str] = []
    position = 0
    for match in _FENCE.finditer(source):
        if match.start() > position:
            prose = _prose_html(source[position:match.start()])
            if prose:
                pieces.append(prose)
        language = _language(match.group(1))
        pieces.append(_code_html(language, match.group(2).rstrip("\n")))
        position = match.end()
    if position < len(source):
        prose = _prose_html(source[position:])
        if prose:
            pieces.append(prose)
    wrapper = (
        f'<div style="color:{_colour("ink", "#231F1A")}; '
        f'font-family:\'{BODY_FAMILY}\'; font-size:13px;">'
    )
    return wrapper + "".join(pieces) + "</div>"


@lru_cache(maxsize=128)
def _cached(text: str, palette_key: tuple[str, ...]) -> str:
    return _render(text)


def render_markdown(text: str) -> str:
    """Convert Markdown to safe HTML for a QLabel.

    The cache key includes the active palette so switching theme re-renders
    old bubbles with the new colours.
    """
    key = tuple(
        PALETTE.get(name, "")
        for name in (
            "ink",
            "ink_soft",
            "muted",
            "line",
            "card_alt",
            "accent",
            "accent_dark",
            "sage",
            "gold",
        )
    )
    return _cached((text or "").strip(), key)


def extract_code_blocks(text: str) -> list[tuple[str, str]]:
    """Return ``(language, code)`` for each fenced block in the source."""
    source = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    blocks: list[tuple[str, str]] = []
    for match in _FENCE.finditer(source):
        blocks.append((_language(match.group(1)), match.group(2).rstrip("\n")))
    return blocks


def has_code(text: str) -> bool:
    return bool(_FENCE.search((text or "").replace("\r\n", "\n")))
