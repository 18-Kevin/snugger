from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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
)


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


if __name__ == "__main__":
    unittest.main()
