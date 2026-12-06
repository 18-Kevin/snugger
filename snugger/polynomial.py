"""Exact single-variable calculus using a restricted expression grammar."""

from __future__ import annotations

import ast
import operator
import re
from fractions import Fraction

Polynomial = tuple[Fraction, ...]
MAX_DEGREE = 24
MAX_COEFFICIENT_BITS = 512

_DERIVATIVE = re.compile(
    r"(?:differentiate\s+|(?:find\s+the\s+)?derivative\s+of\s+)"
    r"(?P<expression>.+?)(?:\s+with respect to x)?", re.I,
)
_INTEGRAL = re.compile(
    r"(?:integrate\s+|(?:find\s+the\s+)?integral\s+of\s+)"
    r"(?P<expression>.+?)(?:\s+d\s*x)?"
    r"(?:\s+from\s+(?P<lower>[^\s]+)\s+to\s+(?P<upper>[^\s]+))?", re.I,
)
_EXPAND = re.compile(r"expand\s+(.+)", re.I)
_PLOT = re.compile(
    r"(?:plot|graph)\s+(?P<expression>[^\n]+?)"
    r"(?:\s+from\s+(?P<lower>\S+)\s+to\s+(?P<upper>\S+))?", re.I,
)
_NORMALIZE = str.maketrans({"×": "*", "÷": "/", "−": "-", "²": "^2", "³": "^3"})


def calculus_request(text: str) -> str | None:
    """Answer a polynomial calculation, or defer inputs outside this grammar."""
    if len(text) > 200:
        return None
    request = text.strip().rstrip("?").rstrip()
    derivative = _DERIVATIVE.fullmatch(request)
    integral = _INTEGRAL.fullmatch(request)
    expand = _EXPAND.fullmatch(request)
    if not (derivative or integral or expand):
        return None
    try:
        if expand:
            source = expand[1]
            result = _parse(source)
            return f"**{_display(result)}**\n\nExpanded in powers of x."
        if derivative:
            result = _parse(derivative["expression"])
            rates = tuple(degree * value for degree, value in enumerate(result) if degree)
            return f"**{_display(rates)}**\n\nDifferentiate each term using the power rule."
        result = _parse(integral["expression"])
        area = (Fraction(0),) + tuple(value / (degree + 1) for degree, value in enumerate(result))
        if integral["lower"] is None:
            return f"**{_display(area)} + C**\n\nIntegrate each term using the power rule."
        lower = _constant(_parse(integral["lower"]))
        upper = _constant(_parse(integral["upper"]))
        delta = _bounded((_at(area, upper) - _at(area, lower),))[0]
        return (
            f"**{delta}**\n\nAntiderivative: {_display(area)}. "
            f"Subtract its value at {lower} from its value at {upper}."
        )
    except (SyntaxError, ValueError, ArithmeticError, RecursionError):
        return None


def plot_request(text: str) -> tuple[str, str, str] | None:
    """Recognize a polynomial plot without taking over general graph requests."""
    if len(text) > 200:
        return None
    match = _PLOT.fullmatch(text.strip().rstrip("?").rstrip())
    if match is None:
        return None
    expression = re.sub(r"^y\s*=\s*", "", match["expression"], flags=re.I)
    try:
        _parse(expression)
    except (SyntaxError, ValueError, ArithmeticError, RecursionError):
        return None
    return expression, match["lower"] or "-5", match["upper"] or "5"


def sample_plot(expression: str, lower: str, upper: str) -> list[tuple[float, float]]:
    """Sample a polynomial at 161 points, then convert to display coordinates."""
    if len(expression) > 200 or max(len(lower), len(upper)) > 40:
        raise ValueError("Input too long")
    terms = _parse(expression)
    left, right = _constant(_parse(lower)), _constant(_parse(upper))
    if not -1_000_000 <= left < right <= 1_000_000 or float(right - left) < 0.000001:
        raise ValueError("Invalid range")
    step = (right - left) / 160
    points = []
    for index in range(161):
        x = left + step * index
        points.append((float(x), float(_at(terms, x))))
    return points


def _parse(expression: str) -> Polynomial:
    source = expression.translate(_NORMALIZE).lower().strip()
    if not re.fullmatch(r"[0-9x+*/^(). \-]+", source):
        raise ValueError("Unsupported characters")
    # Textbook forms such as 2x, 2(x + 1), and (x + 1)(x - 1).
    source = re.sub(r"(?<=[\dx)])\s*(?=[x(])", "*", source).replace("^", "**")
    return _visit(ast.parse(source, mode="eval").body, source)


def _visit(node: ast.AST, source: str) -> Polynomial:
    if isinstance(node, ast.Name) and node.id == "x":
        return Fraction(0), Fraction(1)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return _bounded((Fraction(ast.get_source_segment(source, node)),))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        child = _visit(node.operand, source)
        return tuple(-value for value in child) if isinstance(node.op, ast.USub) else child
    if not isinstance(node, ast.BinOp):
        raise ValueError("Unsupported expression")
    left = _visit(node.left, source)
    right = _visit(node.right, source)
    if isinstance(node.op, (ast.Add, ast.Sub)):
        size = max(len(left), len(right))
        op = operator.add if isinstance(node.op, ast.Add) else operator.sub
        return _bounded(tuple(
            op(left[i] if i < len(left) else Fraction(0), right[i] if i < len(right) else Fraction(0))
            for i in range(size)
        ))
    if isinstance(node.op, ast.Mult):
        return _multiply(left, right)
    if isinstance(node.op, ast.Div):
        divisor = _constant(right)
        return _bounded(tuple(value / divisor for value in left))
    if isinstance(node.op, ast.Pow):
        exponent = _constant(right)
        if not 0 <= exponent <= MAX_DEGREE or exponent.denominator != 1:
            raise ValueError("Unsupported exponent")
        power = (Fraction(1),)
        for _ in range(int(exponent)):
            power = _multiply(power, left)
        return power
    raise ValueError("Unsupported operator")


def _constant(terms: Polynomial) -> Fraction:
    if len(terms) != 1:
        raise ValueError("Expected a constant")
    return terms[0]


def _multiply(left: Polynomial, right: Polynomial) -> Polynomial:
    degree = len(left) + len(right) - 2
    if degree > MAX_DEGREE:
        raise ValueError("Degree too high")
    result = [Fraction(0)] * (degree + 1)
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            result[i + j] += a * b
    return _bounded(tuple(result))


def _bounded(terms: Polynomial) -> Polynomial:
    if any(max(value.numerator.bit_length(), value.denominator.bit_length()) > MAX_COEFFICIENT_BITS for value in terms):
        raise ValueError("Coefficient too large")
    last = len(terms)
    while last > 1 and not terms[last - 1]:
        last -= 1
    return terms[:last]


def _at(terms: Polynomial, x: Fraction) -> Fraction:
    result = Fraction(0)
    for value in reversed(terms):
        result = _bounded((result * x + value,))[0]
    return result


def _display(terms: Polynomial) -> str:
    rendered = ""
    for degree in reversed(range(len(terms))):
        value = terms[degree]
        if not value:
            continue
        magnitude = abs(value)
        variable = f"x^{degree}" if degree > 1 else "x" if degree else ""
        coefficient = "" if degree and magnitude == 1 else str(magnitude)
        if coefficient and variable and magnitude.denominator != 1:
            coefficient = f"({coefficient})"
        sign = " − " if value < 0 else " + "
        rendered += (sign if rendered else "−" if value < 0 else "") + coefficient + variable
    return rendered or "0"
