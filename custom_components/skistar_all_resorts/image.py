"""One image entity per webcam, showing SkiStar's latest snapshot."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import ORIGIN
from .coordinator import SkiStarConfigEntry, SkiStarCoordinator
from .entity import SkiStarResortEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: SkiStarConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = []
        for cam in (coordinator.data or {}).get("webcams", []):
            if cam["id"] not in known:
                known.add(cam["id"])
                new.append(SkiStarWebcam(hass, coordinator, cam))
        if new:
            async_add_entities(new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


class SkiStarWebcam(SkiStarResortEntity, ImageEntity):
    _attr_icon = "mdi:webcam"
    _attr_content_type = "image/jpeg"

    def __init__(self, hass: HomeAssistant, coordinator: SkiStarCoordinator, cam: dict[str, str]) -> None:
        SkiStarResortEntity.__init__(self, coordinator)
        ImageEntity.__init__(self, hass)
        self._cam_id = cam["id"]
        self._snapshot: str | None = None
        self._attr_name = f"Webcam {cam['name']}"
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_webcam_{cam['id']}"
        self._update_snapshot()

    def _cam(self) -> dict[str, str] | None:
        return next((c for c in (self.coordinator.data or {}).get("webcams", []) if c["id"] == self._cam_id), None)

    def _update_snapshot(self) -> None:
        """Point at the current snapshot. Its id changes each time the camera takes a new picture."""
        cam = self._cam()
        if cam and cam["image"] != self._snapshot:
            self._snapshot = cam["image"]
            self._cached_image = None
            self._attr_image_url = f"{ORIGIN}/LpvImageService/WebcamImage/{self._snapshot}/1024"
            self._attr_image_last_updated = dt_util.utcnow()

    @property
    def available(self) -> bool:
        return super().available and self._cam() is not None

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_snapshot()
        super()._handle_coordinator_update()
