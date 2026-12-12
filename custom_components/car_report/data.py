"""Per-car storage (Home Assistant .storage) and change notification."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import DOMAIN, LOGS, SIGNAL_UPDATE, STORAGE_VERSION


def _empty() -> dict[str, list[dict[str, Any]]]:
    return {log: [] for log in LOGS} | {"reminders_sent": []}


class CarStore:
    """Holds the logs for one car (one config entry)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.data: dict[str, Any] = _empty()

    async def async_load(self) -> None:
        loaded = await self._store.async_load()
        if loaded:
            self.data = _empty() | loaded

    async def async_save(self) -> None:
        await self._store.async_save(self.data)
        self.notify()

    def notify(self) -> None:
        async_dispatcher_send(self.hass, SIGNAL_UPDATE.format(self.entry.entry_id))

    async def async_add(self, log: str, item: dict[str, Any]) -> dict[str, Any]:
        item = {"id": uuid.uuid4().hex, "created": datetime.now().isoformat(timespec="seconds")} | item
        self.data[log].append(item)
        await self.async_save()
        return item

    async def async_remove(self, log: str, item_id: str) -> bool:
        before = len(self.data[log])
        self.data[log] = [i for i in self.data[log] if i.get("id") != item_id]
        if len(self.data[log]) == before:
            return False
        await self.async_save()
        return True


def iso(value: date) -> str:
    return value.isoformat()
