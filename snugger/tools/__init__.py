"""Every skill Snugger has, in one registry."""

from __future__ import annotations

from . import apps, calendar, files, mail, memory, phone, system, tasks, web
from .base import (
    ToolContext,
    ToolError,
    ToolExecution,
    ToolRegistry,
    ToolSpec,
    tool,
)
from .validation import ToolArgumentsError, validate_arguments

_MODULES = (system, apps, files, web, tasks, calendar, memory, mail, phone)


def build_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for module in _MODULES:
        registry.add_module(module)
    return registry


__all__ = [
    "ToolArgumentsError",
    "ToolContext",
    "ToolError",
    "ToolExecution",
    "ToolRegistry",
    "ToolSpec",
    "build_registry",
    "tool",
    "validate_arguments",
]
