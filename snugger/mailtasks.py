"""Turn everyday email wording into a short list of possible tasks.

This is a local, deliberately conservative helper. It never creates a task by
itself and it never sends anything. The person chooses which suggestions to
keep in the mail screen.
"""

from __future__ import annotations

import re

ACTION_WORDS = (
    "please",
    "could you",
    "can you",
    "would you",
    "need to",
    "needs to",
    "must",
    "remember to",
    "don't forget",
    "do not forget",
    "deadline",
    "due",
    "by ",
    "before ",
    "send ",
    "review ",
    "sign ",
    "pay ",
    "book ",
    "confirm ",
    "reply",
    "follow up",
    "schedule ",
    "submit ",
    "complete ",
)

DEADLINE_RE = re.compile(
    r"\b(?:by|before|due|deadline(?:\s+is)?|on)\s+"
    r"(today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday|next\s+\w+|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|"
    r"oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?|"
    r"\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|"
    r"oct|nov|dec)[a-z]*|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)\b",
    re.I,
)


def _clean_line(value: str) -> str:
    text = re.sub(r"^\s*(?:[-*•‣]|\d+[.)])\s*", "", value)
    text = re.sub(r"\s+", " ", text).strip(" \t-–—")
    return text


def _looks_like_action(line: str) -> bool:
    lowered = line.lower()
    return any(word in lowered for word in ACTION_WORDS)


def extract_task_candidates(
    *,
    subject: str = "",
    body: str = "",
    limit: int = 6,
) -> list[str]:
    """Return short, human-readable task suggestions from one message."""
    text = re.sub(r"\r\n?", "\n", str(body or ""))
    # Quoted replies usually repeat the sender's own asks; the newest message
    # is enough for a first suggestion list.
    text = re.split(r"\n-{2,}\s*original message\s*-{2,}", text, flags=re.I)[0]
    lines = [_clean_line(line) for line in text.splitlines()]
    lines = [line for line in lines if 12 <= len(line) <= 260]
    suggestions: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if not _looks_like_action(line):
            continue
        lowered = line.lower()
        if line.endswith("?") and not (
            "please" in lowered
            or lowered.startswith(
                ("could you", "can you", "would you", "will you", "are you able")
            )
        ):
            # A bare question is usually information, not an errand. A direct
            # request such as "Could you review the draft?" still counts.
            continue
        title = line
        title = re.sub(r"^(?:hi|hello|dear)[^,]*,?\s*", "", title, flags=re.I)
        title = re.sub(
            r"^(?:please|kindly|could you|can you|would you|will you)\s+",
            "",
            title,
            flags=re.I,
        )
        title = title[:180].rstrip(" .,;:?")
        key = title.lower()
        if not title or key in seen:
            continue
        seen.add(key)
        suggestions.append(title)
        if len(suggestions) >= max(1, int(limit)):
            break
    if not suggestions:
        deadline = DEADLINE_RE.search(str(body or ""))
        base = str(subject or "").strip()
        if deadline and base and _looks_like_action(text):
            suggestions.append(f"Follow up: {base[:150]}")
    return suggestions


def deadline_phrase(text: str) -> str:
    match = DEADLINE_RE.search(str(text or ""))
    return match.group(0).strip() if match else ""
