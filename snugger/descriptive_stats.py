"""Local descriptive statistics for an explicitly written numeric series."""

from __future__ import annotations

import math
import re
import statistics
from fractions import Fraction

_REQUEST = re.compile(
    r"(?:(?:find|calculate|compute)\s+(?:the\s+)?)?"
    r"(?P<stat>mean|average|median|(?:sample|population) standard deviation|"
    r"(?:sample|population) variance|summari[sz]e data)\s+(?:of\s+)?(?P<series>.+)",
    re.I,
)
_NUMBER = r"[+-]?(?:\d{1,30}(?:\.\d{1,30})?|\.\d{1,30})(?:/[1-9]\d{0,29})?"
_SERIES = re.compile(rf"{_NUMBER}(?:\s*,\s*{_NUMBER})+")
_MAX_LENGTH = 3_200


def statistics_request(text: str) -> str | None:
    """Resolve named statistics over a bounded list of exact rational values."""
    if len(text) > _MAX_LENGTH:
        return None
    match = _REQUEST.fullmatch(text.strip().rstrip("?").rstrip())
    if match is None:
        return None
    series = match["series"].strip()
    if series.startswith("[") and series.endswith("]"):
        series = series[1:-1].strip()
    if not _SERIES.fullmatch(series):
        return None
    try:
        values = [Fraction(item.strip()) for item in series.split(",")]
    except (ArithmeticError, ValueError):
        return None
    name = match["stat"].casefold()
    count = len(values)
    if name in {"mean", "average"}:
        return f"**Mean: {statistics.mean(values)}**\n\nSum the values and divide by {count}."
    if name == "median":
        rule = "take the middle value" if count % 2 else "average the two middle values"
        return f"**Median: {statistics.median(values)}**\n\nSort the {count} values and {rule}."
    if name.startswith("summari"):
        return (
            f"**{count} values**\n\n"
            f"- Mean: {statistics.mean(values)}\n"
            f"- Median: {statistics.median(values)}\n"
            f"- Minimum: {min(values)}\n"
            f"- Maximum: {max(values)}"
        )
    sample = name.startswith("sample")
    variance = statistics.variance(values) if sample else statistics.pvariance(values)
    divisor = count - 1 if sample else count
    if name.endswith("variance"):
        return f"**{name.capitalize()}: {variance}**\n\nDivide squared deviations from the mean by {divisor}."
    return (
        f"**{name.capitalize()}: {_square_root(variance)}**\n\n"
        f"Take the square root of the variance ({variance}, divisor {divisor})."
    )


def _square_root(value: Fraction) -> str:
    numerator = math.isqrt(value.numerator)
    denominator = math.isqrt(value.denominator)
    if numerator * numerator == value.numerator and denominator * denominator == value.denominator:
        return str(Fraction(numerator, denominator))
    return f"√({value}) ≈ {math.sqrt(value):.8g}"
