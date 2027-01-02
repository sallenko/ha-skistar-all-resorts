"""Data update coordinator."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone, tzinfo
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import hours
from .activities import keep_removed
from .client import SkiStarClient, SkiStarError
from .const import (
    CONF_AREAS, CONF_RESORT, DEFAULT_SCAN_INTERVAL, DOMAIN, INFO_FAST_FROM, INFO_FAST_TO, RESORTS,
)
from .forecast import Forecast, merge_forecast
from .info import keep_until_confirmed

_LOGGER = logging.getLogger(__name__)

type SkiStarConfigEntry = ConfigEntry["SkiStarCoordinator"]


def _drop_repeated(areas: dict[str, Any]) -> None:
    """An item can be listed under several areas; keep it in the first one only."""
    seen: set[str] = set()
    for area in areas.values():
        unique = []
        for item in area["items"]:
            if item["id"] not in seen:
                seen.add(item["id"])
                unique.append(item)
        area["items"] = unique


class SkiStarCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetches all selected areas of a resort."""

    config_entry: SkiStarConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SkiStarConfigEntry, tz: tzinfo) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=DEFAULT_SCAN_INTERVAL
        )
        self.tz = tz
        self.resort = entry.data[CONF_RESORT]
        self.area_slugs: list[str] = entry.options.get(CONF_AREAS) or entry.data[CONF_AREAS]
        self.client = SkiStarClient(async_get_clientsession(hass), self.resort)
        self._info: dict[str, Any] = {}  # latest messages; read by both the full and the quick update
        self._info_missing: set[str] = set()
        self._info_lock = asyncio.Lock()
        self._food: list[dict[str, Any]] | None = None  # fetched once; rarely changes
        self._schedule: list[dict[str, Any]] | None = None
        self._schedule_day = None  # date the season schedule was last fetched
        self._activities: list[dict[str, Any]] | None = None
        self._activities_hour = None  # (date, hour) of the last fetch: once an hour is enough at night
        self._activities_missing: dict[tuple, str] = {}
        # Saved, so that an activity that SkiStar has taken out is still known after a restart.
        self._activities_store: Store[list[dict[str, Any]]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.activities")
        self._forecasts: dict[str, Forecast] | None = None
        self._forecasts_hour: dict[str, Any] = {}  # slug -> (date, hour) of the last fetch
        # Saved, so that the hours that have passed are still known after a restart.
        self._forecasts_store: Store[dict[str, Forecast]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.forecasts")
        self._phases: tuple[Any, dict[str, Any]] | None = None  # (cache key, {slug: phases})

    def now(self) -> datetime:
        """Current time at the resort."""
        return datetime.now(self.tz)

    def _annotated(self, slug: str) -> tuple[list[str] | None, dict[str, dict[str, Any]]] | None:
        """(area hours, {item id: phase info}) for one area, cached per minute and data refresh."""
        area = (self.data or {}).get("areas", {}).get(slug)
        if not area:
            return None
        now = self.now()
        key = (now.strftime("%Y-%m-%d %H:%M"), (self.data or {}).get("updated"))
        if self._phases is None or self._phases[0] != key:
            self._phases = (key, {})
        cache = self._phases[1]
        if slug not in cache:
            cache[slug] = hours.annotate(area, now, (self.data or {}).get("schedule"), slug)
        return cache[slug]

    def area_hours(self, slug: str) -> list[str] | None:
        annotated = self._annotated(slug)
        return annotated[0] if annotated else None

    def phase(self, slug: str, item: dict) -> str:
        annotated = self._annotated(slug)
        entry = annotated[1].get(item["id"]) if annotated else None
        return entry["phase"] if entry else hours.item_phase(item, self.area_hours(slug), self.now())

    def area_name(self, slug: str) -> str:
        return RESORTS[self.resort]["areas"].get(slug, slug)

    async def _async_read_info(self) -> bool:
        """Read the resort's messages; True when they changed. Keeps the last ones when the page can't be read."""
        async with self._info_lock:
            try:
                new = await self.client.async_get_info(self.hass.config.language)
            except SkiStarError as err:
                _LOGGER.debug("Could not update the resort's messages: %s", err)
                return False
            old, self._info = self._info, keep_until_confirmed(self._info, new, self._info_missing)
            return self._info != old

    async def _async_read_status(self) -> dict[str, Any]:
        """Read lifts, queues, slopes and weather again. Keeps an area's last data when its page can't be read."""
        areas = dict(self.data.get("areas", {}))
        for slug, previous in list(areas.items()):
            try:
                areas[slug] = await self.client.async_get_area_status(slug, previous)
            except SkiStarError as err:
                _LOGGER.debug("Could not update the status of %s: %s", slug, err)
        _drop_repeated(areas)
        return areas

    async def async_refresh_quick(self, _now: datetime | None = None) -> None:
        """Quick update of the messages and of the lifts and their queues, while the lifts are open."""
        if self.data is None or not INFO_FAST_FROM <= self.now().time() < INFO_FAST_TO:
            return
        if await self._async_read_info():
            # Not async_set_updated_data: that would restart the timer of the full update every time.
            self.data = {**self.data, "info": self._info}
            self.async_update_listeners()
        areas = await self._async_read_status()
        self.data = {**self.data, "areas": areas, "updated": datetime.now(timezone.utc).isoformat()}
        self.async_update_listeners()

    async def _async_read_activities(self) -> None:
        """Read Valle's programme: every update while the lifts are open, otherwise once an hour."""
        now = self.now()
        hour = (now.date(), now.hour)
        daytime = INFO_FAST_FROM <= now.time() < INFO_FAST_TO
        if self._activities_hour == hour and not daytime and not self._activities_missing:
            return
        if self._activities is None:
            self._activities = await self._activities_store.async_load()
        try:
            new = await self.client.async_get_activities(now.date(), self.hass.config.language)
        except SkiStarError as err:
            _LOGGER.debug("Could not fetch Valle's programme: %s", err)
            return
        self._activities_hour = hour
        rows = keep_removed(self._activities or [], new, self._activities_missing, now.date().isoformat())
        if rows != self._activities:
            self._activities = rows
            await self._activities_store.async_save(rows)

    async def _async_read_forecasts(self, areas: dict[str, Any]) -> None:
        """Read each area's temperature forecast once an hour."""
        now = self.now()
        hour = (now.date(), now.hour)
        if self._forecasts is None:
            self._forecasts = await self._forecasts_store.async_load() or {}
        forecasts = dict(self._forecasts)
        for slug, area in areas.items():
            path = area.get("forecast_path")
            if not path or self._forecasts_hour.get(slug) == hour:
                continue
            try:
                new = await self.client.async_get_forecast(path, now.date())
            except SkiStarError as err:
                _LOGGER.debug("Could not fetch the forecast for %s: %s", slug, err)
                continue
            if not new:
                _LOGGER.debug("No hourly forecast on the page for %s", slug)
                continue
            self._forecasts_hour[slug] = hour
            forecasts[slug] = merge_forecast(forecasts.get(slug, {}), new, now.date())
        if forecasts != self._forecasts:
            self._forecasts = forecasts
            await self._forecasts_store.async_save(forecasts)

    async def _async_update_data(self) -> dict[str, Any]:
        previous = (self.data or {}).get("areas", {})
        areas: dict[str, Any] = {}
        failures = 0
        for slug in self.area_slugs:
            try:
                areas[slug] = await self.client.async_get_area(slug)
            except SkiStarError as err:
                failures += 1
                _LOGGER.warning("Could not update %s: %s", slug, err)
                if slug in previous:
                    areas[slug] = previous[slug]  # keep last good data
        if failures == len(self.area_slugs):
            raise UpdateFailed("SkiStar pages unavailable")
        _drop_repeated(areas)
        try:
            webcams = await self.client.async_get_webcams()
        except SkiStarError as err:
            _LOGGER.debug("Could not update webcams: %s", err)
            webcams = (self.data or {}).get("webcams", [])
        try:
            notice = await self.client.async_get_notice()
        except SkiStarError as err:
            _LOGGER.debug("Could not update notice: %s", err)
            notice = (self.data or {}).get("notice")
        await self._async_read_info()
        if self._food is None:
            try:
                self._food = await self.client.async_get_food()
            except SkiStarError as err:
                _LOGGER.debug("Could not fetch food and entertainment listing: %s", err)
        await self._async_read_activities()
        await self._async_read_forecasts(areas)
        today = self.now().date()
        if self._schedule_day != today:  # the season schedule changes rarely: once a day is enough
            try:
                self._schedule = await self.client.async_get_schedule()
                self._schedule_day = today
                if self._schedule is not None and not self._schedule:
                    _LOGGER.warning("Season opening-hours page for %s could not be read; its layout may have changed", self.resort)
            except SkiStarError as err:
                _LOGGER.debug("Could not fetch the season opening hours: %s", err)
        return {
            "areas": areas, "webcams": webcams, "notice": notice, "food": self._food,
            "schedule": self._schedule, "info": self._info, "activities": self._activities,
            "forecasts": self._forecasts,
            "updated": datetime.now(timezone.utc).isoformat(),
        }
