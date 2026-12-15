"""Pure calculations for Car Report. No Home Assistant imports, so it is unit-testable."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from typing import Iterable

KM_PER_MILE = 1.609344


@dataclass(frozen=True)
class Consumption:
    """Result of a consumption calculation."""

    per_100km: float | None  # L/100km or kWh/100km; None when there is not enough data
    quantity: float  # total quantity used across the counted segments
    distance_km: float  # total distance across the counted segments


def consumption(entries: Iterable[dict]) -> Consumption:
    """Compute consumption from refuel/charge entries.

    Each entry: {"odometer": km (float), "quantity": litres or kWh (float),
    "full": bool (True if the tank/battery was filled to full), "date": ISO str}.

    Method: the first full entry is the baseline. Quantities of partial entries are
    carried forward until the next full entry; at each full entry the carried quantity
    is divided over the distance since the previous full entry. Entries with a
    non-increasing odometer are skipped (their quantity is still carried forward).
    """
    ordered = sorted(entries, key=lambda e: (e["odometer"], e["date"]))
    total_qty = 0.0
    total_km = 0.0
    baseline_odo: float | None = None
    carried = 0.0

    for entry in ordered:
        odo = float(entry["odometer"])
        qty = float(entry["quantity"])
        full = bool(entry.get("full", True))

        if baseline_odo is None:
            if full:
                baseline_odo = odo
                carried = 0.0
            continue

        carried += qty
        if not full:
            continue
        distance = odo - baseline_odo
        if distance <= 0:
            continue
        total_qty += carried
        total_km += distance
        baseline_odo = odo
        carried = 0.0

    if total_km <= 0:
        return Consumption(None, 0.0, 0.0)
    return Consumption(round(total_qty / total_km * 100, 2), round(total_qty, 3), round(total_km, 1))


def total_cost(entries: Iterable[dict]) -> float:
    return round(sum(float(e.get("cost", 0) or 0) for e in entries), 2)


def price_per_unit(entries: Iterable[dict]) -> float | None:
    """Cost per litre/kWh over all entries that have both cost and quantity."""
    cost = 0.0
    qty = 0.0
    for e in entries:
        q = float(e.get("quantity", 0) or 0)
        c = float(e.get("cost", 0) or 0)
        if q > 0 and c > 0:
            cost += c
            qty += q
    if qty <= 0:
        return None
    return round(cost / qty, 3)


def latest_by(entries: Iterable[dict], key: str) -> dict | None:
    """Entry with the greatest value of `key` (ISO date or number), or None."""
    best = None
    for e in entries:
        if e.get(key) is None:
            continue
        if best is None or e[key] > best[key]:
            best = e
    return best


def current_odometer(readings: Iterable[dict]) -> float | None:
    values = [float(r["odometer"]) for r in readings if r.get("odometer") is not None]
    return max(values) if values else None


def odometer_bounds(
    readings: Iterable[dict], day: str, exclude_id: str | None = None
) -> tuple[float | None, float | None]:
    """Lowest and highest odometer a reading dated `day` (ISO) can have.

    Not below any earlier reading and not above any later one. Readings on the same
    day do not limit it. None means no limit on that side.
    """
    low: float | None = None
    high: float | None = None
    for r in readings:
        if r.get("id") == exclude_id or r.get("odometer") is None or not r.get("date"):
            continue
        km = float(r["odometer"])
        if r["date"] < day:
            low = km if low is None else max(low, km)
        elif r["date"] > day:
            high = km if high is None else min(high, km)
    return low, high


def days_until(expiry: date, today: date) -> int:
    return (expiry - today).days


def add_months(day: date, months: int) -> date:
    """`day` moved forward by whole months. A day past the month's end becomes its last day."""
    index = day.month - 1 + months
    year = day.year + index // 12
    month = index % 12 + 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def reminder_threshold(days: int, lead_days: Iterable[int]) -> int | None:
    """Tightest lead time that applies, or None if the document is not close yet.

    Expired documents return 0. With lead days [30, 14, 7] and 12 days left the
    threshold is 14; with 40 days left it is None.
    """
    if days < 0:
        return 0
    applicable = [d for d in lead_days if days <= d]
    return min(applicable) if applicable else None


def km_to_display(km: float, unit: str) -> float:
    return round(km / KM_PER_MILE, 1) if unit == "mi" else round(km, 1)


def km_to_store(value: float, unit: str) -> float:
    return round(value * KM_PER_MILE, 2) if unit == "mi" else float(value)


def consumption_display(per_100km: float | None, unit: str) -> float | None:
    """Fuel consumption in L/100 km (metric) or L/100 mi when the car uses miles.

    Electric consumption is shown as kWh/100 km or kWh/100 mi in the same way.
    """
    if per_100km is None:
        return None
    if unit == "mi":
        return round(per_100km * KM_PER_MILE, 2)
    return per_100km
