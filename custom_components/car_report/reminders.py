"""Document expiry reminders: persistent notification plus an optional notify service."""

from __future__ import annotations

import logging
from datetime import date

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from . import calc
from .const import (
    CONF_DISTANCE_UNIT,
    CONF_LEAD_DAYS,
    CONF_NOTIFY_SERVICE,
    DEFAULT_DISTANCE_UNIT,
    DEFAULT_LEAD_DAYS,
    DOC_NAMES,
    DOMAIN,
)
from .data import CarStore
from .summary import build_summary

_LOGGER = logging.getLogger(__name__)


def car_config(entry: ConfigEntry) -> dict:
    return {**entry.data, **entry.options}


async def async_check_reminders(hass: HomeAssistant, store: CarStore, today: date | None = None) -> int:
    """Send one reminder per document per lead-time tier. Returns how many were sent."""
    today = today or dt_util.now().date()
    cfg = car_config(store.entry)
    lead_days = cfg.get(CONF_LEAD_DAYS, DEFAULT_LEAD_DAYS)
    unit = cfg.get(CONF_DISTANCE_UNIT, DEFAULT_DISTANCE_UNIT)
    car_name = cfg.get("name", store.entry.title)

    summary = build_summary(store.data, unit, lead_days, today)
    sent = 0

    for doc_type, doc in summary["documents"].items():
        if doc["days_left"] is None:
            continue
        threshold = calc.reminder_threshold(doc["days_left"], lead_days)
        if threshold is None:
            continue

        key = f"{doc_type}|{doc['expiry']}|{threshold}"
        if key in store.data["reminders_sent"]:
            continue

        name = DOC_NAMES.get(doc_type, doc_type)
        if doc["days_left"] < 0:
            message = f"{name} for {car_name} EXPIRED on {doc['expiry']}."
        elif doc["days_left"] == 0:
            message = f"{name} for {car_name} expires TODAY ({doc['expiry']})."
        else:
            message = f"{name} for {car_name} expires in {doc['days_left']} days ({doc['expiry']})."

        _notify_persistent(hass, store, key, message)
        await _notify_service(hass, cfg, message)

        store.data["reminders_sent"].append(key)
        sent += 1

    if sent:
        await store.async_save()
    return sent


def _notify_persistent(hass: HomeAssistant, store: CarStore, key: str, message: str) -> None:
    safe_key = key.replace("|", "_").replace("-", "")
    persistent_notification.async_create(
        hass,
        message,
        title="Car Report",
        notification_id=f"{DOMAIN}_{store.entry.entry_id}_{safe_key}",
    )


async def _notify_service(hass: HomeAssistant, cfg: dict, message: str) -> None:
    service = cfg.get(CONF_NOTIFY_SERVICE)
    if not service:
        return
    if not hass.services.has_service("notify", service):
        _LOGGER.warning("Notify service notify.%s does not exist; reminder only shown in HA", service)
        return
    try:
        await hass.services.async_call(
            "notify", service, {"title": "Car Report", "message": message}, blocking=False
        )
    except HomeAssistantError:
        _LOGGER.exception("Failed to send car reminder via notify.%s", service)
