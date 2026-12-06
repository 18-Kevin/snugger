from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from snugger.config import Config
from snugger.safety import Risk, SafetyGate
from snugger.store import Store
from snugger.tools import ToolContext, build_registry


class ToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.config = Config(config_dir=root / "config")
        self.store = Store(root / "test.db")
        self.registry = build_registry()
        self.gate = SafetyGate(self.config, self.store)
        self.context = ToolContext(config=self.config, store=self.store)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_registry_is_complete(self) -> None:
        names = self.registry.names()
        self.assertGreaterEqual(len(names), 40)
        for required in ("add_task", "check_email", "open_app", "weather", "remember"):
            self.assertIn(required, names)
        for declaration in self.registry.declarations():
            self.assertTrue(declaration["name"])
            self.assertTrue(declaration["description"])
            self.assertEqual(declaration["parameters"]["type"], "object")

    def test_current_time(self) -> None:
        result = self.registry.execute("current_time", {}, self.context, self.gate)
        self.assertTrue(result)
        self.assertNotIn("didn't do that", result)

    def test_task_tools(self) -> None:
        result = self.registry.execute(
            "add_task",
            {"title": "Test the assistant", "due": "tomorrow at 9am"},
            self.context,
            self.gate,
        )
        self.assertIn("Test the assistant", result)
        listing = self.registry.execute(
            "list_tasks", {"view": "all"}, self.context, self.gate
        )
        self.assertIn("Test the assistant", listing)

    def test_unknown_tool(self) -> None:
        result = self.registry.execute("does_not_exist", {}, self.context, self.gate)
        self.assertIn("no tool", result.lower())

    def test_screenshot_asks_and_can_be_taken_again(self) -> None:
        # Screen contents are sensitive, so every capture asks. It must not be
        # blocked as a duplicate: two screenshots in a row are legitimate.
        spec = self.registry.get("take_screenshot")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.risk, Risk.ASK)
        self.assertTrue(spec.repeatable)


if __name__ == "__main__":
    unittest.main()
