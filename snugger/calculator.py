"""A bounded, exact calculator for straightforward chat requests."""

from __future__ import annotations

import ast
import operator
import re
from fractions import Fraction

from .descriptive_stats import statistics_request
from .polynomial import calculus_request

_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_PREFIX = re.compile(r"^(?:what is|what's|calculate|compute|evaluate|solve)\s+", re.I)
_SYMBOLS = str.maketrans({"×": "*", "÷": "/", "−": "-", "²": "^2", "³": "^3"})


def calculate_request(text: str) -> str | None:
    """Answer a supported local calculation or defer to chat."""
    specialized = calculus_request(text) or statistics_request(text)
    if specialized is not None:
        return specialized
    if len(text) > 200:
        return None
    expression = _PREFIX.sub("", text.strip()).rstrip("?=").strip()
    expression = expression.translate(_SYMBOLS)
    if not re.fullmatch(r"[0-9+*/^(). \-]+", expression):
        return None
    source = expression.replace("^", "**")
    try:
        node = ast.parse(source, mode="eval").body
        if isinstance(node, ast.Constant):
            return None
        result = _calculate(node, source)
    except (SyntaxError, ValueError, ArithmeticError, RecursionError):
        return None
    display = expression.translate(str.maketrans({"*": "×", "/": "÷", "-": "−"}))
    display = display.replace("××", "^")
    return f"**{display} = {result}**"


def _calculate(node: ast.AST, source: str) -> Fraction:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        literal = ast.get_source_segment(source, node)
        result = Fraction(literal)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _calculate(node.operand, source)
        result = -value if isinstance(node.op, ast.USub) else value
    elif isinstance(node, ast.BinOp):
        left = _calculate(node.left, source)
        right = _calculate(node.right, source)
        if isinstance(node.op, ast.Pow):
            if right.denominator != 1 or abs(right) > 12:
                raise ValueError("Exponent is out of range")
            result = left ** int(right)
        else:
            operation = _OPERATORS.get(type(node.op))
            if operation is None:
                raise ValueError("Unsupported operator")
            result = operation(left, right)
    else:
        raise ValueError("Unsupported expression")
    if max(result.numerator.bit_length(), result.denominator.bit_length()) > 512:
        raise ValueError("Result is too large")
    return result
