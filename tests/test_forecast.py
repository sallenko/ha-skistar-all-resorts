"""Tests for the hourly temperature forecast (no Home Assistant needed)."""

from datetime import date, datetime
import importlib.util
from pathlib import Path

ROOT = Path(__file__).parent
spec = importlib.util.spec_from_file_location(
    "skistar_forecast", ROOT.parent / "custom_components" / "skistar_all_resorts" / "forecast.py"
)
forecast = importlib.util.module_from_spec(spec)
spec.loader.exec_module(forecast)

FRIDAY = date(2027, 1, 1)


def row(heading, *temperatures):
    items = "".join(
        f'<div class="c-lpv-info-weather-summary__item"><h5 class="c-lpv-info-weather__text">{t} °C</h5></div>'
        for t in temperatures
    )
    return (f'<div class="c-lpv-info-weather-summary"><h5 class="c-lpv-info-weather-summary__heading"> {heading} </h5>'
            f"{items}</div>")


def section(title, *rows):
    return f'<h2 class="c-lpv__modal-section-heading sds-mt-8">{title}</h2><div>{"".join(rows)}</div>'


PAGE = row("Right now", -5, -2) + section(
    "Weather tomorrow lördag", row("07:00 - 08:00", -20, -20), row("08:00 - 09:00", -10, -7),
    row("09:00 - 10:00", -10, -8), row("16:00 - 17:00", -9, 0), row("17:00 - 18:00", -30, -30),
)


def test_page():
    days = forecast.parse_forecast(PAGE, FRIDAY)
    assert list(days) == ["2027-01-02"]
    assert days["2027-01-02"]["8"] == {"top": -10.0, "valley": -7.0}
    assert len(days["2027-01-02"]) == 5


def test_today_and_tomorrow():
    page = section("Weather today", row("14:00 - 15:00", -4, -1)) + section("Weather tomorrow", row("08:00 - 09:00", 1, 2.5))
    assert forecast.parse_forecast(page, FRIDAY) == {
        "2027-01-01": {"14": {"top": -4.0, "valley": -1.0}}, "2027-01-02": {"8": {"top": 1.0, "valley": 2.5}},
    }


def test_page_from_before_midnight():
    """A page that still says "tomorrow lördag" when it has become Saturday is about Saturday."""
    assert list(forecast.parse_forecast(PAGE, date(2027, 1, 2))) == ["2027-01-02"]


def test_error_page():
    assert forecast.parse_forecast("<p>An error occured</p>", FRIDAY) == {}


def test_span_covers_8_to_17_only():
    days = forecast.parse_forecast(PAGE, FRIDAY)
    evening = datetime(2027, 1, 1, 17, 0)
    assert forecast.day_span(days, "top", evening) == {
        "min": -10.0, "max": -9.0, "date": "2027-01-02", "day": "tomorrow", "hours": 3}
    assert forecast.day_span(days, "valley", evening)["max"] == 0.0
    assert forecast.day_span(days, "top", datetime(2027, 1, 1, 16, 59)) is None
    assert forecast.day_span(days, "top", datetime(2027, 1, 2, 16, 59))["day"] == "today"
    assert forecast.day_span(None, "top", evening) is None


def test_passed_hours_stay_until_the_day_is_over():
    old = forecast.parse_forecast(PAGE, FRIDAY)
    saturday = date(2027, 1, 2)
    new = forecast.parse_forecast(section("Weather today", row("16:00 - 17:00", -6, -5)), saturday)
    merged = forecast.merge_forecast(old, new, saturday)
    span = forecast.day_span(merged, "top", datetime(2027, 1, 2, 15, 0))
    assert (span["min"], span["max"], span["hours"]) == (-10.0, -6.0, 3)
    assert forecast.merge_forecast(merged, {}, date(2027, 1, 3)) == {}


def test_path_from_area_page():
    html = (ROOT / "fixtures" / "area_trysil_hogegga.html").read_text(encoding="utf-8")
    assert forecast.forecast_path(html) == "/Lpv/Forecast?lang=en&area=hogegga"
    assert forecast.forecast_path("<p></p>") is None
