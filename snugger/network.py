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
from urllib.parse import urlparse, urlsplit, urlunparse

MODES = ("cloud", "private", "offline")
CLOUD_PROVIDERS = {
    "gemini", "openai", "anthropic", "openrouter",
    "xai", "deepseek", "mistral", "groq",
}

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


@dataclass(frozen=True)
class PublicWebRoute:
    url: str
    host: str
    port: int
    addresses: tuple[str, ...]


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
    return not _is_public_address(address)


_TRANSLATION_PREFIXES = tuple(
    ipaddress.IPv6Network(prefix) for prefix in ("64:ff9b::/96", "64:ff9b:1::/48")
)


def _is_public_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return _is_public_address(address.ipv4_mapped)
        if address.is_site_local or address.sixtofour or address.teredo:
            return False
        if any(address in prefix for prefix in _TRANSLATION_PREFIXES):
            return False
    return address.is_global and not address.is_multicast and not address.is_reserved


def parse_endpoint(raw: str) -> Endpoint:
    value = (raw or "").strip()
    if not value:
        raise NetworkPolicyError("This provider needs a base URL.")
    try:
        parsed = urlparse(value)
        host = (parsed.hostname or "").strip().lower()
        port = parsed.port
    except ValueError as exc:
        raise NetworkPolicyError("That URL has an invalid host or port.") from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise NetworkPolicyError("Only http and https endpoints are supported.")
    if parsed.username is not None or parsed.password is not None:
        raise NetworkPolicyError("Do not put usernames or passwords in a base URL.")
    if not host or port == 0:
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
    value = (raw or "").strip()
    if "\\" in value or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
        raise NetworkPolicyError("That link contains invalid characters.")
    endpoint = parse_endpoint(value)
    host = endpoint.host.removesuffix(".")
    if not host or "%" in host or not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise NetworkPolicyError("That link has an invalid host name.") from exc
    if not host or "%" in host:
        raise NetworkPolicyError("That link has an invalid host name.")
    if _host_is_private_network(host):
        raise NetworkPolicyError(
            "That link points to this PC or a local network device, so Snugger "
            "will not read it. Only public web pages can be opened."
        )
    parsed = urlsplit(value)
    netloc = f"[{host}]" if ":" in host else host
    if parsed.port is not None:
        netloc = f"{netloc}:{parsed.port}"
    return parsed._replace(netloc=netloc, fragment="").geturl()


def check_public_web_resolution(raw: str) -> str:
    """Return the canonical URL after verifying all returned addresses."""
    return public_web_route(raw).url


def public_web_route(raw: str) -> PublicWebRoute:
    """Resolve and validate a route whose numeric addresses can be connected directly."""
    url = check_public_web_url(raw)
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise NetworkPolicyError("That website's address could not be found.") from exc
    addresses: list[str] = []
    for result in results:
        try:
            address = ipaddress.ip_address(result[4][0])
        except ValueError as exc:
            raise NetworkPolicyError("That website has an invalid DNS address.") from exc
        if "%" in str(address) or not _is_public_address(address):
            raise NetworkPolicyError(
                "That link resolves to this PC or a local network device, so "
                "Snugger will not read it. Only public web pages can be opened."
            )
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        addresses.append(str(address))
    if not addresses:
        raise NetworkPolicyError("That website's address could not be found.")
    return PublicWebRoute(url, host, port, tuple(dict.fromkeys(addresses)))


def endpoint_is_local(raw: str) -> bool:
    try:
        return parse_endpoint(raw).loopback
    except NetworkPolicyError:
        return False
