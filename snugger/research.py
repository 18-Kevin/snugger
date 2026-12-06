"""Intent and storage conventions for source reports created in chat."""

RESEARCH_PREFIX = "Research with sources:"
REPORT_MARKER = "<!-- snugger:public-source-report -->\n"


def research_query(text: str) -> str | None:
    """Recognize an explicit, bounded public-web research request."""
    prefix, colon, remainder = text.strip().partition(":")
    if not colon or (prefix + colon).casefold() != RESEARCH_PREFIX.casefold():
        return None
    return remainder.strip()


def report_content(text: str) -> str:
    """Remove the provenance marker for display in the chat transcript."""
    return text.removeprefix(REPORT_MARKER)
