"""Sensors for each car: odometer, consumption, costs, next service and document days left."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfLength, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_CURRENCY,
    CONF_DISTANCE_UNIT,
    DEFAULT_CURRENCY,
    DEFAULT_DISTANCE_UNIT,
    DOC_NAMES,
    DOC_TYPES,
    DOMAIN,
    UNIT_MI,
    VEHICLE_ELECTRIC,
    VEHICLE_FUEL,
    VEHICLE_PHEV,
)
from .data import CarStore
from .entity import CarReportEntity
from .reminders import car_config


@dataclass(frozen=True, kw_only=True)
class CarSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _doc_attrs(doc_type: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    def _attrs(summary: dict[str, Any]) -> dict[str, Any]:
        doc = summary["documents"][doc_type]
        return {
            "expiry_date": doc["expiry"],
            "provider": doc["provider"],
            "policy_number": doc["policy_number"],
            "cost": doc["cost"],
        }

    return _attrs


def _parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def build_descriptions(vehicle_type: str, unit: str, currency: str) -> list[CarSensorDescription]:
    suffix = "mi" if unit == UNIT_MI else "km"
    distance = UnitOfLength.MILES if unit == UNIT_MI else UnitOfLength.KILOMETERS
    has_fuel = vehicle_type in (VEHICLE_FUEL, VEHICLE_PHEV)
    has_energy = vehicle_type in (VEHICLE_ELECTRIC, VEHICLE_PHEV)

    descs: list[CarSensorDescription] = [
        CarSensorDescription(
            key="odometer",
            translation_key="odometer",
            name="Odometer",
            device_class=SensorDeviceClass.DISTANCE,
            native_unit_of_measurement=distance,
            state_class=SensorStateClass.TOTAL_INCREASING,
            icon="mdi:speedometer",
            value_fn=lambda s: s["odometer"],
        ),
        CarSensorDescription(
            key="service_total_cost",
            name="Service and repair total cost",
            native_unit_of_measurement=currency,
            state_class=SensorStateClass.TOTAL,
            icon="mdi:wrench",
            value_fn=lambda s: s["service_total_cost"],
        ),
        CarSensorDescription(
            key="service_count",
            name="Service entries",
            state_class=SensorStateClass.TOTAL,
            icon="mdi:clipboard-list",
            value_fn=lambda s: s["service_count"],
        ),
        CarSensorDescription(
            key="next_service_date",
            name="Next service due date",
            device_class=SensorDeviceClass.DATE,
            icon="mdi:calendar-wrench",
            value_fn=lambda s: _parse_date(s["next_service_date"]),
        ),
        CarSensorDescription(
            key="next_service_km",
            name=f"Next service due at {suffix}",
            device_class=SensorDeviceClass.DISTANCE,
            native_unit_of_measurement=distance,
            icon="mdi:wrench-clock",
            value_fn=lambda s: s["next_service_km"],
        ),
        CarSensorDescription(
            key="parts_due",
            name="Parts to replace soon",
            state_class=SensorStateClass.MEASUREMENT,
            icon="mdi:alert-circle-outline",
            value_fn=lambda s: s["parts_due"],
            attrs_fn=lambda s: {
                "parts": [
                    {"name": p["name"], "replace_by": p["replace_by"], "days_left": p["days_left"]}
                    for p in s["parts"]
                    if p["due"]
                ]
            },
        ),
    ]

    if has_fuel:
        descs += [
            CarSensorDescription(
                key="fuel_consumption",
                name="Fuel consumption",
                native_unit_of_measurement=f"L/100 {suffix}",
                state_class=SensorStateClass.MEASUREMENT,
                icon="mdi:gas-station",
                value_fn=lambda s: s["fuel_consumption"],
            ),
            CarSensorDescription(
                key="fuel_total_liters",
                name="Fuel total",
                native_unit_of_measurement="L",
                state_class=SensorStateClass.TOTAL,
                icon="mdi:gas-station",
                value_fn=lambda s: s["fuel_total_liters"],
            ),
            CarSensorDescription(
                key="fuel_total_cost",
                name="Fuel total cost",
                native_unit_of_measurement=currency,
                state_class=SensorStateClass.TOTAL,
                icon="mdi:cash",
                value_fn=lambda s: s["fuel_total_cost"],
            ),
            CarSensorDescription(
                key="fuel_price_per_liter",
                name="Fuel price per litre",
                native_unit_of_measurement=f"{currency}/L",
                state_class=SensorStateClass.MEASUREMENT,
                icon="mdi:currency-usd",
                value_fn=lambda s: s["fuel_price_per_liter"],
            ),
        ]

    if has_energy:
        descs += [
            CarSensorDescription(
                key="energy_consumption",
                name="Energy consumption",
                native_unit_of_measurement=f"kWh/100 {suffix}",
                state_class=SensorStateClass.MEASUREMENT,
                icon="mdi:ev-station",
                value_fn=lambda s: s["energy_consumption"],
            ),
            CarSensorDescription(
                key="energy_total_kwh",
                name="Energy total",
                native_unit_of_measurement="kWh",
                state_class=SensorStateClass.TOTAL,
                icon="mdi:ev-station",
                value_fn=lambda s: s["energy_total_kwh"],
            ),
            CarSensorDescription(
                key="energy_total_cost",
                name="Charging total cost",
                native_unit_of_measurement=currency,
                state_class=SensorStateClass.TOTAL,
                icon="mdi:cash",
                value_fn=lambda s: s["energy_total_cost"],
            ),
            CarSensorDescription(
                key="energy_price_per_kwh",
                name="Charging price per kWh",
                native_unit_of_measurement=f"{currency}/kWh",
                state_class=SensorStateClass.MEASUREMENT,
                icon="mdi:currency-usd",
                value_fn=lambda s: s["energy_price_per_kwh"],
            ),
        ]

    for doc_type in DOC_TYPES:
        name = DOC_NAMES[doc_type]
        descs.append(
            CarSensorDescription(
                key=f"{doc_type}_days_left",
                name=f"{name} days left",
                native_unit_of_measurement=UnitOfTime.DAYS,
                state_class=SensorStateClass.MEASUREMENT,
                icon="mdi:calendar-clock",
                value_fn=lambda s, d=doc_type: s["documents"][d]["days_left"],
                attrs_fn=_doc_attrs(doc_type),
            )
        )
    return descs


class CarReportSensor(CarReportEntity, SensorEntity):
    entity_description: CarSensorDescription

    def __init__(self, store: CarStore, description: CarSensorDescription) -> None:
        super().__init__(store, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.summary)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attrs_fn
        return fn(self.summary) if fn else None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    store: CarStore = hass.data[DOMAIN][entry.entry_id]
    cfg = car_config(entry)
    descs = build_descriptions(
        cfg.get("vehicle_type", VEHICLE_FUEL),
        cfg.get(CONF_DISTANCE_UNIT, DEFAULT_DISTANCE_UNIT),
        cfg.get(CONF_CURRENCY, DEFAULT_CURRENCY),
    )
    async_add_entities(CarReportSensor(store, d) for d in descs)
