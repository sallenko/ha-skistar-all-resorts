"""Valle's programme: the children's activities in SkiStar's activity calendar."""

from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any

CALENDAR_PATH = "/__api/calendar/find/"
VALLE_CATEGORY = "5fa13880c9e29924c09d74f5"
DAYS_AHEAD = 5
LANGUAGES = ("sv", "no", "en")


def calendar_query(resort: str, today: date) -> dict[str, Any]:
    """The same query that SkiStar's own activity page sends, for today and the next days."""
    return {
        "fromDate": today.isoformat(),
        "toDate": (today + timedelta(days=DAYS_AHEAD)).isoformat(),
        "destinationFilter": resort,
        "areaFilter": [],
        "categoryFilter": [VALLE_CATEGORY],
        "organizerFilter": [],
        "skip": 0,
        "take": 100,
    }


def calendar_language(language: str | None) -> str:
    code = (language or "").split("-")[0].lower()
    code = {"nb": "no", "nn": "no"}.get(code, code)
    return code if code in LANGUAGES else "en"


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def parse_activities(data: Any) -> list[dict[str, str]]:
    """One row per activity, area and time: {date, start, end, title, area, place, description}, in time order."""
    rows = []
    for item in data if isinstance(data, list) else []:
        # The id ends with the date, e.g. "61b3..._sv_2027-01-01"; the written date depends on the language.
        day = re.search(r"_(\d{4}-\d{2}-\d{2})$", str(item.get("Id") or ""))
        title = _clean(item.get("Heading"))
        if not day or not title:
            continue
        for area in item.get("Areas") or []:
            for time in area.get("Occurrences") or []:
                rows.append({
                    "date": day[1],
                    "start": _clean(time.get("StartTime")),
                    "end": _clean(time.get("EndTime")),
                    "title": title,
                    "area": _clean((area.get("Info") or {}).get("Name")),
                    "place": _clean(time.get("LocationDescription")),
                    "description": _clean(item.get("Description")),
                })
    return sorted(rows, key=lambda r: (r["date"], r["start"], r["area"]))
