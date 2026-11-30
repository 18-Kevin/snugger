"""Tool definitions, registry and the small context object tools receive."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from ..logging_setup import get_logger
from ..safety import Risk, SafetyError

log = get_logger("snugger.tools")


@dataclass
class ToolContext:
    config: Any
    store: Any
    speak: Callable[[str], None] = lambda _text: None
    notify: Callable[[str, str], None] = lambda _title, _body: None
    refresh: Callable[[str], None] = lambda _kind: None
    open_page: Callable[[str], None] = lambda _page: None
    stop_event: threading.Event = field(default_factory=threading.Event)


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[dict[str, Any], ToolContext], str]
    risk: Risk = Risk.SAFE
    category: str = "general"
    action_label: str = ""

    def declaration(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


def tool(
    name: str,
    description: str,
    parameters: dict[str, Any] | None = None,
    risk: Risk = Risk.SAFE,
    category: str = "general",
    action_label: str = "",
):
    def decorate(fn: Callable[[dict[str, Any], ToolContext], str]):
        fn.tool_spec = ToolSpec(  # type: ignore[attr-defined]
            name=name,
            description=description,
            parameters=parameters
            or {"type": "object", "properties": {}, "required": []},
            handler=fn,
            risk=risk,
            category=category,
            action_label=action_label or name.replace("_", " "),
        )
        return fn

    return decorate


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def add(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"duplicate tool: {spec.name}")
        self._tools[spec.name] = spec

    def add_module(self, module: Any) -> None:
        for value in vars(module).values():
            spec = getattr(value, "tool_spec", None)
            if isinstance(spec, ToolSpec):
                self.add(spec)

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def specs(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def names(self) -> list[str]:
        return sorted(self._tools)

    def by_category(self) -> dict[str, list[ToolSpec]]:
        groups: dict[str, list[ToolSpec]] = {}
        for spec in self._tools.values():
            groups.setdefault(spec.category, []).append(spec)
        return groups

    def declarations(self) -> list[dict[str, Any]]:
        return [spec.declaration() for spec in self._tools.values()]

    def execute(
        self,
        name: str,
        args: dict[str, Any],
        ctx: ToolContext,
        gate: Any,
    ) -> str:
        spec = self.get(name)
        if spec is None:
            return f"There is no tool called {name}."
        decision = gate.authorize(spec, args or {})
        if not decision.allowed:
            return f"I didn't do that. {decision.reason}"
        try:
            result = spec.handler(args or {}, ctx)
        except SafetyError as exc:
            return f"I didn't do that. {exc}"
        except Exception as exc:
            log.exception("Tool %s failed", name)
            return f"That didn't work: {exc}"
        if result is None:
            return "Done."
        return str(result)
