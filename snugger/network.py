"""Central rules for where Snugger may connect.

Every outbound AI request, model catalogue request and online tool goes through
this module. A provider name is never evidence that an endpoint is local: the
URL is parsed and classified each time. That keeps a remote server labelled
"Ollama" from bypassing the cloud switch.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse, urlunparse

MODES = ("cloud", "private", "offline")
CLOUD_PROVIDERS = {"gemini", "openai", "anthropic", "openrouter"}

MODE_LABELS = {
    "cloud": "Cloud and local",
    "private": "Private · local AI only",
    "offline": "Offline · no network",
}

MODE_DESCRIPTIONS = {
    "cloud": (
        "Hosted AI providers may receive the conversation and the tool results a "
        "request needs. Local models still work."
    ),
    "private": (
        "No hosted AI. Models must run on this PC. Mail, weather and web pages "
        "still connect only when you explicitly use those features."
    ),
    "offline": (
        "No network connections at all. Only a model running on this PC can "
        "answer; web, mail, weather and model downloads are unavailable."
    ),
}


class NetworkPolicyError(PermissionError):
    """A request is refused before any socket is opened."""


@dataclass(frozen=True)
class Endpoint:
    url: str
    scheme: str
    host: str
    loopback: bool
    private_network: bool


def effective_mode(config: Any) -> str:
    """Return the active mode, including older ``cloud_enabled`` settings."""
    configured = str(config.get("network_mode", "") or "").strip().lower()
    if configured not in MODES:
        configured = ""
    if not bool(config.get("cloud_enabled", True)) and configured == "":
        return "private"
    if not bool(config.get("cloud_enabled", True)) and configured == "cloud":
        # The old kill switch always wins so existing settings cannot be
        # silently overridden by a stale network_mode value.
        return "private"
    return configured or "cloud"


def mode_label(config: Any) -> str:
    return MODE_LABELS[effective_mode(config)]


def _host_is_loopback(host: str) -> bool:
    name = (host or "").strip("[]").lower()
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def _host_is_private_network(host: str) -> bool:
    name = (host or "").strip("[]").lower()
    if _host_is_loopback(name) or name.endswith(".local"):
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        # Browsers and sockets accept integer (2130706433), hexadecimal
        # (0x7f000001) and shortened IPv4 forms. Normalise those before the
        # private-range check so they cannot sneak past a literal-IP test.
        try:
            address = ipaddress.ip_address(socket.inet_ntoa(socket.inet_aton(name)))
        except OSError:
            return False
    # Reject anything that is not globally routable. This also covers
    # carrier-grade NAT (100.64.0.0/10), documentation ranges and IPv4-mapped
    # IPv6 loopback addresses that `is_private` alone can leave out. Multicast
    # is not a valid TCP target either.
    return bool(not address.is_global or address.is_multicast)


def parse_endpoint(raw: str) -> Endpoint:
    value = (raw or "").strip()
    if not value:
        raise NetworkPolicyError("This provider needs a base URL.")
    parsed = urlparse(value)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise NetworkPolicyError("Only http and https endpoints are supported.")
    if parsed.username or parsed.password:
        raise NetworkPolicyError("Do not put usernames or passwords in a base URL.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise NetworkPolicyError("That base URL has no host name.")
    if parsed.fragment:
        value = urlunparse(parsed._replace(fragment=""))
    return Endpoint(
        url=value.rstrip("/"),
        scheme=parsed.scheme.lower(),
        host=host,
        loopback=_host_is_loopback(host),
        private_network=_host_is_private_network(host),
    )


def validate_base_url(raw: str) -> str:
    """Validate shape only; use :func:`check_ai_endpoint` before any request."""
    return parse_endpoint(raw).url


def check_ai_endpoint(
    config: Any,
    provider: str,
    base_url: str,
    *,
    allow_http_loopback: bool = True,
) -> str:
    """Validate an AI endpoint against the active network mode.

    Returns the normalised URL. Raises :class:`NetworkPolicyError` when the URL
    is malformed or the active mode forbids it.
    """
    mode = effective_mode(config)
    endpoint = parse_endpoint(base_url)
    if mode in {"private", "offline"} and not endpoint.loopback:
        if mode == "offline":
            raise NetworkPolicyError(
                "Offline mode is on, so Snugger cannot connect to that model. "
                "Use a model running on this PC."
            )
        raise NetworkPolicyError(
            "Private mode is on, so the model must run on this PC. A remote "
            "endpoint would send your conversation off the device."
        )
    if endpoint.scheme != "https" and not endpoint.loopback:
        raise NetworkPolicyError(
            "A remote model endpoint must use https. Plain http is only allowed "
            "for a server on this PC."
        )
    if endpoint.scheme == "http" and not (allow_http_loopback and endpoint.loopback):
        raise NetworkPolicyError(
            "Plain http is only allowed for a model running on this PC."
        )
    return endpoint.url


def check_cloud_allowed(config: Any, label: str = "This cloud provider") -> None:
    """Gemini has no configurable base URL, so gate it by provider identity."""
    mode = effective_mode(config)
    if mode != "cloud":
        raise NetworkPolicyError(
            f"{label} is a hosted service, and {MODE_LABELS[mode]} is on. "
            "Switch the network mode to Cloud and local, or use a local model."
        )


def check_online_feature(config: Any, feature: str) -> None:
    """Block a user-facing online feature when the app is fully offline."""
    if effective_mode(config) == "offline":
        raise NetworkPolicyError(
            f"{feature} needs the network, but Offline mode is on. "
            "Turn it off in Settings → Permissions when you want to reconnect."
        )


def check_public_web_url(raw: str) -> str:
    """Validate a page Snugger is about to read for the person.

    A model can suggest any link. Public web pages only: loopback, link-local
    and private-network addresses would let a page reach devices on the same
    network, so they are refused before a socket is opened.
    """
    endpoint = parse_endpoint(raw)
    if endpoint.loopback or endpoint.private_network:
        raise NetworkPolicyError(
            "That link points to this PC or a local network device, so Snugger "
            "will not read it. Only public web pages can be opened."
        )
    return endpoint.url


def check_public_web_resolution(raw: str) -> str:
    """Also check the addresses a public hostname actually resolves to.

    The literal check alone would let a normal-looking name that resolves to
    ``127.0.0.1`` reach a local service. Resolve once here, before the request;
    a DNS server that changes its answer between this check and the connection
    remains outside the threat model.
    """
    url = check_public_web_url(raw)
    host = parse_endpoint(url).host
    try:
        results = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise NetworkPolicyError(
            f"That website's address could not be found: {exc}"
        ) from exc
    for result in results:
        address = str(result[4][0])
        if _host_is_private_network(address):
            raise NetworkPolicyError(
                "That link resolves to this PC or a local network device, so "
                "Snugger will not read it. Only public web pages can be opened."
            )
    return url


def endpoint_is_local(raw: str) -> bool:
    try:
        return parse_endpoint(raw).loopback
    except NetworkPolicyError:
        return False
