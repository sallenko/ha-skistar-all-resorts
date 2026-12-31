"""The resort's own messages: the "Right now" operations notice and the daily greeting."""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

# Pages with the same two messages in another language: {resort: {Home Assistant language: page}}.
# A resort or language that is not listed uses the English page.
INFO_PAGES: dict[str, dict[str, str]] = {
    "trysil": {"sv": "/sv/vara-skidorter/trysil/vinter-i-trysil/vader-och-backar/"},
}


def info_page(resort: str, language: str | None) -> str | None:
    """Path of the page in the user's language, or None when only the English page is known."""
    return INFO_PAGES.get(resort, {}).get((language or "").split("-")[0].lower())


def keep_until_confirmed(
    old: dict[str, Any], new: dict[str, Any], missing: set[str]
) -> dict[str, Any]:
    """Drop a message only when it is gone in two readings in a row.

    One incomplete page would otherwise remove a message and bring the same one back as if it were new.
    `missing` holds the keys that were gone in the previous reading and is updated here.
    """
    result = dict(new)
    for key in new:
        if new[key] is None and old.get(key) and key not in missing:
            missing.add(key)
            result[key] = old[key]
        else:
            missing.discard(key)
    return result


def _text(node: Any) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip() if node else ""


def _after_label(text: str) -> str:
    """"Published: Today 09:01" -> "Today 09:01", in any language."""
    label, sep, rest = text.partition(": ")
    return rest.strip() if sep else label.strip()


def parse_info(html: str) -> dict[str, dict[str, str] | None]:
    """Return {"notice": ..., "greeting": ...}; each is {title, text, published} or None when not shown."""
    soup = BeautifulSoup(html, "html.parser")
    notice = None
    for box in soup.select(".c-alert--highlight"):
        text = _text(box.select_one(".c-alert__description"))
        published = _text(box.select_one(".c-alert__meta"))
        # The page also holds hidden "could not load" alerts; only a real notice has a publishing time.
        if text and published:
            notice = {
                "title": _text(box.select_one(".c-alert__heading")),
                "text": text,
                "published": _after_label(published),
            }
            break
    greeting = None
    heading = soup.select_one(".c-lpv-overview__heading")
    if heading and heading.parent:
        lines = [
            _text(p) for p in heading.parent.select("p, li") if "c-lpv-overview__updated" not in (p.get("class") or [])
        ]
        text = "\n".join(line for line in lines if line)
        if text:
            greeting = {
                "title": _text(heading),
                "text": text,
                "published": _after_label(_text(heading.parent.select_one(".c-lpv-overview__updated"))),
            }
    return {"notice": notice, "greeting": greeting}
