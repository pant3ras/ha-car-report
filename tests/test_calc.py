import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "custom_components" / "car_report"))

import calc  # noqa: E402


def e(odo, qty, full=True, day="2026-01-01", cost=0.0):
    return {"odometer": odo, "quantity": qty, "full": full, "date": day, "cost": cost}


class ConsumptionTests(unittest.TestCase):
    def test_simple_full_tank_pairs(self):
        # 500 km on 40 L -> 8.0 L/100km; then 400 km on 36 L -> 9.0
        res = calc.consumption([e(1000, 40), e(1500, 40), e(1900, 36)])
        self.assertEqual(res.distance_km, 900)
        self.assertEqual(res.quantity, 76)
        self.assertAlmostEqual(res.per_100km, round(76 / 900 * 100, 2))

    def test_first_entry_is_baseline_only(self):
        res = calc.consumption([e(1000, 40)])
        self.assertIsNone(res.per_100km)

    def test_partial_fills_carried_to_next_full(self):
        # partial 10 L at 1200, then full 30 L at 1500: 500 km on 40 L
        res = calc.consumption([e(1000, 40), e(1200, 10, full=False), e(1500, 30)])
        self.assertEqual(res.distance_km, 500)
        self.assertEqual(res.quantity, 40)
        self.assertEqual(res.per_100km, 8.0)

    def test_unsorted_input_is_sorted_by_odometer(self):
        res = calc.consumption([e(1500, 40), e(1000, 40)])
        self.assertEqual(res.distance_km, 500)
        self.assertEqual(res.per_100km, 8.0)

    def test_duplicate_odometer_is_skipped_not_lost(self):
        res = calc.consumption([e(1000, 40), e(1000, 5), e(1500, 40)])
        self.assertEqual(res.distance_km, 500)
        self.assertEqual(res.quantity, 45)

    def test_empty(self):
        self.assertIsNone(calc.consumption([]).per_100km)


class CostTests(unittest.TestCase):
    def test_total_cost(self):
        self.assertEqual(calc.total_cost([{"cost": 100.5}, {"cost": 49.5}, {}]), 150.0)

    def test_price_per_unit_ignores_incomplete(self):
        entries = [{"cost": 300, "quantity": 30}, {"cost": 0, "quantity": 20}, {"cost": 100}]
        self.assertEqual(calc.price_per_unit(entries), 10.0)
        self.assertIsNone(calc.price_per_unit([]))


class ReminderTests(unittest.TestCase):
    def test_threshold_tightest_applicable(self):
        lead = [30, 14, 7]
        self.assertIsNone(calc.reminder_threshold(40, lead))
        self.assertEqual(calc.reminder_threshold(30, lead), 30)
        self.assertEqual(calc.reminder_threshold(12, lead), 14)
        self.assertEqual(calc.reminder_threshold(7, lead), 7)
        self.assertEqual(calc.reminder_threshold(0, lead), 7)
        self.assertEqual(calc.reminder_threshold(-3, lead), 0)

    def test_days_until(self):
        self.assertEqual(calc.days_until(date(2027, 1, 1), date(2026, 12, 12)), 20)
        self.assertEqual(calc.days_until(date(2026, 12, 1), date(2026, 12, 12)), -11)


class MiscTests(unittest.TestCase):
    def test_latest_by(self):
        items = [{"expiry": "2026-01-01"}, {"expiry": "2027-05-01"}, {"expiry": None}]
        self.assertEqual(calc.latest_by(items, "expiry")["expiry"], "2027-05-01")
        self.assertIsNone(calc.latest_by([], "expiry"))

    def test_current_odometer(self):
        self.assertEqual(calc.current_odometer([{"odometer": 10}, {"odometer": 99.5}]), 99.5)
        self.assertIsNone(calc.current_odometer([]))

    def test_odometer_bounds(self):
        readings = [
            {"id": "a", "date": "2026-01-01", "odometer": 1000},
            {"id": "b", "date": "2026-02-01", "odometer": 1500},
            {"id": "c", "date": "2026-02-01", "odometer": 1600},
            {"id": "d", "date": "2026-03-01", "odometer": 2000},
            {"id": "e", "date": "2026-04-01", "odometer": None},
        ]
        # Between the January and March readings; same-day readings don't count.
        self.assertEqual(calc.odometer_bounds(readings, "2026-02-01"), (1000.0, 2000.0))
        self.assertEqual(calc.odometer_bounds(readings, "2026-02-15"), (1600.0, 2000.0))
        self.assertEqual(calc.odometer_bounds(readings, "2025-12-01"), (None, 1000.0))
        self.assertEqual(calc.odometer_bounds(readings, "2026-05-01"), (2000.0, None))
        # The entry being edited does not limit itself.
        self.assertEqual(calc.odometer_bounds(readings, "2026-03-01", exclude_id="d"), (1600.0, None))
        self.assertEqual(calc.odometer_bounds([], "2026-01-01"), (None, None))

    def test_add_months(self):
        self.assertEqual(calc.add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(calc.add_months(date(2026, 3, 15), 12), date(2027, 3, 15))
        self.assertEqual(calc.add_months(date(2024, 2, 29), 12), date(2025, 2, 28))
        self.assertEqual(calc.add_months(date(2026, 11, 10), 3), date(2027, 2, 10))

    def test_units(self):
        self.assertEqual(calc.km_to_display(160.9344, "mi"), 100.0)
        self.assertEqual(calc.km_to_display(100, "km"), 100.0)
        self.assertAlmostEqual(calc.km_to_store(100, "mi"), 160.93, places=2)
        self.assertEqual(calc.consumption_display(8.0, "km"), 8.0)
        self.assertEqual(calc.consumption_display(8.0, "mi"), 12.87)
        self.assertIsNone(calc.consumption_display(None, "mi"))


if __name__ == "__main__":
    unittest.main()
