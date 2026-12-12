"""Binary sensors: one 'expiring soon' flag per document type (on = inside the reminder window, or expired)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOC_NAMES, DOC_TYPES, DOMAIN
from .data import CarStore
from .entity import CarReportEntity


class CarDocumentExpiringSensor(CarReportEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, store: CarStore, doc_type: str) -> None:
        super().__init__(store, f"{doc_type}_expiring")
        self._doc_type = doc_type
        self._attr_name = f"{DOC_NAMES[doc_type]} expiring soon"
        self._attr_icon = "mdi:file-alert"

    @property
    def is_on(self) -> bool:
        return bool(self.summary["documents"][self._doc_type]["expiring"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        doc = self.summary["documents"][self._doc_type]
        return {"expiry_date": doc["expiry"], "days_left": doc["days_left"]}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    store: CarStore = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(CarDocumentExpiringSensor(store, doc_type) for doc_type in DOC_TYPES)
