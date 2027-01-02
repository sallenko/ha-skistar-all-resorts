"""Async fetching of SkiStar pages."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import aiohttp

from .activities import CALENDAR_PATH, calendar_language, calendar_query, parse_activities
from .const import ORIGIN, REQUEST_TIMEOUT, RESORTS, USER_AGENT
from .forecast import Forecast, forecast_path, parse_forecast
from .info import info_page, parse_info
from .schedule import parse_schedule
from .scraper import build_area, keep_map, parse_food, parse_items, parse_notice, parse_webcams, safe_path


class SkiStarError(Exception):
    """Raised when SkiStar's pages can't be read or understood."""


class SkiStarClient:
    """Reads public SkiStar pages."""

    def __init__(self, session: aiohttp.ClientSession, resort: str) -> None:
        self._session = session
        self._resort_key = resort
        self._resort = RESORTS[resort]

    async def _get(self, path: str) -> str:
        path = safe_path(path)
        if not path:
            raise SkiStarError("invalid path")
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                response = await self._session.get(
                    ORIGIN + path, headers={"User-Agent": USER_AGENT}
                )
                response.raise_for_status()
                return (await response.read()).decode("utf-8", "replace")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SkiStarError(str(err)) from err

    def _area_path(self, slug: str) -> str:
        base = self._resort["base"]
        return f"{base}/SimpleView/" if slug == self._resort["single"] else f"{base}/{slug}/SimpleView/"

    async def async_get_area(self, slug: str) -> dict[str, Any]:
        """Fetch one area (lifts, slopes, weather, map)."""
        html = await self._get(self._area_path(slug))
        _, map_path = await asyncio.to_thread(parse_items, html)
        map_html = None
        if map_path:
            try:
                map_html = await self._get(map_path)
            except SkiStarError:
                map_html = None  # still useful without marker positions
        area = await asyncio.to_thread(build_area, html, map_html)
        if area is None:
            raise SkiStarError(f"unexpected page layout for {slug}")
        area.pop("map_path", None)
        area["forecast_path"] = forecast_path(html)
        return area

    async def async_get_area_status(self, slug: str, previous: dict[str, Any]) -> dict[str, Any]:
        """Fetch one area's lifts, queues, slopes and weather, without reading its map page again."""
        html = await self._get(self._area_path(slug))
        area = await asyncio.to_thread(build_area, html, None)
        if area is None:
            raise SkiStarError(f"unexpected page layout for {slug}")
        area.pop("map_path", None)
        area["forecast_path"] = forecast_path(html)
        return keep_map(area, previous)

    async def async_get_forecast(self, path: str, today: date) -> Forecast:
        """Fetch an area's hourly temperature forecast."""
        return await asyncio.to_thread(parse_forecast, await self._get(path), today)

    async def async_get_notice(self) -> dict[str, str] | None:
        """Fetch the resort's current "Right now" notice (shown on the resort's weather-and-slopes page)."""
        return await asyncio.to_thread(parse_notice, await self._get(self._resort["base"] + "/"))

    async def async_get_info(self, language: str | None) -> dict[str, dict[str, str] | None]:
        """Fetch the "Right now" notice and the daily greeting, in the given language when SkiStar's page is known."""
        path = info_page(self._resort_key, language) or self._resort["base"] + "/"
        return await asyncio.to_thread(parse_info, await self._get(path))

    async def async_get_activities(self, today: date, language: str | None) -> list[dict[str, str]]:
        """Fetch Valle's programme for today and the next days."""
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                response = await self._session.post(
                    ORIGIN + CALENDAR_PATH,
                    json=calendar_query(self._resort_key, today),
                    headers={
                        "User-Agent": USER_AGENT,
                        "Accept": "application/json",
                        "Accept-Language": calendar_language(language),
                    },
                )
                response.raise_for_status()
                return parse_activities(await response.json(content_type=None))
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise SkiStarError(str(err)) from err

    async def async_get_webcams(self) -> list[dict[str, str]]:
        """Fetch the resort's webcam list with each camera's current snapshot id."""
        return await asyncio.to_thread(parse_webcams, await self._get(self._resort["webcams"] + "WebCamList/"))

    async def async_get_food(self) -> list[dict[str, Any]]:
        """Fetch the resort's public "Food and entertainment" listing (restaurants, bars, cafés)."""
        return await asyncio.to_thread(parse_food, await self._get(self._resort["food"]))

    async def async_get_schedule(self) -> list[dict[str, Any]] | None:
        """Fetch the season opening-hours windows (None when this resort's page isn't supported)."""
        path = self._resort.get("schedule")
        return parse_schedule(await self._get(path), self._resort.get("schedule_areas")) if path else None
