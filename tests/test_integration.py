"""Integration tests against a real (test) Home Assistant instance."""

from datetime import timedelta
from unittest.mock import patch

import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.car_report.const import DOMAIN

USER_INPUT = {
    "name": "Dacia",
    "vehicle_type": "phev",
    "distance_unit": "km",
    "currency": "ron",
    "notify_service": "",
    "lead_days": "30, 14, 7",
}


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    yield


async def _add_car(hass, user_input=USER_INPUT):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return result["result"]


def _entity_id(hass, entry, platform, key):
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{key}")


def _state(hass, entry, key, platform="sensor"):
    entity_id = _entity_id(hass, entry, platform, key)
    assert entity_id, f"missing entity {key}"
    return hass.states.get(entity_id)


async def _call(hass, service, **data):
    await hass.services.async_call(DOMAIN, service, data, blocking=True)
    await hass.async_block_till_done()


async def test_add_car_creates_entities(hass):
    entry = await _add_car(hass)
    assert entry.title == "Dacia"
    for key in ("odometer", "fuel_consumption", "energy_consumption", "next_service_date", "rca_days_left"):
        assert _entity_id(hass, entry, "sensor", key), key
    for doc in ("rca", "casco", "itp", "rovinieta"):
        assert _entity_id(hass, entry, "binary_sensor", f"{doc}_expiring"), doc


async def test_fuel_consumption_and_costs(hass):
    entry = await _add_car(hass)
    eid = entry.entry_id
    await _call(hass, "add_fuel", entry_id=eid, odometer=1000, liters=40, cost=240)
    await _call(hass, "add_fuel", entry_id=eid, odometer=1500, liters=40, cost=240)
    await _call(hass, "add_fuel", entry_id=eid, odometer=1900, liters=36, cost=216)

    # 76 L over 900 km -> 8.44 L/100 km
    assert _state(hass, entry, "fuel_consumption").state == "8.44"
    assert _state(hass, entry, "fuel_total_cost").state == "696.0"
    assert _state(hass, entry, "odometer").state == "1900.0"


async def test_miles_are_converted_to_km_for_storage(hass):
    entry = await _add_car(hass, {**USER_INPUT, "distance_unit": "mi", "vehicle_type": "electric"})
    await _call(hass, "add_odometer", entry_id=entry.entry_id, odometer=100)
    assert _state(hass, entry, "odometer").state == "100.0"
    store = hass.data[DOMAIN][entry.entry_id]
    assert store.data["odometer"][0]["odometer"] == pytest.approx(160.93, abs=0.01)


async def test_lower_odometer_is_rejected(hass):
    entry = await _add_car(hass)
    await _call(hass, "add_odometer", entry_id=entry.entry_id, odometer=2000)
    with pytest.raises(ServiceValidationError):
        await _call(hass, "add_odometer", entry_id=entry.entry_id, odometer=1500)


async def test_document_expiry_and_reminder_sent_once(hass):
    entry = await _add_car(hass)
    expiry = (dt_util.now().date() + timedelta(days=12)).isoformat()
    await _call(hass, "add_document", entry_id=entry.entry_id, doc_type="rca", expiry_date=expiry)

    assert _state(hass, entry, "rca_days_left").state == "12"
    assert _state(hass, entry, "rca_expiring", platform="binary_sensor").state == "on"
    assert _state(hass, entry, "casco_expiring", platform="binary_sensor").state == "off"

    with patch("custom_components.car_report.reminders._notify_persistent") as persist:
        await _call(hass, "check_reminders", entry_id=entry.entry_id)
        assert persist.call_count == 1
        # Same document, same lead-time tier: no second reminder.
        await _call(hass, "check_reminders", entry_id=entry.entry_id)
        assert persist.call_count == 1


async def test_remove_entry(hass):
    entry = await _add_car(hass)
    await _call(hass, "add_odometer", entry_id=entry.entry_id, odometer=500)
    store = hass.data[DOMAIN][entry.entry_id]
    item_id = store.data["odometer"][0]["id"]
    await _call(hass, "remove_entry", entry_id=entry.entry_id, log="odometer", item_id=item_id)
    assert store.data["odometer"] == []


async def test_update_entry_changes_fields_and_keeps_id(hass):
    entry = await _add_car(hass)
    eid = entry.entry_id
    await _call(hass, "add_fuel", entry_id=eid, odometer=1000, liters=40, cost=240, date="2026-01-01")
    await _call(hass, "add_fuel", entry_id=eid, odometer=1500, liters=40, cost=240, date="2026-02-01", notes="x")
    store = hass.data[DOMAIN][eid]
    item = store.data["fuel"][1]

    await _call(hass, "update_entry", entry_id=eid, log="fuel", item_id=item["id"], liters=50, notes=None)

    updated = store.data["fuel"][1]
    assert updated["id"] == item["id"] and updated["created"] == item["created"]
    assert updated["quantity"] == 50 and updated["cost"] == 240 and updated["date"] == "2026-02-01"
    assert updated["notes"] == "" and "updated" in updated
    # 50 L over 500 km
    assert _state(hass, entry, "fuel_consumption").state == "10.0"


async def test_update_entry_checks_like_add(hass):
    entry = await _add_car(hass)
    eid = entry.entry_id
    await _call(hass, "add_odometer", entry_id=eid, odometer=1000, date="2026-01-01")
    await _call(hass, "add_odometer", entry_id=eid, odometer=2000, date="2026-03-01")
    store = hass.data[DOMAIN][eid]
    first = store.data["odometer"][0]["id"]

    # Above the later reading.
    with pytest.raises(ServiceValidationError):
        await _call(hass, "update_entry", entry_id=eid, log="odometer", item_id=first, odometer=2500)
    # A field the log does not have.
    with pytest.raises(ServiceValidationError):
        await _call(hass, "update_entry", entry_id=eid, log="odometer", item_id=first, liters=5)
    # Unknown item.
    with pytest.raises(ServiceValidationError):
        await _call(hass, "update_entry", entry_id=eid, log="odometer", item_id="nope", odometer=1100)
    assert store.data["odometer"][0]["odometer"] == 1000

    await _call(hass, "update_entry", entry_id=eid, log="odometer", item_id=first, odometer=1100, notes="fixed")
    assert store.data["odometer"][0]["odometer"] == 1100
    assert store.data["odometer"][0]["notes"] == "fixed"


async def test_update_document_expiry(hass):
    entry = await _add_car(hass)
    eid = entry.entry_id
    soon = (dt_util.now().date() + timedelta(days=12)).isoformat()
    later = (dt_util.now().date() + timedelta(days=200)).isoformat()
    await _call(hass, "add_document", entry_id=eid, doc_type="rca", expiry_date=soon, provider="A")
    store = hass.data[DOMAIN][eid]
    item_id = store.data["documents"][0]["id"]

    await _call(hass, "update_entry", entry_id=eid, log="documents", item_id=item_id, expiry_date=later)

    assert _state(hass, entry, "rca_days_left").state == "200"
    assert _state(hass, entry, "rca_expiring", platform="binary_sensor").state == "off"
    assert store.data["documents"][0]["provider"] == "A"


async def test_part_replace_by_and_reminders(hass):
    entry = await _add_car(hass)
    eid = entry.entry_id
    soon = (dt_util.now().date() + timedelta(days=12)).isoformat()
    await _call(hass, "add_part", entry_id=eid, name="Stingător", expiry_date=soon)
    # Months from the last replacement: 31 Jan + 1 month is 28 Feb (already past, so due).
    await _call(hass, "add_part", entry_id=eid, name="Trusa medicală", date="2026-01-31", replace_after_months=1)
    store = hass.data[DOMAIN][eid]
    assert store.data["parts"][1]["replace_by"] == "2026-02-28"
    assert _state(hass, entry, "parts_due").state == "2"

    with patch("custom_components.car_report.reminders._notify_persistent") as persist:
        await _call(hass, "check_reminders", entry_id=eid)
        assert persist.call_count == 2
        await _call(hass, "check_reminders", entry_id=eid)
        assert persist.call_count == 2

    # Added again (name spaced and cased differently): the new kit replaces the overdue one.
    today = dt_util.now().date().isoformat()
    await _call(hass, "add_part", entry_id=eid, name=" trusa  MEDICALĂ ", date=today, replace_after_months=12)
    assert _state(hass, entry, "parts_due").state == "1"
    due = _state(hass, entry, "parts_due").attributes["parts"]
    assert [p["name"] for p in due] == ["Stingător"]


async def test_invalid_lead_days_shows_error(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, "lead_days": "soon"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"]["lead_days"] == "invalid_lead_days"


async def test_websocket_data(hass, hass_ws_client):
    entry = await _add_car(hass)
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": f"{DOMAIN}/data", "entry_id": entry.entry_id})
    msg = await ws.receive_json()
    assert msg["success"], msg
    assert msg["result"]["config"]["name"] == "Dacia"
    assert set(msg["result"]["summary"]["documents"]) == {"rca", "casco", "itp", "rovinieta"}


async def test_unload(hass):
    entry = await _add_car(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
