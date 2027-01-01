"""SkiStar's hourly temperature forecast: the page behind "Show details" in an area's weather box."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import html as html_lib
import re
from typing import Any

from bs4 import BeautifulSoup

# The skiing day that the span covers, in the resort's local time.
DAY_FROM = 8
DAY_TO = 17
STATIONS = ("top", "valley")

PATH = re.compile(r'"(/Lpv/Forecast\?[^"]+)"')
HOUR = re.compile(r"\b(\d{1,2}):\d{2}\s*[-–]\s*\d{1,2}:\d{2}")
TEMPERATURE = re.compile(r"([-−–]?)\s*(\d+(?:[.,]\d+)?)\s*°")
TOMORROW = re.compile(r"\b(tomorrow|i morgon|i morgen)\b", re.I)
# SkiStar writes the weekday in Swedish also on the English page.
WEEKDAYS = (
    ("måndag", "mandag", "monday"), ("tisdag", "tirsdag", "tuesday"), ("onsdag", "wednesday"),
    ("torsdag", "thursday"), ("fredag", "friday"), ("lördag", "lørdag", "saturday"),
    ("söndag", "søndag", "sunday"),
)

# {ISO date: {hour: {"top": °C, "valley": °C}}}. Hours are text, since the saved copy is JSON.
Forecast = dict[str, dict[str, dict[str, float]]]


def forecast_path(area_html: str) -> str | None:
    """The address of an area's forecast. Its area names differ from those in the page addresses."""
    match = PATH.search(area_html)
    return html_lib.unescape(match[1]) if match else None


def _day(heading: str, today: date) -> date:
    """The day a heading is about: its weekday, else "tomorrow", else today."""
    for word in re.findall(r"\w+", heading.lower()):
        for number, names in enumerate(WEEKDAYS):
            if word in names:
                return today + timedelta(days=(number - today.weekday()) % 7)
    return today + timedelta(days=1) if TOMORROW.search(heading) else today


def _temperature(text: str) -> float | None:
    match = TEMPERATURE.search(text)
    if not match:
        return None
    value = float(match[2].replace(",", "."))
    return -value if match[1] and value else value


def parse_forecast(html: str, today: date) -> Forecast:
    """The hourly temperatures on a forecast page, per day and hour."""
    days: Forecast = {}
    day = today
    for node in BeautifulSoup(html, "html.parser").select(
        ".c-lpv__modal-section-heading, .c-lpv-info-weather-summary"
    ):
        if "c-lpv__modal-section-heading" in node.get("class", []):
            day = _day(node.get_text(" ", strip=True), today)
            continue
        heading = node.select_one(".c-lpv-info-weather-summary__heading")
        hour = HOUR.search(heading.get_text(" ", strip=True)) if heading else None
        values = [
            _temperature(text.get_text(" ", strip=True)) if text else None
            for text in (
                item.select_one(".c-lpv-info-weather__text")
                for item in node.select(".c-lpv-info-weather-summary__item")
            )
        ]
        if not hour or len(values) != len(STATIONS):  # e.g. the "Right now" box
            continue
        row = {name: value for name, value in zip(STATIONS, values) if value is not None}
        if row:
            days.setdefault(day.isoformat(), {})[str(int(hour[1]))] = row
    return days


def merge_forecast(old: Forecast, new: Forecast, today: date) -> Forecast:
    """Newer hours replace older ones. Hours that SkiStar no longer shows stay until the day is over."""
    first = today.isoformat()
    return {
        day: {**old.get(day, {}), **new.get(day, {})}
        for day in sorted({*old, *new}) if day >= first
    }


def day_span(forecast: Forecast | None, station: str, now: datetime) -> dict[str, Any] | None:
    """Lowest and highest temperature in the skiing day: today until it is over, then tomorrow."""
    is_today = now.time() < time(DAY_TO)
    day = (now.date() if is_today else now.date() + timedelta(days=1)).isoformat()
    hours = (forecast or {}).get(day, {})
    values = [
        hours[str(hour)][station]
        for hour in range(DAY_FROM, DAY_TO) if station in hours.get(str(hour), {})
    ]
    if not values:
        return None
    return {
        "min": min(values), "max": max(values), "date": day,
        "day": "today" if is_today else "tomorrow", "hours": len(values),
    }
