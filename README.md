# Car Report for Home Assistant

Track several cars in Home Assistant:

- **Mileage** (odometer) and **consumption**: fuel L/100 km, EV/plug-in kWh/100 km
- **Costs**: fuel, charging and service spending, price per litre / kWh
- **Service and repair history**: service, repair, tyres, inspection, other, with next-due date or km
- **Documents**: RCA, Casco, ITP, Rovinieta. Days left, plus reminders before expiry
- **Replaceable parts**: things replaced after some time, such as a first-aid kit or fire extinguisher. Set a replace-by date or every N months, with reminders before it is due
- **Dashboard card** to add, edit and delete entries and see history

## Install (HACS, HA OS)

1. In HACS: *⋮ → Custom repositories*, add this repository as type **Integration**.
2. Install **Car Report** and restart Home Assistant.
3. *Settings → Devices & services → Add integration → Car Report*. Repeat for each car.
4. Add the card to a dashboard: *Add card → Car Report* (or YAML `type: custom:car-report-card`).
   Optional: set `entry_id` to pin the card to one car, with no car picker; for several cars, use one dashboard view per car. Without `entry_id` the card shows a picker when there is more than one car.
   The card's Overview tab shows each car's `entry_id`, which the services need.
5. Optional 360° view: `type: custom:car-report-spin-card` turns a car round from numbered photos, such as the turntable frames of a car maker's online configurator. Set `frames_url` with `{n}` where the frame number goes (from 1), plus `frames` (default 36), `start`, `auto_rotate` (seconds per turn, 0 = off), `aspect_ratio` (the crop, default `1920 / 720`) and `background`. Drag it, or use the arrow keys, to turn it. Photos from a car maker's site are theirs: use them on your own dashboard only, and don't add them to this repository.

Manual install: copy `custom_components/car_report` into your HA `config/custom_components/` folder and restart.

## Setting up a car

| Field | Notes |
|---|---|
| Vehicle type | Petrol/diesel/LPG, Electric, Plug-in hybrid. Decides which fuel or charging entities and entries are used. |
| Distance unit | km or miles. Values are stored in km; display and input use the chosen unit. |
| Currency | Free text, e.g. `RON` or `EUR`. Shown on cost sensors. |
| Notify service | Optional, e.g. `mobile_app_your_phone`. Reminders also always appear as a persistent notification. |
| Reminder lead times | Comma-separated days, default `30, 14, 7`. You get one reminder when a document enters each window, plus one when it expires. |

Change these later via *Configure* on the car.

## Reminders

- Checked every day at **09:00** (and once at startup).
- A reminder is sent once per document and lead-time window. A renewed document (new expiry date) starts a new cycle.
- Use the `car_report.check_reminders` service to check now.
- Replaceable parts use the same lead times. A part is due when its replace-by date comes within a lead time, or has passed. Reminders say "must be replaced in N days". Renewing a part (new date) starts a new reminder cycle.

## Entities per car

- `sensor`: odometer, next service date/distance, service total cost and count, fuel consumption, fuel totals and price, energy consumption, energy totals and price, *parts to replace soon* (a count; the attributes list the parts), and *days left* for each of RCA, Casco, ITP, Rovinieta.
- `binary_sensor`: *expiring soon* for each document. On when inside the reminder window or expired. Use these in automations.

## Services (`car_report`)

All take `entry_id` (the car). The dashboard card calls them for you. Item ids for `update_entry` and `remove_entry` come from the `car_report/data` WebSocket command; in the card, use ✎ and ✕ on a row.

- `add_odometer`: `odometer`, optional `date`, `notes`
- `add_fuel`: `odometer`, `liters`, `cost`, `full_tank` (default on), optional `date`, `notes`
- `add_charge`: `odometer`, `kwh`, `cost`, optional `date`, `notes`
- `add_service`: `description`, `category`, optional `odometer`, `cost`, `date`, `next_due_date`, `next_due_odometer`, `notes`
- `add_document`: `doc_type` (`rca`, `casco`, `itp`, `rovinieta`), `expiry_date`, optional `start_date`, `cost`, `provider`, `policy_number`, `notes`
- `add_part`: `name`, optional `date` (last replaced, default today), `expiry_date` (replace by), `replace_after_months`, `notes`. Give `expiry_date`, `replace_after_months`, or both (the date wins).
- `update_entry`: `log` (`odometer`, `fuel`, `charge`, `service`, `documents`, `parts`), `item_id`, plus only the fields to change, named as in that log's add service. An empty value clears an optional field. The entry is checked like a new one.
- `remove_entry`: `log`, `item_id`
- `check_reminders`: optional `entry_id`

## How consumption is calculated

- Fuel: a *full tank* fill closes a segment. Litres from partial fills before it are added to that segment. Consumption = litres ÷ km since the last full fill. The first full fill is the baseline.
- Charging: each session is treated as a full charge. Consumption = kWh ÷ km since the previous session.
- A new odometer, fuel or charging reading must not be lower than the latest reading. An edited one must fit between the readings dated before and after it; service entries are not counted, since their odometer is often approximate. To fix a mistake, edit the entry (✎) or remove it.

## Known limits (first version)

- Volume is always litres and energy is always kWh (no gallons).
- Consumption over miles is shown as L/100 mi (not mpg).
- Documents are entered by hand. No PDF or photo import.
- Only the latest document of each type counts as active.
- A replaceable part is replaced by editing its date (✎) or by adding it again under the same name. Only the latest entry of each name counts; older ones stay in the table as *replaced*. An edited part's replace-by date is recalculated from the date and months, or kept if you set one.
- The card is plain JavaScript and has no unit tests in the browser.
- The card shows and takes dates in the order set in your Home Assistant profile (*Profile → Date format*): dd/mm/yyyy, unless it says month-day-year or year-month-day. 📅 opens the browser's date picker, which uses the browser's own language.
- The card reloads by itself when one of the car's sensors changes, or when the page is shown again. It waits while you are filling in a form. An entry that changes no sensor (for example an older document) shows after ⟳.

## Development

```powershell
python -m unittest tests.test_calc
python -m pytest
```

`tests/test_calc.py` covers the calculations and needs no Home Assistant. `tests/test_integration.py` needs `pytest-homeassistant-custom-component`.
