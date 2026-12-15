"""Builds the per-car summary used by sensors, the websocket API and the dashboard card.

Pure Python: no Home Assistant imports. All stored distances are km; display conversion
happens here. Volumes are always litres and energy always kWh.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from . import calc
from .const import DOC_TYPES


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value)


def build_summary(data: dict[str, Any], distance_unit: str, lead_days: list[int], today: date) -> dict[str, Any]:
    fuel = data.get("fuel", [])
    charge = data.get("charge", [])
    service = data.get("service", [])
    documents = data.get("documents", [])
    odometer_logs = data.get("odometer", [])

    # Charge entries are treated as full top-ups, so each one closes a segment.
    charge_for_calc = [{**c, "full": True} for c in charge]

    current_km = calc.current_odometer(
        [*odometer_logs, *fuel, *charge, *service]
    )

    fuel_cons = calc.consumption(fuel)
    energy_cons = calc.consumption(charge_for_calc)

    unit_suffix = "mi" if distance_unit == "mi" else "km"

    latest_service_date = calc.latest_by(
        [s for s in service if s.get("next_due_date")], "date"
    )
    latest_service_km = calc.latest_by(
        [s for s in service if s.get("next_due_odometer") is not None], "date"
    )

    docs: dict[str, Any] = {}
    for doc_type in DOC_TYPES:
        active = calc.latest_by(
            [d for d in documents if d.get("doc_type") == doc_type and d.get("expiry")],
            "expiry",
        )
        if active is None:
            docs[doc_type] = {
                "expiry": None,
                "days_left": None,
                "expiring": False,
                "provider": None,
                "policy_number": None,
                "cost": None,
                "id": None,
            }
            continue
        expiry = _parse_date(active["expiry"])
        days = calc.days_until(expiry, today)
        docs[doc_type] = {
            "expiry": active["expiry"],
            "days_left": days,
            "expiring": calc.reminder_threshold(days, lead_days) is not None,
            "provider": active.get("provider"),
            "policy_number": active.get("policy_number"),
            "cost": active.get("cost"),
            "id": active.get("id"),
        }

    # Adding a part again records its replacement, so only the latest entry of each name counts
    # (latest "last replaced" date, then the latest added), as with documents of one type.
    latest_parts: dict[str, dict[str, Any]] = {}
    for p in data.get("parts", []):
        if not p.get("replace_by"):
            continue
        name_key = " ".join(str(p.get("name", "")).split()).casefold()
        current = latest_parts.get(name_key)
        if current is None or (p.get("date") or "", p.get("created") or "") >= (
            current.get("date") or "",
            current.get("created") or "",
        ):
            latest_parts[name_key] = p

    parts = []
    for p in latest_parts.values():
        replace_by = _parse_date(p["replace_by"])
        days = calc.days_until(replace_by, today)
        parts.append(
            {
                "id": p.get("id"),
                "name": p.get("name", ""),
                "replace_by": p["replace_by"],
                "days_left": days,
                "due": calc.reminder_threshold(days, lead_days) is not None,
            }
        )
    parts.sort(key=lambda p: p["days_left"])

    return {
        "distance_unit": unit_suffix,
        "parts": parts,
        "parts_due": sum(1 for p in parts if p["due"]),
        "odometer": calc.km_to_display(current_km, unit_suffix) if current_km is not None else None,
        "fuel_consumption": calc.consumption_display(fuel_cons.per_100km, unit_suffix),
        "fuel_consumption_unit": f"L/100 {unit_suffix}",
        "fuel_total_liters": round(sum(float(f.get("quantity", 0) or 0) for f in fuel), 2),
        "fuel_total_cost": calc.total_cost(fuel),
        "fuel_price_per_liter": calc.price_per_unit(fuel),
        "energy_consumption": calc.consumption_display(energy_cons.per_100km, unit_suffix),
        "energy_consumption_unit": f"kWh/100 {unit_suffix}",
        "energy_total_kwh": round(sum(float(c.get("quantity", 0) or 0) for c in charge), 2),
        "energy_total_cost": calc.total_cost(charge),
        "energy_price_per_kwh": calc.price_per_unit(charge),
        "service_total_cost": calc.total_cost(service),
        "service_count": len(service),
        "next_service_date": latest_service_date["next_due_date"] if latest_service_date else None,
        "next_service_km": (
            calc.km_to_display(latest_service_km["next_due_odometer"], unit_suffix)
            if latest_service_km
            else None
        ),
        "documents": docs,
    }
