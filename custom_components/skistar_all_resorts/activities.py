"""Valle's programme: the children's activities in SkiStar's activity calendar."""

from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any

CALENDAR_PATH = "/__api/calendar/find/"
VALLE_CATEGORY = "5fa13880c9e29924c09d74f5"
DAYS_AHEAD = 7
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
    """One row per activity, area and time: {id, date, start, end, title, area, place, description}, in time order."""
    rows = []
    for item in data if isinstance(data, list) else []:
        # The id ends with the date, e.g. "61b3..._sv_2027-01-01"; the written date depends on the language.
        day = re.search(r"_(\d{4}-\d{2}-\d{2})$", str(item.get("Id") or ""))
        # The same activity keeps its id without the language and the date.
        title = _clean(item.get("Heading"))
        if not day or not title:
            continue
        for area in item.get("Areas") or []:
            for time in area.get("Occurrences") or []:
                rows.append({
                    "id": re.sub(r"(_[a-z]{2})?_[\d-]+$", "", str(item["Id"])),
                    "date": day[1],
                    "start": _clean(time.get("StartTime")),
                    "end": _clean(time.get("EndTime")),
                    "title": title,
                    "area": _clean((area.get("Info") or {}).get("Name")),
                    "place": _clean(time.get("LocationDescription")),
                    "description": _clean(item.get("Description")),
                })
    return sorted(rows, key=_order)


def _order(row: dict[str, Any]) -> tuple[str, str, str]:
    return row["date"], row["start"], row["area"]


def _key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return row["id"], row["date"], row["area"], row["start"]


def keep_removed(
    known: list[dict[str, Any]], new: list[dict[str, Any]], missing: dict[tuple, str], today: str
) -> list[dict[str, Any]]:
    """The new programme, plus the activities that SkiStar has taken out of it since the last reading.

    SkiStar leaves activities that are over in the calendar, so one that is gone was taken out on purpose.
    It gets `removed`: True, and `moved_to` when the same activity got another time that day. It counts only
    when it is gone in two readings in a row. `missing` holds the ones gone in the previous reading, with
    their new time if any, and is updated here. An empty answer says nothing about single activities.
    """
    kept = [row for row in known if row["date"] >= today]
    if not new:
        return kept
    known_keys = {_key(row) for row in known}
    new_keys = {_key(row) for row in new}
    gone = {}
    result = list(new)
    for row in kept:
        key = _key(row)
        if key in new_keys:
            continue
        if not row.get("removed"):
            if key in missing:
                row = {**row, "removed": True}
                if missing[key]:
                    row["moved_to"] = missing[key]
            else:
                gone[key] = next(
                    (n["start"] for n in new if _key(n)[:3] == key[:3] and _key(n) not in known_keys), ""
                )
        result.append(row)
    missing.clear()
    missing.update(gone)
    return sorted(result, key=_order)
