"""Shared base for Car Report entities (one device per car)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.util import dt as dt_util

from .const import CONF_DISTANCE_UNIT, DEFAULT_DISTANCE_UNIT, DOMAIN, SIGNAL_UPDATE
from .data import CarStore
from .reminders import car_config
from .summary import build_summary


class CarReportEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, store: CarStore, key: str) -> None:
        self._store = store
        cfg = car_config(store.entry)
        self._unit = cfg.get(CONF_DISTANCE_UNIT, DEFAULT_DISTANCE_UNIT)
        self._lead_days = cfg.get("lead_days", [])
        self._attr_unique_id = f"{store.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, store.entry.entry_id)},
            name=cfg.get("name", store.entry.title),
            manufacturer="Car Report",
            model=cfg.get("vehicle_type"),
        )

    @property
    def summary(self) -> dict[str, Any]:
        return build_summary(self._store.data, self._unit, self._lead_days, dt_util.now().date())

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_UPDATE.format(self._store.entry.entry_id), self._handle_update
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
