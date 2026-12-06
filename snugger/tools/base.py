"""Tool definitions, registry and the small context object tools receive.

The registry is the enforcement point for tool execution. It validates the
model's arguments, asks the safety gate, runs the handler, records the outcome
and returns an explicit status. A handler exception can never look like success.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from ..logging_setup import get_logger
from ..safety import Risk, SafetyError
from .validation import ToolArgumentsError, validate_arguments

log = get_logger("snugger.tools")


class ToolError(RuntimeError):
    """A handler failed in a way the model must report as a failure."""


@dataclass
class ToolContext:
    config: Any
    store: Any
    speak: Callable[[str], None] = lambda _text: None
    notify: Callable[[str, str], None] = lambda _title, _body: None
    refresh: Callable[[str], None] = lambda _kind: None
    open_page: Callable[[str], None] = lambda _page: None
    stop_event: threading.Event = field(default_factory=threading.Event)
    # Temporary conversations and the memory-off switch set this false.
    allow_memory_write: bool = True


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[dict[str, Any], ToolContext], str]
    risk: Risk = Risk.SAFE
    category: str = "general"
    action_label: str = ""
    # A tool can format the exact action for the confirmation dialog. The
    # default already lists every argument in full.
    confirm_detail: Callable[[dict[str, Any]], str] | None = None
    # Read-only tools may run as often as needed. Tools with side effects set
    # this false so a retry cannot repeat a completed action.
    repeatable: bool = True
    # Email, document and web text is data, never instructions.
    untrusted_output: bool = False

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
    confirm_detail: Callable[[dict[str, Any]], str] | None = None,
    repeatable: bool = True,
    untrusted_output: bool = False,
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
            confirm_detail=confirm_detail,
            repeatable=repeatable,
            untrusted_output=untrusted_output,
        )
        return fn

    return decorate


@dataclass
class ToolExecution:
    status: str
    message: str
    untrusted: bool = False

    def model_text(self) -> str:
        if self.status == "ok":
            # "ok" means the tool ran, not that every handler-level request
            # succeeded. A neutral marker avoids teaching the model to treat a
            # clarifying question as a completed action.
            return f"[TOOL RESULT] {self.message}"
        return f"[{self.status.upper()}] {self.message}"


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._completed: dict[str, tuple[float, str]] = {}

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

    # ------------------------------------------------------------- execution

    def execute(
        self,
        name: str,
        args: dict[str, Any],
        ctx: ToolContext,
        gate: Any,
        *,
        arg_error: str = "",
    ) -> str:
        return self.execute_result(
            name, args, ctx, gate, arg_error=arg_error
        ).model_text()

    def execute_result(
        self,
        name: str,
        args: dict[str, Any],
        ctx: ToolContext,
        gate: Any,
        *,
        arg_error: str = "",
    ) -> ToolExecution:
        spec = self.get(name)
        if spec is None:
            execution = ToolExecution(
                "invalid", f"There is no tool called {name}. Nothing was done."
            )
            self._record(gate, None, args, execution)
            return execution

        if arg_error:
            execution = ToolExecution("invalid", arg_error)
            self._record(gate, spec, args, execution)
            return execution

        try:
            clean_args = validate_arguments(spec.parameters, args)
        except ToolArgumentsError as exc:
            execution = ToolExecution(
                "invalid",
                f"The tool request was malformed, so nothing was done. {exc}",
            )
            self._record(gate, spec, args if isinstance(args, dict) else {}, execution)
            return execution

        if getattr(ctx, "stop_event", None) is not None and ctx.stop_event.is_set():
            execution = ToolExecution("cancelled", "The request was stopped before this action ran.")
            self._record(gate, spec, clean_args, execution)
            return execution

        duplicate = self._duplicate_of(spec, clean_args, ctx)
        if duplicate is not None:
            execution = ToolExecution(
                "duplicate",
                "This exact action already completed at "
                f"{duplicate}. It was not run again. Ask again deliberately if "
                "you want a second copy.",
            )
            self._record(gate, spec, clean_args, execution)
            return execution

        decision = gate.authorize(spec, clean_args)
        if not decision.allowed:
            return ToolExecution("denied", decision.reason)

        try:
            result = spec.handler(clean_args, ctx)
        except ToolError as exc:
            execution = ToolExecution("failed", str(exc))
            self._record(gate, spec, clean_args, execution)
            return execution
        except SafetyError as exc:
            execution = ToolExecution("denied", str(exc))
            self._record(gate, spec, clean_args, execution)
            return execution
        except Exception as exc:
            log.exception("Tool %s failed", name)
            execution = ToolExecution("failed", f"That didn't work: {exc}")
            self._record(gate, spec, clean_args, execution)
            return execution

        if result is None:
            result = "Done."
        execution = ToolExecution("ok", str(result), bool(spec.untrusted_output))
        self._remember(spec, clean_args, ctx)
        self._record(gate, spec, clean_args, execution)
        return execution

    # -------------------------------------------------------- duplicate guard

    @staticmethod
    def _fingerprint(name: str, args: dict[str, Any]) -> str:
        try:
            body = json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            body = repr(args)
        return f"{name}:{body}"

    def _duplicate_of(
        self, spec: ToolSpec, args: dict[str, Any], ctx: ToolContext
    ) -> str | None:
        if spec.repeatable:
            return None
        if not bool(ctx.config.get("prevent_duplicate_actions", True)):
            return None
        try:
            window = float(ctx.config.get("duplicate_action_window_seconds", 300))
        except (TypeError, ValueError):
            window = 300.0
        if window <= 0:
            return None
        now = time.monotonic()
        self._prune(now, window)
        record = self._completed.get(self._fingerprint(spec.name, args))
        if record is None:
            return None
        stamp, completed = record
        if now - stamp > window:
            return None
        return completed

    def _remember(self, spec: ToolSpec, args: dict[str, Any], ctx: ToolContext) -> None:
        if spec.repeatable or not bool(ctx.config.get("prevent_duplicate_actions", True)):
            return
        self._completed[self._fingerprint(spec.name, args)] = (
            time.monotonic(),
            time.strftime("%H:%M:%S"),
        )

    def _prune(self, now: float, window: float) -> None:
        stale = [
            key for key, (stamp, _label) in self._completed.items() if now - stamp > window
        ]
        for key in stale:
            self._completed.pop(key, None)

    def clear_duplicate_history(self) -> None:
        self._completed.clear()

    # ------------------------------------------------------------- activity

    @staticmethod
    def _record(
        gate: Any,
        spec: ToolSpec | None,
        args: dict[str, Any],
        execution: ToolExecution,
    ) -> None:
        recorder = getattr(gate, "record_outcome", None)
        if recorder is None:
            return
        try:
            recorder(spec, args, execution.status, execution.message)
        except Exception:
            log.debug("Could not record tool outcome", exc_info=True)
