"""Search, page reading, weather and headlines."""

from __future__ import annotations

import re

import requests

from .base import ToolContext, tool

# Identify the app honestly while staying compatible with sites that only
# serve ordinary browser-shaped clients.
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Snugger/1.0"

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
)
def web_search(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "What should I search for?"
    limit = max(1, min(10, int(args.get("max_results", 5) or 5)))
    try:
        from ddgs import DDGS

        results = DDGS().text(query, max_results=limit)
    except Exception as exc:
        return f"The search did not go through: {exc}"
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
)
def fetch_page(args: dict, ctx: ToolContext) -> str:
    url = str(args.get("url", "")).strip()
    if not re.match(r"^https?://", url, re.I):
        return "I can only read http or https pages."
    try:
        response = requests.get(
            url, headers={"User-Agent": USER_AGENT}, timeout=15, stream=True
        )
        response.raise_for_status()
        content = response.raw.read(2_500_000, decode_content=True)
        content_type = response.headers.get("content-type", "")
    except Exception as exc:
        return f"I could not open that page: {exc}"
    if "html" not in content_type and "text" not in content_type:
        return f"That link is {content_type or 'not a web page'}, so I left it alone."
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(content, "lxml")
        for tag in soup(["script", "style", "nav", "footer", "aside", "form"]):
            tag.decompose()
        text = " ".join(soup.get_text(" ").split())
    except Exception:
        text = re.sub(r"<[^>]+>", " ", content.decode("utf-8", errors="replace"))
        text = " ".join(text.split())
    if len(text) > 7000:
        text = text[:7000] + "…"
    return text or "That page had no readable text."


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
)
def weather(args: dict, ctx: ToolContext) -> str:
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
        return f"The weather service did not answer: {exc}"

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
)
def news(args: dict, ctx: ToolContext) -> str:
    topic = str(args.get("topic", "")).strip()
    query = topic or "top stories"
    try:
        from ddgs import DDGS

        items = DDGS().news(query, max_results=6)
    except Exception as exc:
        return f"I could not fetch the news: {exc}"
    if not items:
        return f"No recent headlines for {query}."
    lines = [f"Headlines for {query}:"]
    for item in items:
        title = item.get("title") or "Untitled"
        source = item.get("source") or ""
        date = item.get("date") or ""
        lines.append(f"• {title} — {source} {date}".strip())
    return "\n".join(lines)
