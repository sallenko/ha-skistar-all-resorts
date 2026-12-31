"""Tests for Valle's programme (no Home Assistant needed)."""

from datetime import date
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "skistar_activities", Path(__file__).parent.parent / "custom_components" / "skistar_all_resorts" / "activities.py"
)
activities = importlib.util.module_from_spec(spec)
spec.loader.exec_module(activities)


def item(day, title, *areas):
    return {"Id": f"abc_sv_{day}", "Heading": title, "Description": "Kom\noch dansa!", "Areas": [
        {"Info": {"Name": name}, "Occurrences": [{"StartTime": s, "EndTime": e, "LocationDescription": place}]}
        for name, s, e, place in areas
    ]}


def test_rows_in_time_order():
    rows = activities.parse_activities([
        item("2027-01-04", "Valles show", ("Turistsenteret", "13:30", "14:00", "Valles scen,  Barnområdet"),
             ("Høyfjellssenteret", "13:30", "14:00", None)),
        item("2027-01-01", "Valles VM", ("Turistsenteret", "15:00", "15:30", "Lift T6")),
    ])
    assert [(r["date"], r["area"]) for r in rows] == [
        ("2027-01-01", "Turistsenteret"), ("2027-01-04", "Høyfjellssenteret"), ("2027-01-04", "Turistsenteret")]
    assert rows[1]["place"] == "" and rows[2]["place"] == "Valles scen, Barnområdet"
    assert rows[0]["description"] == "Kom och dansa!"


def test_unexpected_answers():
    assert activities.parse_activities({"error": 1}) == []
    assert activities.parse_activities([{"Id": "x", "Heading": "y"}]) == []


def test_query_and_language():
    query = activities.calendar_query("trysil", date(2026, 12, 31))
    assert (query["fromDate"], query["toDate"]) == ("2026-12-31", "2027-01-05")
    assert [activities.calendar_language(x) for x in ("sv-SE", "nb", "de", None)] == ["sv", "no", "en", "en"]
