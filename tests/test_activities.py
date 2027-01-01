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
    assert (query["fromDate"], query["toDate"]) == ("2026-12-31", "2027-01-07")
    assert [activities.calendar_language(x) for x in ("sv-SE", "nb", "de", None)] == ["sv", "no", "en", "en"]


def row(start="15:00", area="Turistsenteret", day="2027-01-01", ident="vm"):
    return {"id": ident, "date": day, "start": start, "end": "15:30", "title": "Valles VM", "area": area,
            "place": "", "description": ""}


def test_id_is_the_same_in_every_language():
    ids = {activities.parse_activities([{**item("2027-01-01", "VM", ("A", "15:00", "15:30", "")), "Id": x}])[0]["id"]
           for x in ("61b3_sv_2027-01-01", "61b3_no_2027-01-01", "61b3_2027-01-01")}
    assert ids == {"61b3"}


def test_removed_after_two_readings():
    both, one, missing = [row(), row(area="Høyfjellssenteret")], [row(area="Høyfjellssenteret")], {}
    rows = activities.keep_removed(both, one, missing, "2027-01-01")
    assert len(rows) == 2 and not any(r.get("removed") for r in rows) and len(missing) == 1
    rows = activities.keep_removed(rows, one, missing, "2027-01-01")
    assert [(r["area"], r.get("removed", False)) for r in rows] == [("Høyfjellssenteret", False), ("Turistsenteret", True)]
    assert "moved_to" not in rows[1] and not missing
    # still there at the next reading, gone the day after
    assert activities.keep_removed(rows, one, missing, "2027-01-01") == rows
    assert activities.keep_removed(rows, [row(day="2027-01-08")], missing, "2027-01-02") == [row(day="2027-01-08")]


def test_one_incomplete_reading_and_back_again():
    both, one, missing = [row(), row(area="Høyfjellssenteret")], [row(area="Høyfjellssenteret")], {}
    rows = activities.keep_removed(both, one, missing, "2027-01-01")
    assert activities.keep_removed(rows, both, missing, "2027-01-01") == sorted(both, key=activities._order)
    assert not missing
    removed = [{**row(), "removed": True}]
    assert activities.keep_removed(removed, [row()], missing, "2027-01-01") == [row()]


def test_moved_to_another_time():
    missing = {}
    rows = activities.keep_removed([row()], [row("14:00")], missing, "2027-01-01")
    rows = activities.keep_removed(rows, [row("14:00")], missing, "2027-01-01")
    assert [(r["start"], r.get("removed"), r.get("moved_to")) for r in rows] == [("14:00", None, None), ("15:00", True, "14:00")]


def test_empty_answer_changes_nothing():
    missing = {}
    for _ in range(3):
        assert activities.keep_removed([row()], [], missing, "2027-01-01") == [row()]
    assert activities.keep_removed([], [row()], missing, "2027-01-01") == [row()]
