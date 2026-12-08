from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from snugger.assistant import Assistant
from snugger.config import Config
from snugger.llm import LLMResult
from snugger.safety import SafetyGate
from snugger.store import Store
from snugger.tools import build_registry
from snugger.tools.base import ToolContext
from snugger.website_build import BUILD_PREFIX, RESUME_WEBSITE
from snugger.website_files import check_website, website_zip

HTML = """<!doctype html>
<html lang="en"><head><meta name="viewport" content="width=device-width">
<title>Library hours</title><link rel="stylesheet" href="styles.css"></head>
<body><main><h1>Library hours</h1><a href="#hours">View hours</a>
<p id="hours">Monday through Friday, 9 to 5</p></main></body></html>"""
FILES = {"index.html": HTML, "styles.css": "body { color: #112233; }"}
PLAN = {
    "title": "Library hours",
    "files": list(FILES),
    "requirements": ["List weekday opening hours."],
    "checks": [
        {"page": "index.html", "kind": "text", "value": "Monday through Friday"},
        {"page": "index.html", "kind": "section", "value": "hours"},
    ],
}


def _result(data: dict, provider: str = "gemini") -> LLMResult:
    return LLMResult(
        text=json.dumps(data), provider=provider,
        model="gemini-2.0-flash" if provider == "gemini" else "gpt-5-mini",
    )


class WebsiteBuildTests(unittest.TestCase):
    def test_review_interrupt_resumes_across_models_and_repair_exports_real_files(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = Config(config_dir=root / "config")
            for key, value in {
                "network_mode": "cloud", "llm_provider": "auto",
                "llm_model": "gemini-2.0-flash", "openai_model": "gpt-5-mini",
                "ollama_base_url": "", "custom_base_url": "",
            }.items():
                config.set(key, value, save=False)
            with patch.object(Config, "_save_secrets"):
                config.set_secret("gemini_api_key", "test-gemini")
                config.set_secret("openai_api_key", "test-openai")
            registry = build_registry()
            db = root / "chat.db"
            with closing(Store(db)) as store:
                conversation_id = store.active_conversation_id()
                store.add_message("user", "Do not share this unrelated previous turn.")
                assistant = Assistant(config, store, registry, SafetyGate(config, store))
                with (
                    patch("snugger.llm.OpenAIAdapter.generate", side_effect=[_result(PLAN, "openai"), RuntimeError("outage")]),
                    patch("snugger.llm.GeminiAdapter.generate", side_effect=[_result({"files": FILES}), RuntimeError("outage")]),
                ):
                    reply = assistant.respond(
                        f"{BUILD_PREFIX} A page for the local library.",
                        ToolContext(config=config, store=store),
                    )
                self.assertIn(RESUME_WEBSITE, reply)
                self.assertEqual(store.get_website_build(conversation_id)["state"]["files"], FILES)

            with closing(Store(db)) as store:
                assistant = Assistant(config, store, registry, SafetyGate(config, store))
                repaired = {**FILES, "index.html": HTML.replace("9 to 5", "9 AM to 5 PM")}
                with (
                    patch("snugger.llm.OpenAIAdapter.generate", side_effect=[
                        _result({"issues": ["Clarify the AM and PM in the opening hours."]}, "openai"),
                        _result({"issues": []}, "openai"),
                    ]) as reviewer,
                    patch("snugger.llm.GeminiAdapter.generate", return_value=_result({"files": repaired})) as builder,
                    patch.object(registry, "execute_result") as execute_tool,
                ):
                    reply = assistant.respond(
                        RESUME_WEBSITE, ToolContext(config=config, store=store),
                        conversation_id=conversation_id,
                    )
                self.assertIn("Website package ready", reply)
                self.assertEqual(reviewer.call_count, 2)
                self.assertEqual(builder.call_count, 1)
                self.assertIn("Clarify the AM and PM", str(builder.call_args.args[1]))
                execute_tool.assert_not_called()
                for call in [*reviewer.call_args_list, *builder.call_args_list]:
                    self.assertEqual(call.args[3], [])
                    self.assertNotIn("unrelated previous turn", str(call.args))
                state = store.get_website_build(conversation_id)["state"]
                self.assertEqual(state["review"], [])
                self.assertTrue(state["repaired"])
                self.assertIn("gpt-5-mini", state["reviewer"])
                with ZipFile(io.BytesIO(website_zip(state["files"], state["plan"]["checks"]))) as archive:
                    self.assertEqual(set(archive.namelist()), {"index.html", "styles.css", "SHA256SUMS.txt"})
                    page = archive.read("index.html")
                    self.assertIn(b"9 AM to 5 PM", page)
                    self.assertIn(hashlib.sha256(page).hexdigest(), archive.read("SHA256SUMS.txt").decode())
                self.assertTrue(store.delete_conversation(conversation_id))
                self.assertIsNone(store.get_website_build(conversation_id))

    def test_local_check_refers_broken_links_to_builder_before_model_review(self) -> None:
        with tempfile.TemporaryDirectory() as folder, closing(Store(Path(folder) / "test.db")) as store:
            config = Config(config_dir=Path(folder) / "config")
            assistant = Assistant(config, store, build_registry(), SafetyGate(config, store))
            broken = {**FILES, "index.html": HTML.replace("styles.css", "missing.css").replace("Monday through Friday", "")}
            with patch.object(assistant.llm, "generate", side_effect=[
                _result(PLAN), _result({"files": broken}),
                _result({"files": FILES}), _result({"issues": []}, "openai"),
            ]) as model:
                reply = assistant.respond(
                    f"{BUILD_PREFIX} A page for the local library.",
                    ToolContext(config=config, store=store),
                )
            self.assertIn("Website package ready", reply)
            self.assertIn("missing.css", str(model.call_args_list[2].args[0]))
            self.assertIn("Expected text", str(model.call_args_list[2].args[0]))
            self.assertIn("Independently review", model.call_args_list[3].args[1])
            self.assertEqual(model.call_args_list[3].kwargs["different_from"], "gemini")

    def test_rejects_reference_errors_and_paths_outside_the_bundle(self) -> None:
        self.assertEqual(check_website(FILES), [])
        for name in ("../index.html", "con.js", "/script.js"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                website_zip({**FILES, name: "untrusted content"})
        broken = {
            **FILES,
            "index.html": HTML.replace("#hours", "#missing").replace(
                'href="styles.css"', 'href="https://example.com/styles.css"',
            ),
        }
        issues = check_website(broken)
        self.assertTrue(any("Missing page section" in issue for issue in issues))
        self.assertTrue(any("Use bundled files" in issue for issue in issues))
