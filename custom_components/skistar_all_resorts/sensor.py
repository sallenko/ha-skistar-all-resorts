"""Per-area sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfLength, UnitOfSpeed, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import hours
from .coordinator import SkiStarConfigEntry, SkiStarCoordinator
from .entity import SkiStarEntity, SkiStarResortEntity
from .forecast import STATIONS, day_span


@dataclass(frozen=True, kw_only=True)
class SkiStarSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict], Any] | None = None
    coord_fn: Callable[[SkiStarCoordinator, str, dict], Any] | None = None


def _count(kind: str) -> Callable[[dict], int]:
    return lambda area: sum(1 for i in area.get("items", []) if i["kind"] == kind and i["open"])


def _label(item: dict) -> str:
    """"T10 Hesten", or just "61" for a slope that has no name of its own."""
    number, name = item.get("number", ""), item["name"]
    return name if name == number else f"{number} {name}".strip()


def slopes_by_grade(items: list[dict]) -> dict[str, dict[str, Any]]:
    """How many slopes are open and which are open, partially open and closed, per colour, in number order. Snow parks have their own grade."""
    def order(item: dict) -> tuple[int, str]:
        number = item.get("number", "")
        return (int(number) if number.isdigit() else 9999, item["name"])

    grades: dict[str, dict[str, Any]] = {}
    for item in sorted((i for i in items if i["kind"] == "slope" and i["grade"]), key=order):
        grade = grades.setdefault(item["grade"], {"open": 0, "total": 0, "open_names": [], "partial": [], "closed": []})
        grade["total"] += 1
        if item["open"]:
            grade["open"] += 1
            grade["open_names"].append(_label(item))
            if item["status"].lower().startswith("partially"):
                grade["partial"].append(_label(item))
        else:
            grade["closed"].append(_label(item))
    return grades


def _weather(*path: str) -> Callable[[dict], Any]:
    def getter(area: dict) -> Any:
        node: Any = area.get("weather", {})
        for key in path:
            node = node.get(key) if isinstance(node, dict) else None
        return node

    return getter


def _running(kind: str) -> Callable[[SkiStarCoordinator, str, dict], int]:
    return lambda c, slug, area: sum(
        1 for i in area.get("items", []) if i["kind"] == kind and c.phase(slug, i) in hours.PHASES_RUNNING
    )


def _hours_text(c: SkiStarCoordinator, slug: str, area: dict) -> str | None:
    value = c.area_hours(slug)
    return f"{value[0]}–{value[1]}" if value else None


SENSORS: tuple[SkiStarSensorDescription, ...] = (
    SkiStarSensorDescription(
        key="lifts_running", translation_key="lifts_running", icon="mdi:gondola",
        state_class=SensorStateClass.MEASUREMENT, coord_fn=_running("lift"),
    ),
    SkiStarSensorDescription(
        key="slopes_running", translation_key="slopes_running", icon="mdi:ski",
        state_class=SensorStateClass.MEASUREMENT, coord_fn=_running("slope"),
    ),
    SkiStarSensorDescription(
        key="opening_hours", translation_key="opening_hours", icon="mdi:clock-outline", coord_fn=_hours_text,
    ),
    SkiStarSensorDescription(
        key="lifts_open", translation_key="lifts_open", icon="mdi:gondola",
        state_class=SensorStateClass.MEASUREMENT, value_fn=_count("lift"),
    ),
    SkiStarSensorDescription(
        key="slopes_open", translation_key="slopes_open", icon="mdi:ski",
        state_class=SensorStateClass.MEASUREMENT, value_fn=_count("slope"),
    ),
    SkiStarSensorDescription(
        key="snow_terrain", translation_key="snow_terrain", icon="mdi:snowflake",
        native_unit_of_measurement=UnitOfLength.CENTIMETERS, device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT, value_fn=_weather("snow", "terrain"),
    ),
    SkiStarSensorDescription(
        key="snow_slope", translation_key="snow_slope", icon="mdi:snowflake",
        native_unit_of_measurement=UnitOfLength.CENTIMETERS, device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT, value_fn=_weather("snow", "slope"),
    ),
    SkiStarSensorDescription(
        key="snowfall_24h", translation_key="snowfall_24h", icon="mdi:weather-snowy",
        native_unit_of_measurement=UnitOfLength.CENTIMETERS, device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT, value_fn=_weather("snow", "24 hour snowfall"),
    ),
    SkiStarSensorDescription(
        key="temperature_top", translation_key="temperature_top",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS, device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT, value_fn=_weather("top", "temperature"),
    ),
    SkiStarSensorDescription(
        key="temperature_valley", translation_key="temperature_valley",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS, device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT, value_fn=_weather("valley", "temperature"),
    ),
    SkiStarSensorDescription(
        key="wind_top", translation_key="wind_top",
        native_unit_of_measurement=UnitOfSpeed.METERS_PER_SECOND, device_class=SensorDeviceClass.WIND_SPEED,
        state_class=SensorStateClass.MEASUREMENT, value_fn=_weather("top", "wind"),
    ),
    SkiStarSensorDescription(
        key="condition", translation_key="condition", icon="mdi:weather-partly-cloudy",
        value_fn=_weather("condition"),
    ),
)


MESSAGES = (("notice", "mdi:alert-circle-outline"), ("greeting", "mdi:message-text-outline"))


async def async_setup_entry(
    hass: HomeAssistant, entry: SkiStarConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        SkiStarSensor(coordinator, slug, description)
        for slug in coordinator.area_slugs
        for description in SENSORS
    )
    async_add_entities(
        SkiStarForecast(coordinator, slug, station) for slug in coordinator.area_slugs for station in STATIONS
    )
    async_add_entities([SkiStarActivities(coordinator)])
    async_add_entities(SkiStarMessage(coordinator, key, icon) for key, icon in MESSAGES)


class SkiStarSensor(SkiStarEntity, SensorEntity):
    entity_description: SkiStarSensorDescription

    def __init__(self, coordinator: SkiStarCoordinator, area: str, description) -> None:
        super().__init__(coordinator, area)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{area}_{description.key}"

    @property
    def available(self) -> bool:
        return super().available and bool(self.area_data)

    @property
    def native_value(self) -> Any:
        description = self.entity_description
        if description.coord_fn:
            return description.coord_fn(self.coordinator, self._area, self.area_data)
        return description.value_fn(self.area_data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """How many lifts or slopes the area has in all, on the sensors that count them."""
        kind = {"lifts": "lift", "slopes": "slope"}.get(self.entity_description.key.split("_")[0])
        if kind is None:
            return None
        items = [i for i in self.area_data.get("items", []) if i["kind"] == kind]
        attrs: dict[str, Any] = {"total": len(items)}
        if self.entity_description.key == "lifts_open":
            attrs["closed"] = [f"{i['number']} {i['name']}".strip() for i in items if not i["open"]]
        elif self.entity_description.key == "slopes_open":
            attrs["grades"] = slopes_by_grade(items)
        return attrs


class SkiStarForecast(SkiStarEntity, SensorEntity):
    """Lowest forecast temperature in the skiing day (8-17); `min` and `max` hold the span.

    Shows today until 17, then tomorrow (`date`, `day`).
    """

    _attr_icon = "mdi:thermometer-lines"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator: SkiStarCoordinator, area: str, station: str) -> None:
        super().__init__(coordinator, area)
        self._station = station
        self._attr_translation_key = f"forecast_{station}"
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{area}_forecast_{station}"

    @property
    def _span(self) -> dict[str, Any] | None:
        forecasts = (self.coordinator.data or {}).get("forecasts") or {}
        return day_span(forecasts.get(self._area), self._station, self.coordinator.now())

    @property
    def native_value(self) -> float | None:
        span = self._span
        return span["min"] if span else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._span or {}


class SkiStarActivities(SkiStarResortEntity, SensorEntity):
    """How many of Valle's activities are left today and the next days.

    `events` lists them, and also those that SkiStar has taken out (`removed`); the count leaves them out.
    """

    _attr_icon = "mdi:snowman"
    _attr_translation_key = "valle"
    _unrecorded_attributes = frozenset({"events"})

    def __init__(self, coordinator: SkiStarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_valle"

    @property
    def _events(self) -> list[dict[str, Any]] | None:
        events = (self.coordinator.data or {}).get("activities")
        if events is None:
            return None
        now = self.coordinator.now().strftime("%Y-%m-%d %H:%M")
        return [e for e in events if f"{e['date']} {e['end'] or e['start'] or '23:59'}" >= now]

    @property
    def native_value(self) -> int | None:
        events = self._events
        return None if events is None else len([e for e in events if not e.get("removed")])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"events": self._events or []}


class SkiStarMessage(SkiStarResortEntity, SensorEntity):
    """A message from the resort. The state is cut at Home Assistant's 255 characters; `text` holds all of it."""

    def __init__(self, coordinator: SkiStarCoordinator, key: str, icon: str) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_icon = icon
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{key}"

    @property
    def _message(self) -> dict[str, str] | None:
        return ((self.coordinator.data or {}).get("info") or {}).get(self._key)

    @property
    def native_value(self) -> str | None:
        message = self._message
        if not message:
            return None
        text = message["text"].replace("\n", " ")
        return text if len(text) <= 255 else text[:254] + "…"

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        message = self._message or {}
        return {key: message.get(key) for key in ("title", "text", "published")}
