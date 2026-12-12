"""Car Report: multiple cars with fuel/charging, service history, documents and expiry reminders."""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from . import calc
from .const import (
    CONF_DISTANCE_UNIT,
    DEFAULT_DISTANCE_UNIT,
    DOC_TYPES,
    DOMAIN,
    FRONTEND_URL,
    LOG_CHARGE,
    LOG_DOCUMENTS,
    LOG_FUEL,
    LOG_ODOMETER,
    LOG_SERVICE,
    LOGS,
    REMINDER_HOUR,
    SERVICE_CATEGORIES,
)
from .data import CarStore
from .reminders import async_check_reminders, car_config
from .summary import build_summary

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]


# --------------------------------------------------------------------------- helpers


def _store(hass: HomeAssistant, entry_id: str) -> CarStore:
    store = hass.data.get(DOMAIN, {}).get(entry_id)
    if store is None:
        raise ServiceValidationError(f"No car with entry_id {entry_id}")
    return store


def _unit(store: CarStore) -> str:
    return car_config(store.entry).get(CONF_DISTANCE_UNIT, DEFAULT_DISTANCE_UNIT)


def _to_km(store: CarStore, value: float) -> float:
    return calc.km_to_store(value, _unit(store))


def _readings(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [*data[LOG_ODOMETER], *data[LOG_FUEL], *data[LOG_CHARGE], *data[LOG_SERVICE]]


def _ensure_not_lower(store: CarStore, km: float) -> None:
    current = calc.current_odometer(_readings(store.data))
    if current is not None and km < current:
        raise ServiceValidationError(
            "Odometer is lower than the latest reading. Fix or remove the wrong entry first."
        )


def _today() -> date:
    return dt_util.now().date()


# --------------------------------------------------------------------------- services


async def _add_odometer(call: ServiceCall) -> None:
    store = _store(call.hass, call.data["entry_id"])
    km = _to_km(store, call.data["odometer"])
    _ensure_not_lower(store, km)
    await store.async_add(
        LOG_ODOMETER,
        {"date": (call.data.get("date") or _today()).isoformat(), "odometer": km, "notes": call.data.get("notes", "")},
    )


async def _add_fuel(call: ServiceCall) -> None:
    store = _store(call.hass, call.data["entry_id"])
    km = _to_km(store, call.data["odometer"])
    _ensure_not_lower(store, km)
    await store.async_add(
        LOG_FUEL,
        {
            "date": (call.data.get("date") or _today()).isoformat(),
            "odometer": km,
            "quantity": call.data["liters"],
            "cost": call.data["cost"],
            "full": call.data.get("full_tank", True),
            "notes": call.data.get("notes", ""),
        },
    )


async def _add_charge(call: ServiceCall) -> None:
    store = _store(call.hass, call.data["entry_id"])
    km = _to_km(store, call.data["odometer"])
    _ensure_not_lower(store, km)
    await store.async_add(
        LOG_CHARGE,
        {
            "date": (call.data.get("date") or _today()).isoformat(),
            "odometer": km,
            "quantity": call.data["kwh"],
            "cost": call.data["cost"],
            "notes": call.data.get("notes", ""),
        },
    )


async def _add_service(call: ServiceCall) -> None:
    store = _store(call.hass, call.data["entry_id"])
    odometer = call.data.get("odometer")
    next_km = call.data.get("next_due_odometer")
    await store.async_add(
        LOG_SERVICE,
        {
            "date": (call.data.get("date") or _today()).isoformat(),
            "odometer": _to_km(store, odometer) if odometer is not None else None,
            "category": call.data.get("category", "service"),
            "description": call.data["description"],
            "cost": call.data.get("cost", 0),
            "next_due_date": call.data["next_due_date"].isoformat() if call.data.get("next_due_date") else None,
            "next_due_odometer": _to_km(store, next_km) if next_km is not None else None,
            "notes": call.data.get("notes", ""),
        },
    )


async def _add_document(call: ServiceCall) -> None:
    store = _store(call.hass, call.data["entry_id"])
    start = call.data.get("start_date")
    expiry = call.data["expiry_date"]
    if start and expiry < start:
        raise ServiceValidationError("Expiry date is before the start date.")
    await store.async_add(
        LOG_DOCUMENTS,
        {
            "doc_type": call.data["doc_type"],
            "start_date": start.isoformat() if start else None,
            "expiry": expiry.isoformat(),
            "cost": call.data.get("cost", 0),
            "provider": call.data.get("provider", ""),
            "policy_number": call.data.get("policy_number", ""),
            "notes": call.data.get("notes", ""),
        },
    )


async def _remove_entry(call: ServiceCall) -> None:
    store = _store(call.hass, call.data["entry_id"])
    if not await store.async_remove(call.data["log"], call.data["item_id"]):
        raise ServiceValidationError("Entry not found.")


async def _check_reminders(call: ServiceCall) -> None:
    entry_id = call.data.get("entry_id")
    all_stores = call.hass.data.get(DOMAIN, {})
    stores = [all_stores[entry_id]] if entry_id and entry_id in all_stores else (
        [] if entry_id else list(all_stores.values())
    )
    if entry_id and not stores:
        raise ServiceValidationError(f"No car with entry_id {entry_id}")
    for store in stores:
        await async_check_reminders(call.hass, store)


def _schema(fields: dict[Any, Any]) -> vol.Schema:
    return vol.Schema({vol.Required("entry_id"): cv.string, **fields})


_POSITIVE = vol.All(vol.Coerce(float), vol.Range(min=0))

SERVICES = {
    "add_odometer": (
        _add_odometer,
        _schema({
            vol.Required("odometer"): vol.All(vol.Coerce(float), vol.Range(min=0.1)),
            vol.Optional("date"): cv.date,
            vol.Optional("notes"): cv.string,
        }),
    ),
    "add_fuel": (
        _add_fuel,
        _schema({
            vol.Required("odometer"): vol.All(vol.Coerce(float), vol.Range(min=0.1)),
            vol.Required("liters"): vol.All(vol.Coerce(float), vol.Range(min=0.1)),
            vol.Required("cost"): _POSITIVE,
            vol.Optional("full_tank", default=True): cv.boolean,
            vol.Optional("date"): cv.date,
            vol.Optional("notes"): cv.string,
        }),
    ),
    "add_charge": (
        _add_charge,
        _schema({
            vol.Required("odometer"): vol.All(vol.Coerce(float), vol.Range(min=0.1)),
            vol.Required("kwh"): vol.All(vol.Coerce(float), vol.Range(min=0.1)),
            vol.Required("cost"): _POSITIVE,
            vol.Optional("date"): cv.date,
            vol.Optional("notes"): cv.string,
        }),
    ),
    "add_service": (
        _add_service,
        _schema({
            vol.Required("description"): cv.string,
            vol.Optional("category", default="service"): vol.In(SERVICE_CATEGORIES),
            vol.Optional("odometer"): vol.All(vol.Coerce(float), vol.Range(min=0)),
            vol.Optional("cost", default=0): _POSITIVE,
            vol.Optional("date"): cv.date,
            vol.Optional("next_due_date"): cv.date,
            vol.Optional("next_due_odometer"): vol.All(vol.Coerce(float), vol.Range(min=0)),
            vol.Optional("notes"): cv.string,
        }),
    ),
    "add_document": (
        _add_document,
        _schema({
            vol.Required("doc_type"): vol.In(DOC_TYPES),
            vol.Required("expiry_date"): cv.date,
            vol.Optional("start_date"): cv.date,
            vol.Optional("cost", default=0): _POSITIVE,
            vol.Optional("provider"): cv.string,
            vol.Optional("policy_number"): cv.string,
            vol.Optional("notes"): cv.string,
        }),
    ),
    "remove_entry": (
        _remove_entry,
        _schema({
            vol.Required("log"): vol.In(LOGS),
            vol.Required("item_id"): cv.string,
        }),
    ),
    "check_reminders": (
        _check_reminders,
        vol.Schema({vol.Optional("entry_id"): cv.string}),
    ),
}


# --------------------------------------------------------------------------- websocket


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/cars"})
@callback
def _ws_cars(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    cars = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        cfg = car_config(entry)
        cars.append(
            {
                "entry_id": entry.entry_id,
                "name": cfg.get("name", entry.title),
                "vehicle_type": cfg.get("vehicle_type"),
                "distance_unit": cfg.get(CONF_DISTANCE_UNIT, DEFAULT_DISTANCE_UNIT),
                "currency": cfg.get("currency", ""),
            }
        )
    connection.send_result(msg["id"], {"cars": cars})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/data", vol.Required("entry_id"): cv.string}
)
@websocket_api.async_response
async def _ws_data(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    store = hass.data.get(DOMAIN, {}).get(msg["entry_id"])
    if store is None:
        connection.send_error(msg["id"], "not_found", "Unknown car")
        return

    cfg = car_config(store.entry)
    unit = cfg.get(CONF_DISTANCE_UNIT, DEFAULT_DISTANCE_UNIT)
    suffix = "mi" if unit == "mi" else "km"
    lead = cfg.get("lead_days", [])

    summary = build_summary(store.data, unit, lead, _today())

    logs: dict[str, list[dict[str, Any]]] = {}
    for log in LOGS:
        items = []
        for item in store.data[log]:
            out = dict(item)
            if out.get("odometer") is not None:
                out["odometer"] = calc.km_to_display(out["odometer"], suffix)
            if out.get("next_due_odometer") is not None:
                out["next_due_odometer"] = calc.km_to_display(out["next_due_odometer"], suffix)
            items.append(out)
        sort_key = "expiry" if log == LOG_DOCUMENTS else "date"
        items.sort(key=lambda i: (i.get(sort_key) or "", i.get("created", "")), reverse=True)
        logs[log] = items

    connection.send_result(
        msg["id"],
        {
            "entry_id": store.entry.entry_id,
            "config": {
                "name": cfg.get("name", store.entry.title),
                "vehicle_type": cfg.get("vehicle_type"),
                "distance_unit": suffix,
                "currency": cfg.get("currency", ""),
                "lead_days": lead,
            },
            "summary": summary,
            "logs": logs,
        },
    )


# --------------------------------------------------------------------------- setup


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    www = Path(__file__).parent / "www" / "car-report-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(FRONTEND_URL, str(www), False)])
    frontend.add_extra_js_url(hass, FRONTEND_URL)

    websocket_api.async_register_command(hass, _ws_cars)
    websocket_api.async_register_command(hass, _ws_data)

    for name, (handler, schema) in SERVICES.items():
        hass.services.async_register(DOMAIN, name, handler, schema=schema)

    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = CarStore(hass, entry)
    await store.async_load()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = store

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def _daily_reminders(_now) -> None:
        await async_check_reminders(hass, store)

    @callback
    def _daily_refresh(_now) -> None:
        store.notify()

    entry.async_on_unload(
        async_track_time_change(hass, _daily_reminders, hour=REMINDER_HOUR, minute=0, second=0)
    )
    entry.async_on_unload(async_track_time_change(hass, _daily_refresh, hour=0, minute=1, second=0))
    entry.async_on_unload(entry.add_update_listener(_update_listener))

    # Check once on startup as well; sent reminders are remembered, so this never repeats.
    hass.async_create_task(async_check_reminders(hass, store))
    return True


async def _update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unloaded
