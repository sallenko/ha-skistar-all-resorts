"""Tests for the resort's own messages (no Home Assistant needed)."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "skistar_info", Path(__file__).parent.parent / "custom_components" / "skistar_all_resorts" / "info.py"
)
info = importlib.util.module_from_spec(spec)
spec.loader.exec_module(info)

NOTICE = """<div class="c-alert c-alert--highlight"><h3 class="c-alert__heading">Just nu</h3>
<p class="c-alert__description">T7 Trysilgondolen er åpen</p><p class="c-alert__meta">Publicerad: Idag 10:20</p></div>"""
ERROR = """<div class="c-alert c-alert--highlight"><h3 class="c-alert__heading">An error occured</h3>
<p class="c-alert__description">Could not load content.</p></div>"""
GREETING = """<div class="c-prose"><h2 class="c-lpv-overview__heading">Trysil just nu!</h2>
<p>Velkommen til Trysil! </p><p>På toppen i dag er det -6 grader. </p>
<p class="c-lpv-overview__updated">Uppdaterad: Idag 07:45</p></div>"""


def test_both_messages():
    assert info.parse_info(ERROR + NOTICE + GREETING) == {
        "notice": {"title": "Just nu", "text": "T7 Trysilgondolen er åpen", "published": "Idag 10:20"},
        "greeting": {
            "title": "Trysil just nu!",
            "text": "Velkommen til Trysil!\nPå toppen i dag er det -6 grader.",
            "published": "Idag 07:45",
        },
    }


def test_nothing_shown():
    assert info.parse_info(ERROR) == {"notice": None, "greeting": None}


def test_page_language():
    assert info.info_page("trysil", "sv").startswith("/sv/")
    assert info.info_page("trysil", "sv-SE").startswith("/sv/")
    assert info.info_page("trysil", "de") is None
    assert info.info_page("are", "sv") is None
    assert info.info_page("trysil", None) is None


def test_message_is_dropped_only_after_two_readings():
    old = {"notice": {"text": "T7 forsinket"}, "greeting": None}
    gone = {"notice": None, "greeting": None}
    missing = set()
    first = info.keep_until_confirmed(old, gone, missing)
    assert first["notice"] == {"text": "T7 forsinket"}
    # Back again: nothing happened, and the count starts over.
    back = info.keep_until_confirmed(first, old, missing)
    assert back == old and not missing
    first = info.keep_until_confirmed(back, gone, missing)
    assert info.keep_until_confirmed(first, gone, missing) == gone


def test_changed_message_is_used_at_once():
    new = {"notice": {"text": "T7 åpen"}, "greeting": None}
    assert info.keep_until_confirmed({"notice": {"text": "T7 forsinket"}, "greeting": None}, new, set()) == new
