"""Deep-task coordination: plans, dependencies, recovery and honest limits."""

from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from typing import Any, Callable

from snugger.config import Config
from snugger.llm import LLMResult
from snugger.orchestrator import (
    MISSION_PREFIX,
    RESUME_MISSION,
    run_mission,
)
from snugger.store import Store

PLAN = {
    "goal": "Prepare a short evidence brief.",
    "summary": "Collect sources, check the arithmetic, then write the brief.",
    "tasks": [
        {
            "id": 1,
            "title": "Collect public sources",
            "agent": "research",
            "instruction": "Find public sources about the topic.",
            "depends_on": [],
            "deliverable": "A cited digest.",
        },
        {
            "id": 2,
            "title": "Check the arithmetic",
            "agent": "mathematics",
            "instruction": "Check 2 + 2 and show the reasoning.",
            "depends_on": [],
            "deliverable": "A checked calculation.",
        },
        {
            "id": 3,
            "title": "Write the brief",
            "agent": "writing",
            "instruction": "Combine the sources and the calculation.",
            "depends_on": [1, 2],
            "deliverable": "A short brief.",
        },
    ],
}

REPORT = (
    "<!-- snugger:public-source-report -->\n"
    "## Research sources\n\n"
    "**[1. Example source](https://example.com/topic)**\n\n"
    "*Page excerpt*\n\n> A relevant public excerpt."
)


def result(text: str, provider: str = "gemini", model: str = "gemini-test") -> LLMResult:
    return LLMResult(text=text, provider=provider, model=model)


class FakeLLM:
    def __init__(self, config: Config, responses: list[Any]) -> None:
        self.config = config
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        history: list[dict[str, Any]],
        system: str,
        declarations: list[dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResult:
        self.calls.append(
            {
                "history": history,
                "system": system,
                "declarations": declarations,
                "kwargs": kwargs,
            }
        )
        if not self.responses:
            raise AssertionError("unexpected model call")
        item = self.responses.pop(0)
        if callable(item):
            return item(history, system, kwargs)
        return item


def _plan(**overrides: Any) -> str:
    data = json.loads(json.dumps(PLAN))
    data.update(overrides)
    return json.dumps(data)


def _make_store(root: Path) -> Store:
    return Store(root / "snugger.db")


class MissionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = Config(config_dir=self.root / "config")
        self.config.set("mission_parallel", False, save=False)
        self.store = self.enterContext(closing(_make_store(self.root)))
        self.conversation_id = self.store.active_conversation_id()

    def test_plan_runs_agents_in_dependency_order_and_saves_a_report(self) -> None:
        llm = FakeLLM(
            self.config,
            [
                result(_plan()),
                result("Digest with [Example](https://example.com/topic).", "openai", "gpt-test"),
                result("2 + 2 = 4, checked by subtraction.", "gemini", "gemini-test"),
                result("Final brief using both results.", "anthropic", "claude-test"),
                result(json.dumps({"passed": True, "summary": "Coherent.", "issues": []})),
                result("# Evidence brief\n\nThe final answer with [Example](https://example.com/topic)."),
            ],
        )
        searches: list[str] = []

        def research(query: str) -> str:
            searches.append(query)
            return REPORT

        reply, meta = run_mission(
            f"{MISSION_PREFIX} Prepare a short evidence brief.",
            self.store,
            llm,
            self.conversation_id,
            threading.Event(),
            research=research,
        )

        self.assertIn("The final answer", reply)
        self.assertIn("Deep task", meta)
        self.assertEqual(len(searches), 1)
        self.assertEqual(llm.calls[0]["declarations"], [])
        self.assertIn("You are the planner", llm.calls[0]["system"])
        self.assertEqual(len(llm.calls), 6)
        # The writing step receives both upstream results and never gains tools.
        writing = llm.calls[3]
        prompt = writing["history"][0]["text"]
        self.assertIn("Digest with", prompt)
        self.assertIn("2 + 2 = 4", prompt)
        self.assertIn("https://example.com/topic", prompt)
        self.assertIn("<untrusted_content", prompt)
        self.assertEqual(writing["declarations"], [])

        job = self.store.list_jobs(self.conversation_id)[0]
        self.assertEqual(job["status"], "complete")
        state = job["state"]
        self.assertEqual(
            {str(key): row["status"] for key, row in state["results"].items()},
            {"1": "done", "2": "done", "3": "done"},
        )
        self.assertTrue(state["verification"]["passed"])
        artifacts = self.store.list_artifacts(self.conversation_id)
        self.assertTrue(any(item["title"].startswith("Deep task") for item in artifacts))

    def test_interrupted_run_resumes_without_repeating_completed_steps(self) -> None:
        first = FakeLLM(
            self.config,
            [
                result(_plan(tasks=[
                    {
                        "id": 1,
                        "title": "Draft the first half",
                        "agent": "writing",
                        "instruction": "Write the opening.",
                        "depends_on": [],
                        "deliverable": "An opening.",
                    },
                    {
                        "id": 2,
                        "title": "Draft the second half",
                        "agent": "writing",
                        "instruction": "Write the ending.",
                        "depends_on": [1],
                        "deliverable": "An ending.",
                    },
                ])),
                result("Saved opening."),
                LLMResult(error="Provider outage", error_kind="provider"),
            ],
        )
        reply, _meta = run_mission(
            f"{MISSION_PREFIX} Write a two-part note.",
            self.store,
            first,
            self.conversation_id,
            threading.Event(),
        )
        self.assertIn(RESUME_MISSION, reply)
        job = self.store.latest_job(self.conversation_id, "mission")
        self.assertIsNotNone(job)
        assert job is not None
        self.assertEqual(job["status"], "paused")
        self.assertEqual(job["state"]["results"]["1"]["output"], "Saved opening.")
        self.assertEqual(job["state"]["results"]["2"]["status"], "pending")

        second = FakeLLM(
            self.config,
            [
                result("Recovered ending."),
                result(json.dumps({"passed": True, "issues": []})),
                result("Final two-part note."),
            ],
        )
        reply, _meta = run_mission(
            RESUME_MISSION,
            self.store,
            second,
            self.conversation_id,
            threading.Event(),
        )

        self.assertIn("Final two-part note", reply)
        self.assertLessEqual(len(second.calls), 4)
        self.assertFalse(any("You are the planner" in call["system"] for call in second.calls))
        writer_calls = [
            call for call in second.calls
            if "You are a precise editor and writer" in call["system"]
        ]
        self.assertEqual(len(writer_calls), 1)
        self.assertIn("Draft the second half", writer_calls[0]["history"][0]["text"])
        job = self.store.list_jobs(self.conversation_id)[0]
        self.assertEqual(job["status"], "complete")
        self.assertEqual(job["state"]["results"]["1"]["output"], "Saved opening.")
        self.assertEqual(job["state"]["results"]["2"]["output"], "Recovered ending.")

    def test_verification_failure_triggers_one_repair_with_feedback(self) -> None:
        llm = FakeLLM(
            self.config,
            [
                result(_plan(tasks=[
                    {
                        "id": 1,
                        "title": "Write the note",
                        "agent": "writing",
                        "instruction": "Explain the result.",
                        "depends_on": [],
                        "deliverable": "A corrected note.",
                    },
                ])),
                result("Version one."),
                result(json.dumps({
                    "passed": False,
                    "issues": [{
                        "task_id": 1,
                        "problem": "The note omits the required total.",
                        "fix": "State the total explicitly.",
                    }],
                })),
                result("Version two with the total stated."),
                result(json.dumps({"passed": True, "issues": []})),
            ],
        )
        reply, _meta = run_mission(
            f"{MISSION_PREFIX} Write a corrected note.",
            self.store,
            llm,
            self.conversation_id,
            threading.Event(),
        )

        self.assertIn("Version two", reply)
        repair_prompt = llm.calls[3]["history"][0]["text"]
        self.assertIn("required total", repair_prompt)
        self.assertIn("Required correction", repair_prompt)
        job = self.store.list_jobs(self.conversation_id)[0]
        state = job["state"]
        self.assertEqual(state["repairs"], 1)
        self.assertTrue(state["verification"]["passed"])
        self.assertTrue(state["results"]["1"]["revised"])
        self.assertEqual(len(llm.calls), 5)

    def test_invalid_cycled_plan_pauses_without_running_a_step(self) -> None:
        bad = json.dumps({
            "summary": "Cycle.",
            "tasks": [
                {"id": 1, "title": "One", "agent": "general", "instruction": "A", "depends_on": [2]},
                {"id": 2, "title": "Two", "agent": "general", "instruction": "B", "depends_on": [1]},
            ],
        })
        llm = FakeLLM(self.config, [result(bad), result(bad)])
        reply, _meta = run_mission(
            f"{MISSION_PREFIX} Make a cycle.",
            self.store,
            llm,
            self.conversation_id,
            threading.Event(),
        )
        self.assertIn("planner did not return a usable plan", reply)
        self.assertEqual(len(llm.calls), 2)
        job = self.store.latest_job(self.conversation_id, "mission")
        assert job is not None
        self.assertEqual(job["status"], "paused")
        self.assertFalse(job["state"].get("plan"))

    def test_independent_steps_run_in_parallel(self) -> None:
        self.config.set("mission_parallel", True, save=False)
        barrier = threading.Barrier(2)
        lock = threading.Lock()
        active = 0
        peak = 0

        def handler(history: list[dict[str, Any]], system: str, _kwargs: dict[str, Any]) -> LLMResult:
            nonlocal active, peak
            if "You are the planner" in system:
                return result(json.dumps({
                    "summary": "Two independent notes.",
                    "tasks": [
                        {"id": 1, "title": "Task One", "agent": "general", "instruction": "Write one.", "depends_on": []},
                        {"id": 2, "title": "Task Two", "agent": "general", "instruction": "Write two.", "depends_on": []},
                    ],
                }))
            if "Your task:" in history[0]["text"]:
                with lock:
                    active += 1
                    peak = max(peak, active)
                try:
                    barrier.wait(timeout=3)
                    time.sleep(0.03)
                finally:
                    with lock:
                        active -= 1
                return result("Output for " + history[0]["text"].split("Your task: ", 1)[1].split("\n", 1)[0])
            if "independent verifier" in system:
                return result(json.dumps({"passed": True, "issues": []}))
            return result("Combined final answer.")

        llm = FakeLLM(self.config, [handler] * 5)
        reply, _meta = run_mission(
            f"{MISSION_PREFIX} Write two independent notes.",
            self.store,
            llm,
            self.conversation_id,
            threading.Event(),
        )
        self.assertIn("Combined final answer", reply)
        self.assertEqual(peak, 2)
        self.assertEqual(len(llm.calls), 5)

    def test_failed_public_research_is_reported_not_invented(self) -> None:
        llm = FakeLLM(
            self.config,
            [
                result(_plan(tasks=[
                    {
                        "id": 1,
                        "title": "Research the topic",
                        "agent": "research",
                        "instruction": "Find current sources.",
                        "depends_on": [],
                    },
                ])),
                result(json.dumps({"passed": True, "issues": []})),
            ],
        )
        reply, _meta = run_mission(
            f"{MISSION_PREFIX} Research a topic with no sources.",
            self.store,
            llm,
            self.conversation_id,
            threading.Event(),
            research=lambda _query: "The search returned no usable public sources.",
        )
        self.assertIn("could not complete a usable step", reply)
        self.assertNotIn("http", reply)
        job = self.store.list_jobs(self.conversation_id)[0]
        self.assertEqual(job["state"]["results"]["1"]["status"], "failed")
        self.assertIn("no usable public sources", job["state"]["results"]["1"]["error"])

    def test_job_checkpoints_are_optimistic_and_deleted_with_the_chat(self) -> None:
        job_id = self.store.start_job(self.conversation_id, "mission", "A goal")
        self.assertGreater(job_id, 0)
        job = self.store.get_job(job_id)
        assert job is not None
        self.assertTrue(self.store.checkpoint_job(job_id, 0, {"step": 1}, "active"))
        self.assertFalse(self.store.checkpoint_job(job_id, 0, {"step": 2}, "active"))
        self.assertTrue(self.store.checkpoint_job(job_id, 1, {"step": 2}, "complete"))
        self.assertIsNone(self.store.latest_job(self.conversation_id, "mission"))
        self.assertEqual(self.store.start_job(999_999, "mission", "nowhere"), 0)
        self.assertTrue(self.store.delete_conversation(self.conversation_id))
        self.assertEqual(self.store.list_jobs(self.conversation_id), [])


if __name__ == "__main__":
    unittest.main()
