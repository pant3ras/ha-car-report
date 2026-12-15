"""Car Report: multiple cars with fuel/charging, service history, documents and expiry reminders."""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path
from typing import Any

import voluptuous as vol
from voluptuous.humanize import humanize_error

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
    LOG_PARTS,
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


# --------------------------------------------------------------------------- entries
# Each log has one set of input fields (the add_* action's) and one builder that turns
# validated input into the stored item. update_entry reuses both, so an edited entry is
# checked exactly like a new one.

_ODOMETER = vol.All(vol.Coerce(float), vol.Range(min=0.1))
_QUANTITY = vol.All(vol.Coerce(float), vol.Range(min=0.1))
_POSITIVE = vol.All(vol.Coerce(float), vol.Range(min=0))
_MONTHS = vol.All(vol.Coerce(int), vol.Range(min=1, max=600))

ENTRY_FIELDS: dict[str, dict[Any, Any]] = {
    LOG_ODOMETER: {
        vol.Required("odometer"): _ODOMETER,
        vol.Optional("date"): cv.date,
        vol.Optional("notes"): cv.string,
    },
    LOG_FUEL: {
        vol.Required("odometer"): _ODOMETER,
        vol.Required("liters"): _QUANTITY,
        vol.Required("cost"): _POSITIVE,
        vol.Optional("full_tank", default=True): cv.boolean,
        vol.Optional("date"): cv.date,
        vol.Optional("notes"): cv.string,
    },
    LOG_CHARGE: {
        vol.Required("odometer"): _ODOMETER,
        vol.Required("kwh"): _QUANTITY,
        vol.Required("cost"): _POSITIVE,
        vol.Optional("date"): cv.date,
        vol.Optional("notes"): cv.string,
    },
    LOG_SERVICE: {
        vol.Required("description"): cv.string,
        vol.Optional("category", default="service"): vol.In(SERVICE_CATEGORIES),
        vol.Optional("odometer"): _POSITIVE,
        vol.Optional("cost", default=0): _POSITIVE,
        vol.Optional("date"): cv.date,
        vol.Optional("next_due_date"): cv.date,
        vol.Optional("next_due_odometer"): _POSITIVE,
        vol.Optional("notes"): cv.string,
    },
    LOG_PARTS: {
        vol.Required("name"): cv.string,
        vol.Optional("date"): cv.date,
        vol.Optional("expiry_date"): cv.date,
        vol.Optional("replace_after_months"): _MONTHS,
        vol.Optional("notes"): cv.string,
    },
    LOG_DOCUMENTS: {
        vol.Required("doc_type"): vol.In(DOC_TYPES),
        vol.Required("expiry_date"): cv.date,
        vol.Optional("start_date"): cv.date,
        vol.Optional("cost", default=0): _POSITIVE,
        vol.Optional("provider"): cv.string,
        vol.Optional("policy_number"): cv.string,
        vol.Optional("notes"): cv.string,
    },
}

# Logs whose odometer has to keep going up with the date.
_TIMELINE_LOGS = (LOG_ODOMETER, LOG_FUEL, LOG_CHARGE)


def _field_names(log: str) -> set[str]:
    return {str(marker.schema) for marker in ENTRY_FIELDS[log]}


def _day(data: dict[str, Any]) -> str:
    return (data.get("date") or _today()).isoformat()


def _optional_km(store: CarStore, value: float | None) -> float | None:
    return _to_km(store, value) if value is not None else None


def _build_odometer(store: CarStore, d: dict[str, Any]) -> dict[str, Any]:
    return {"date": _day(d), "odometer": _to_km(store, d["odometer"]), "notes": d.get("notes", "")}


def _build_fuel(store: CarStore, d: dict[str, Any]) -> dict[str, Any]:
    return {
        "date": _day(d),
        "odometer": _to_km(store, d["odometer"]),
        "quantity": d["liters"],
        "cost": d["cost"],
        "full": d.get("full_tank", True),
        "notes": d.get("notes", ""),
    }


def _build_charge(store: CarStore, d: dict[str, Any]) -> dict[str, Any]:
    return {
        "date": _day(d),
        "odometer": _to_km(store, d["odometer"]),
        "quantity": d["kwh"],
        "cost": d["cost"],
        "notes": d.get("notes", ""),
    }


def _build_service(store: CarStore, d: dict[str, Any]) -> dict[str, Any]:
    return {
        "date": _day(d),
        "odometer": _optional_km(store, d.get("odometer")),
        "category": d.get("category", "service"),
        "description": d["description"],
        "cost": d.get("cost", 0),
        "next_due_date": d["next_due_date"].isoformat() if d.get("next_due_date") else None,
        "next_due_odometer": _optional_km(store, d.get("next_due_odometer")),
        "notes": d.get("notes", ""),
    }


def _build_document(store: CarStore, d: dict[str, Any]) -> dict[str, Any]:
    start = d.get("start_date")
    expiry = d["expiry_date"]
    if start and expiry < start:
        raise ServiceValidationError("Expiry date is before the start date.")
    return {
        "doc_type": d["doc_type"],
        "start_date": start.isoformat() if start else None,
        "expiry": expiry.isoformat(),
        "cost": d.get("cost", 0),
        "provider": d.get("provider", ""),
        "policy_number": d.get("policy_number", ""),
        "notes": d.get("notes", ""),
    }


def _build_part(store: CarStore, d: dict[str, Any]) -> dict[str, Any]:
    """Stores the explicit date (if any) and the replace-by date it gives or implies."""
    day = date.fromisoformat(_day(d))
    expiry = d.get("expiry_date")
    months = d.get("replace_after_months")
    if expiry is None and months is None:
        raise ServiceValidationError("Give a replace-by date, or how many months the part lasts.")
    replace_by = expiry if expiry is not None else calc.add_months(day, months)
    return {
        "name": d["name"],
        "date": day.isoformat(),
        "expiry": expiry.isoformat() if expiry is not None else None,
        "replace_after_months": months,
        "replace_by": replace_by.isoformat(),
        "notes": d.get("notes", ""),
    }


BUILDERS = {
    LOG_ODOMETER: _build_odometer,
    LOG_FUEL: _build_fuel,
    LOG_CHARGE: _build_charge,
    LOG_SERVICE: _build_service,
    LOG_DOCUMENTS: _build_document,
    LOG_PARTS: _build_part,
}


def _as_input(store: CarStore, log: str, item: dict[str, Any]) -> dict[str, Any]:
    """A stored item as add_* input, in the car's distance unit, to be validated again."""
    unit = _unit(store)
    out: dict[str, Any] = {
        "date": item.get("date"),
        "cost": item.get("cost"),
        "notes": item.get("notes"),
        "odometer": calc.km_to_display(item["odometer"], unit) if item.get("odometer") is not None else None,
    }
    if log == LOG_FUEL:
        out |= {"liters": item.get("quantity"), "full_tank": item.get("full", True)}
    elif log == LOG_CHARGE:
        out["kwh"] = item.get("quantity")
    elif log == LOG_SERVICE:
        next_km = item.get("next_due_odometer")
        out |= {
            "description": item.get("description"),
            "category": item.get("category"),
            "next_due_date": item.get("next_due_date"),
            "next_due_odometer": calc.km_to_display(next_km, unit) if next_km is not None else None,
        }
    elif log == LOG_DOCUMENTS:
        out |= {
            "doc_type": item.get("doc_type"),
            "start_date": item.get("start_date"),
            "expiry_date": item.get("expiry"),
            "provider": item.get("provider"),
            "policy_number": item.get("policy_number"),
        }
    elif log == LOG_PARTS:
        out |= {
            "name": item.get("name"),
            "expiry_date": item.get("expiry"),
            "replace_after_months": item.get("replace_after_months"),
        }
    names = _field_names(log)
    return {k: v for k, v in out.items() if k in names and v is not None}


def _ensure_fits(store: CarStore, item_id: str, day: str, km: float) -> None:
    """An edited reading must not be below an earlier one or above a later one.

    Service entries are left out: their odometer is optional and often approximate.
    """
    readings = [r for log in _TIMELINE_LOGS for r in store.data[log]]
    low, high = calc.odometer_bounds(readings, day, exclude_id=item_id)
    if (low is None or km >= low) and (high is None or km <= high):
        return
    unit = _unit(store)
    limits = []
    if low is not None:
        limits.append(f"at least {calc.km_to_display(low, unit):,.0f}")
    if high is not None:
        limits.append(f"at most {calc.km_to_display(high, unit):,.0f}")
    raise ServiceValidationError(
        f"For this date the odometer must be {' and '.join(limits)} {unit}, "
        "to fit the readings before and after it. Fix the other entry first if that one is wrong."
    )


# --------------------------------------------------------------------------- services


def _add_handler(log: str):
    async def _add(call: ServiceCall) -> None:
        store = _store(call.hass, call.data["entry_id"])
        item = BUILDERS[log](store, call.data)
        if log in _TIMELINE_LOGS:
            _ensure_not_lower(store, item["odometer"])
        await store.async_add(log, item)

    return _add


ADD_SERVICES = {
    "add_odometer": LOG_ODOMETER,
    "add_fuel": LOG_FUEL,
    "add_charge": LOG_CHARGE,
    "add_service": LOG_SERVICE,
    "add_document": LOG_DOCUMENTS,
    "add_part": LOG_PARTS,
}

_UPDATE_FIELDS = sorted({name for log in LOGS for name in _field_names(log)})


async def _update_entry(call: ServiceCall) -> None:
    """Change the given fields of one entry. An empty value clears an optional field."""
    store = _store(call.hass, call.data["entry_id"])
    log = call.data["log"]
    item = store.get(log, call.data["item_id"])
    if item is None:
        raise ServiceValidationError("Entry not found.")

    given = {k: v for k, v in call.data.items() if k in _UPDATE_FIELDS}
    wrong = sorted(set(given) - _field_names(log))
    if wrong:
        raise ServiceValidationError(f"A {log} entry has no {', '.join(wrong)}.")

    fields = _as_input(store, log, item)
    for key, value in given.items():
        if value is None or value == "":
            if key != "date":  # an entry always keeps a date
                fields.pop(key, None)
        else:
            fields[key] = value
    try:
        data = vol.Schema(ENTRY_FIELDS[log])(fields)
    except vol.Invalid as err:
        raise ServiceValidationError(humanize_error(fields, err)) from err

    new = BUILDERS[log](store, data)
    if log in _TIMELINE_LOGS:
        moved = new["date"] != item.get("date") or abs(new["odometer"] - float(item["odometer"])) > 0.05
        if moved:
            _ensure_fits(store, item["id"], new["date"], new["odometer"])
    await store.async_update(log, item["id"], new)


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


SERVICES = {
    **{name: (_add_handler(log), _schema(ENTRY_FIELDS[log])) for name, log in ADD_SERVICES.items()},
    "update_entry": (
        _update_entry,
        _schema({
            vol.Required("log"): vol.In(LOGS),
            vol.Required("item_id"): cv.string,
            # Checked against the log's own fields in the handler.
            **{vol.Optional(name): object for name in _UPDATE_FIELDS},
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
        sort_key = {LOG_DOCUMENTS: "expiry", LOG_PARTS: "replace_by"}.get(log, "date")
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
