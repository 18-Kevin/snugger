"""Search, page reading, weather and headlines."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote, urljoin

import requests
from urllib3 import HTTPConnectionPool, HTTPSConnectionPool, Timeout
from urllib3.exceptions import ConnectTimeoutError, HTTPError
from urllib3.util import parse_url

from .. import __version__
from ..network import (
    NetworkPolicyError,
    check_online_feature,
    check_public_web_url,
    public_web_route,
)
from ..research import REPORT_MARKER
from .base import ToolContext, ToolError, tool


def _offline(ctx: ToolContext, feature: str) -> str:
    try:
        check_online_feature(ctx.config, feature)
    except NetworkPolicyError as exc:
        return str(exc)
    return ""


@dataclass(frozen=True)
class PublicPage:
    url: str
    content_type: str
    content: bytes


def _get_page(url: str) -> PublicPage:
    """Fetch a public page with a fresh verified route for every redirect."""
    for _ in range(6):
        route = public_web_route(url)
        parsed = parse_url(route.url)
        headers = {"Host": parsed.netloc, "User-Agent": USER_AGENT}
        timeout = Timeout(connect=4, read=10)
        for address in route.addresses[:3]:
            # Pass a numeric address to the socket and keep the public hostname
            # for virtual hosting, TLS SNI and certificate verification.
            if parsed.scheme == "https":
                pool = HTTPSConnectionPool(
                    address, route.port, timeout=timeout, cert_reqs="CERT_REQUIRED",
                    ca_certs=requests.certs.where(), server_hostname=route.host,
                    assert_hostname=route.host,
                )
            else:
                pool = HTTPConnectionPool(address, route.port, timeout=timeout)
            try:
                response = pool.urlopen(
                    "GET", parsed.request_uri, headers=headers,
                    redirect=False, retries=False, preload_content=False,
                )
                try:
                    if response.status in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location", "").strip()
                        if not location:
                            raise ToolError("That page redirected without saying where.")
                        url = urljoin(route.url, location)
                        break
                    if not 200 <= response.status < 300:
                        raise ToolError(f"That website returned HTTP {response.status}.")
                    content_type = response.headers.get("content-type", "").lower()
                    body = (
                        response.read(2_500_000, decode_content=True)
                        if "html" in content_type or "text" in content_type else b""
                    )
                    return PublicPage(route.url, content_type, body)
                finally:
                    response.close()
            except ConnectTimeoutError:
                continue
            finally:
                pool.close()
        else:
            raise ToolError("Snugger could not connect to that public website.")
    raise ToolError("That page redirected too many times, so I stopped.")

# Identify the app honestly while staying compatible with sites that only
# serve ordinary browser-shaped clients.
USER_AGENT = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Snugger/{__version__}"

WEATHER_CODES = {
    0: "clear",
    1: "mostly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "foggy",
    48: "freezing fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    80: "rain showers",
    81: "heavy showers",
    82: "violent showers",
    95: "a thunderstorm",
    96: "a thunderstorm with hail",
    99: "a severe thunderstorm",
}


@tool(
    "web_search",
    "Search the web and return a handful of results with titles, links and snippets.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "max_results": {"type": "integer"},
        },
        "required": ["query"],
    },
    category="web",
    untrusted_output=True,
)
def web_search(args: dict, ctx: ToolContext) -> str:
    blocked = _offline(ctx, "Web search")
    if blocked:
        return blocked
    query = str(args.get("query", "")).strip()
    if not query:
        return "What should I search for?"
    limit = max(1, min(10, int(args.get("max_results", 5) or 5)))
    try:
        from ddgs import DDGS

        results = DDGS().text(query, max_results=limit)
    except Exception as exc:
        raise ToolError(f"The search did not go through: {exc}") from exc
    if not results:
        return f"No results for {query!r}."
    lines = [f"Results for {query!r}:"]
    for item in results:
        title = item.get("title") or "Untitled"
        link = item.get("href") or item.get("url") or ""
        body = (item.get("body") or "").strip()
        if len(body) > 220:
            body = body[:220] + "…"
        lines.append(f"• {title}\n  {link}\n  {body}")
    return "\n".join(lines)


@tool(
    "fetch_page",
    "Open a web page and return its readable text. Use after web_search when a "
    "result needs detail.",
    {
        "type": "object",
        "properties": {"url": {"type": "string"}},
        "required": ["url"],
    },
    category="web",
    untrusted_output=True,
)
def fetch_page(args: dict, ctx: ToolContext) -> str:
    blocked = _offline(ctx, "Reading a web page")
    if blocked:
        return blocked
    url = str(args.get("url", "")).strip()
    if not re.match(r"^https?://", url, re.I):
        return "I can only read http or https pages."
    try:
        page = _get_page(url)
    except ToolError:
        raise
    except NetworkPolicyError as exc:
        raise ToolError(str(exc)) from exc
    except Exception as exc:
        raise ToolError(f"I could not open that page: {exc}") from exc
    if "html" not in page.content_type and "text" not in page.content_type:
        return f"That link is {page.content_type or 'not a web page'}, so I left it alone."
    return _readable_text(page) or "That page had no readable text."


def _readable_text(page: PublicPage) -> str:
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(page.content, "lxml")
        for tag in soup(["script", "style", "nav", "footer", "aside", "form"]):
            tag.decompose()
        text = " ".join(soup.get_text(" ").split())
    except Exception:
        text = re.sub(r"<[^>]+>", " ", page.content.decode("utf-8", errors="replace"))
        text = " ".join(text.split())
    if len(text) > 7000:
        text = text[:7000] + "…"
    return text


@tool(
    "research_topic",
    "Search the public web and read up to three independent sources on a topic. "
    "Use the numbered links in the answer, identify disagreements, and say "
    "which results could only be checked as search snippets.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string", "maxLength": 400},
            "format": {"type": "string", "enum": ["text", "markdown"]},
        },
        "required": ["query"],
    },
    category="web",
    untrusted_output=True,
)
def research_topic(args: dict, ctx: ToolContext) -> str:
    blocked = _offline(ctx, "Research")
    if blocked:
        return blocked
    query = str(args.get("query", "")).strip()
    if not query:
        return "What topic should I research?"
    stop = getattr(ctx, "stop_event", None)
    if stop is not None and stop.is_set():
        return "Stopped."
    try:
        from ddgs import DDGS

        results = DDGS(timeout=6).text(query[:400], max_results=8)
    except Exception as exc:
        raise ToolError(f"The research search did not finish: {exc}") from exc

    sources: list[tuple[str, str, str, str]] = []
    hosts: set[str] = set()
    attempts = 0
    for result in results or ():
        if stop is not None and stop.is_set():
            return "Stopped."
        if attempts == 4:
            break
        try:
            url = check_public_web_url(str(result.get("href") or result.get("url") or ""))
        except NetworkPolicyError:
            continue
        host = (parse_url(url).host or "").removeprefix("www.")
        if host in hosts:
            continue
        hosts.add(host)
        title = " ".join(str(result.get("title") or "Untitled source").split())[:200]
        excerpt = " ".join(str(result.get("body") or "").split())[:500]
        status = "search snippet only"
        attempts += 1
        try:
            page = _get_page(url)
            readable = _readable_text(page) if page.content.strip() else ""
            if readable:
                url = page.url
                excerpt = readable[:2_400]
                status = "page excerpt"
        except NetworkPolicyError:
            continue
        except (ToolError, OSError, HTTPError):
            pass
        final_host = (parse_url(url).host or "").removeprefix("www.")
        if final_host == host or final_host not in hosts:
            hosts.add(final_host)
            sources.append((title, url, status, excerpt or "(no excerpt available)"))
        if len(sources) == 3:
            break
    if stop is not None and stop.is_set():
        return "Stopped."
    if not sources:
        return "The search returned no usable public sources."
    if args.get("format") == "markdown":
        return _markdown_sources(sources)
    return "\n\n".join(
        f"[{index}] {title}\n{url}\n{status}: {excerpt}"
        for index, (title, url, status, excerpt) in enumerate(sources, 1)
    )


def _markdown_sources(sources: list[tuple[str, str, str, str]]) -> str:
    """Render only validated source URLs as Markdown links."""
    lines = ["## Research sources"]
    for index, (title, url, status, excerpt) in enumerate(sources, 1):
        safe_link = quote(url, safe=":/?[]@!$&'*+,;=%#-._~")
        short = excerpt if len(excerpt) <= 900 else (excerpt[:900].rpartition(" ")[0] or excerpt[:900]) + "…"
        lines.append(
            f"**[{index}. {_markdown_literal(title)}]({safe_link})**\n\n"
            f"*{status.capitalize()}*\n\n"
            f"> {_markdown_literal(short)}"
        )
    return REPORT_MARKER + "\n\n".join(lines)


def _markdown_literal(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+.!|>~\-])", r"\\\1", text)


@tool(
    "weather",
    "Get the current weather and a two-day forecast for the configured city or a "
    "named city.",
    {
        "type": "object",
        "properties": {
            "city": {"type": "string", "description": "Optional city name."}
        },
        "required": [],
    },
    category="web",
    untrusted_output=True,
)
def weather(args: dict, ctx: ToolContext) -> str:
    blocked = _offline(ctx, "Weather")
    if blocked:
        return blocked
    city = str(args.get("city") or ctx.config.get("city") or "").strip()
    if not city:
        return "Tell me your city in Settings, or ask for the weather in a named city."
    try:
        geo = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "en", "format": "json"},
            timeout=12,
        ).json()
        place = (geo.get("results") or [None])[0]
        if not place:
            return f"I could not find a place called {city}."
        forecast = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                "timezone": "auto",
                "forecast_days": 3,
            },
            timeout=15,
        ).json()
    except Exception as exc:
        raise ToolError(f"The weather service did not answer: {exc}") from exc

    current = forecast.get("current", {})
    daily = forecast.get("daily", {})
    description = WEATHER_CODES.get(int(current.get("weather_code", -1)), "mixed weather")
    label = ", ".join(
        part for part in (place.get("name"), place.get("country")) if part
    )
    lines = [
        f"{label}: {description}, {current.get('temperature_2m')}°C "
        f"(feels like {current.get('apparent_temperature')}°C).",
        f"Humidity {current.get('relative_humidity_2m')}%, "
        f"wind {current.get('wind_speed_10m')} km/h, "
        f"rain {current.get('precipitation')} mm.",
    ]
    dates = daily.get("time", [])
    highs = daily.get("temperature_2m_max", [])
    lows = daily.get("temperature_2m_min", [])
    chances = daily.get("precipitation_probability_max", [])
    codes = daily.get("weather_code", [])
    for index in range(1, min(3, len(dates))):
        day = dates[index]
        lines.append(
            f"{day}: {WEATHER_CODES.get(int(codes[index]), 'mixed')}, "
            f"{lows[index]:.0f}–{highs[index]:.0f}°C, "
            f"{chances[index] or 0}% chance of rain."
        )
    return "\n".join(lines)


@tool(
    "news",
    "Get recent headlines, optionally about a topic.",
    {
        "type": "object",
        "properties": {"topic": {"type": "string"}},
        "required": [],
    },
    category="web",
    untrusted_output=True,
)
def news(args: dict, ctx: ToolContext) -> str:
    blocked = _offline(ctx, "News")
    if blocked:
        return blocked
    topic = str(args.get("topic", "")).strip()
    query = topic or "top stories"
    try:
        from ddgs import DDGS

        items = DDGS().news(query, max_results=6)
    except Exception as exc:
        raise ToolError(f"I could not fetch the news: {exc}") from exc
    if not items:
        return f"No recent headlines for {query}."
    lines = [f"Headlines for {query}:"]
    for item in items:
        title = item.get("title") or "Untitled"
        source = item.get("source") or ""
        date = item.get("date") or ""
        lines.append(f"• {title} — {source} {date}".strip())
    return "\n".join(lines)
