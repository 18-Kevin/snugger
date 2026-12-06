from __future__ import annotations

import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from urllib3._collections import HTTPHeaderDict

from snugger.assistant import Assistant
from snugger.config import Config
from snugger.llm import fetch_models
from snugger.network import (
    NetworkPolicyError,
    check_ai_endpoint,
    check_cloud_allowed,
    check_online_feature,
    check_public_web_resolution,
    check_public_web_url,
    effective_mode,
    endpoint_is_local,
    parse_endpoint,
    public_web_route,
)
from snugger.safety import SafetyGate
from snugger.store import Store
from snugger.tools import build_registry
from snugger.tools.base import ToolContext
from snugger.tools.web import PublicPage, _get_page, research_topic


class NetworkPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.config = Config(config_dir=Path(self._tmp.name) / "config")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_existing_cloud_switch_becomes_private_mode(self) -> None:
        self.config.set("cloud_enabled", False)
        self.assertEqual(effective_mode(self.config), "private")

    def test_the_old_switch_beats_a_stale_cloud_mode(self) -> None:
        self.config.set("cloud_enabled", False)
        self.config.set("network_mode", "cloud")
        self.assertEqual(effective_mode(self.config), "private")

    def test_explicit_offline_mode_is_kept(self) -> None:
        self.config.set("network_mode", "offline")
        self.assertEqual(effective_mode(self.config), "offline")

    def test_remote_ollama_host_is_not_local(self) -> None:
        self.assertFalse(endpoint_is_local("https://models.example.com/v1"))
        self.assertFalse(endpoint_is_local("http://192.168.1.40:11434/v1"))
        self.assertTrue(endpoint_is_local("http://localhost:11434/v1"))
        self.assertTrue(endpoint_is_local("http://127.0.0.1:11434/v1"))

    def test_private_mode_blocks_a_remote_endpoint(self) -> None:
        self.config.set("network_mode", "private")
        with self.assertRaises(NetworkPolicyError):
            check_ai_endpoint(
                self.config, "ollama", "https://models.example.com/v1"
            )

    def test_private_mode_allows_a_loopback_endpoint(self) -> None:
        self.config.set("network_mode", "private")
        self.assertEqual(
            check_ai_endpoint(
                self.config, "custom", "http://localhost:1234/v1"
            ),
            "http://localhost:1234/v1",
        )

    def test_weather_and_mail_are_blocked_offline(self) -> None:
        self.config.set("network_mode", "offline")
        with self.assertRaises(NetworkPolicyError):
            check_online_feature(self.config, "Weather")
        with self.assertRaises(NetworkPolicyError):
            check_online_feature(self.config, "Mail")

    def test_a_remote_plain_http_endpoint_is_rejected(self) -> None:
        with self.assertRaises(NetworkPolicyError):
            check_ai_endpoint(
                self.config, "custom", "http://models.example.com/v1"
            )

    def test_credentials_in_an_endpoint_are_rejected(self) -> None:
        with self.assertRaises(NetworkPolicyError):
            parse_endpoint("https://user:secret@example.com/v1")

    def test_cloud_provider_identity_is_gated(self) -> None:
        self.config.set("network_mode", "private")
        with self.assertRaises(NetworkPolicyError):
            check_cloud_allowed(self.config, "Gemini")

    def test_page_reads_stay_on_the_public_web(self) -> None:
        with self.assertRaises(NetworkPolicyError):
            check_public_web_url("http://localhost:8080/admin")
        with self.assertRaises(NetworkPolicyError):
            check_public_web_url("http://192.168.1.1/router")
        with self.assertRaises(NetworkPolicyError):
            check_public_web_url("http://printer.local/status")
        with self.assertRaises(NetworkPolicyError):
            check_public_web_url("http://2130706433/")
        with self.assertRaises(NetworkPolicyError):
            check_public_web_url("http://0x7f000001/")
        with self.assertRaises(NetworkPolicyError):
            check_public_web_url("http://100.64.0.1/")
        with self.assertRaises(NetworkPolicyError):
            check_public_web_url("http://224.0.0.1/")
        self.assertEqual(
            check_public_web_url("https://example.com/article"),
            "https://example.com/article",
        )

    def test_a_hostname_must_resolve_to_a_public_address(self) -> None:
        local = [(2, 1, 6, "", ("127.0.0.1", 0))]
        mapped = [(2, 1, 6, "", ("::ffff:127.0.0.1", 0, 0, 0))]
        public = [(2, 1, 6, "", ("93.184.216.34", 0))]
        with patch("snugger.network.socket.getaddrinfo", return_value=local):
            with self.assertRaises(NetworkPolicyError):
                check_public_web_resolution("https://looks-public.example/page")
        with patch("snugger.network.socket.getaddrinfo", return_value=mapped):
            with self.assertRaises(NetworkPolicyError):
                check_public_web_resolution("https://looks-public.example/page")
        with patch("snugger.network.socket.getaddrinfo", return_value=public):
            self.assertEqual(
                check_public_web_resolution("https://example.com/article"),
                "https://example.com/article",
            )

    def test_model_catalogue_respects_private_mode(self) -> None:
        self.config.set("network_mode", "private")
        with patch("snugger.llm.requests.get") as request:
            with self.assertRaises(NetworkPolicyError):
                fetch_models(
                    "openai",
                    "test-key",
                    "https://api.openai.com/v1",
                    config=self.config,
                )
        self.assertFalse(request.called)

    @patch("snugger.network.socket.getaddrinfo")
    def test_route_requires_every_address_to_be_public(self, resolve) -> None:
        resolve.return_value = [
            (2, 1, 6, "", ("93.184.216.34", 443)),
            (2, 1, 6, "", ("192.168.0.10", 443)),
        ]
        with self.assertRaises(NetworkPolicyError):
            public_web_route("https://research.example/notes")
        resolve.return_value = []
        with self.assertRaises(NetworkPolicyError):
            public_web_route("https://research.example/notes")

    @patch("snugger.tools.web.HTTPSConnectionPool")
    @patch("snugger.network.socket.getaddrinfo")
    def test_fetch_uses_verified_address_with_original_tls_hostname(self, resolve, pool) -> None:
        resolve.return_value = [(2, 1, 6, "", ("93.184.216.34", 443))]
        response = pool.return_value.urlopen.return_value
        response.status = 200
        response.headers = HTTPHeaderDict({"Content-Type": "text/html"})
        response.read.return_value = b"<p>Verified page</p>"
        page = _get_page("https://Research.Example/notes/?sort=new#footer")
        self.assertEqual(page.url, "https://research.example/notes/?sort=new")
        self.assertEqual(page.content, b"<p>Verified page</p>")
        self.assertEqual(pool.call_args.args, ("93.184.216.34", 443))
        self.assertEqual(pool.call_args.kwargs["server_hostname"], "research.example")
        self.assertEqual(pool.call_args.kwargs["assert_hostname"], "research.example")
        self.assertEqual(pool.call_args.kwargs["cert_reqs"], "CERT_REQUIRED")
        request = pool.return_value.urlopen.call_args
        self.assertEqual(request.args, ("GET", "/notes/?sort=new"))
        self.assertEqual(request.kwargs["headers"]["Host"], "research.example")
        self.assertFalse(request.kwargs["redirect"])
        resolve.assert_called_once()

    @patch("snugger.tools.web.HTTPSConnectionPool")
    @patch("snugger.network.socket.getaddrinfo")
    def test_blocked_redirect_stops_before_opening_a_second_connection(self, resolve, pool) -> None:
        resolve.side_effect = [
            [(2, 1, 6, "", ("93.184.216.34", 443))],
            [(2, 1, 6, "", ("192.168.0.10", 443))],
        ]
        public_pool = pool.return_value
        response = MagicMock(status=302)
        response.headers = HTTPHeaderDict({"Location": "https://other.example/notes"})
        public_pool.urlopen.return_value = response
        with self.assertRaises(NetworkPolicyError):
            _get_page("https://research.example/")
        pool.assert_called_once()
        response.close.assert_called_once()
        public_pool.close.assert_called_once()

    @patch("snugger.tools.web._get_page")
    @patch("ddgs.DDGS")
    def test_research_keeps_citations_and_labels_unread_results(self, search, get_page) -> None:
        search.return_value.text.return_value = [
            {"title": "Source A", "href": "https://one.example/article"},
            {"title": "Duplicate host", "href": "https://one.example/other"},
            {"title": "Source B", "href": "https://two.example/study", "body": "Search summary"},
        ]
        get_page.side_effect = [
            PublicPage("https://one.example/article", "text/html", b"<p>Primary material</p>"),
            OSError("unavailable"),
        ]
        context = SimpleNamespace(config=self.config)
        result = research_topic({"query": "sample research"}, context)
        self.assertIn("[1] Source A\nhttps://one.example/article\npage excerpt: Primary material", result)
        self.assertIn("[2] Source B\nhttps://two.example/study\nsearch snippet only: Search summary", result)
        self.assertEqual(get_page.call_count, 2)
        self.config.set("network_mode", "offline")
        search.reset_mock()
        self.assertIn("Offline mode", research_topic({"query": "sample research"}, context))
        search.assert_not_called()

    @patch("snugger.tools.web._get_page")
    @patch("ddgs.DDGS")
    def test_research_omits_sources_refused_by_network_policy(self, search, fetch) -> None:
        search.return_value.text.return_value = [
            {"title": "Blocked destination", "href": "https://blocked.example/page"},
            {"title": "Public article", "href": "https://public.example/page", "body": "Article snippet"},
        ]
        fetch.side_effect = [NetworkPolicyError("Refused"), OSError("Unavailable")]
        result = research_topic(
            {"query": "wetlands", "format": "markdown"},
            SimpleNamespace(config=self.config),
        )
        self.assertNotIn("https://blocked.example/", result)
        self.assertIn("https://public.example/page", result)
        self.assertIn("Search snippet only", result)

    @patch("ddgs.DDGS")
    def test_explicit_research_respects_strict_confirmation(self, search) -> None:
        self.config.set("confirm_actions", "all")
        with closing(Store(self.config.config_dir / "research.db")) as store:
            gate = SafetyGate(self.config, store, confirmer=lambda _title, _detail: False)
            assistant = Assistant(self.config, store, build_registry(), gate)
            result = assistant.respond(
                "Research with sources: local wetlands",
                ToolContext(config=self.config, store=store),
            )
        self.assertEqual(result, "You declined the action.")
        search.assert_not_called()


if __name__ == "__main__":
    unittest.main()
