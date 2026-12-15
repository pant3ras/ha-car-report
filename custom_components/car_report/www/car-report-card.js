/* Car Report dashboard card. Plain JS custom element, no build step.
 *
 * Lovelace config:
 *   type: custom:car-report-card
 *   entry_id: <optional, the car's entry id; if omitted a car picker is shown>
 *
 * Each table row has ✎ (edit the entry in the form above the table) and ✕ (delete).
 * Dates follow the Home Assistant profile's date format, dd/mm/yyyy by default.
 */

const DOC_LABELS = { rca: "RCA", casco: "Casco", itp: "ITP", rovinieta: "Rovinieta" };
const CATEGORY_LABELS = [
  ["service", "Service"],
  ["repair", "Repair"],
  ["tyres", "Tyres"],
  ["inspection", "Inspection"],
  ["other", "Other"],
];
const DOC_OPTIONS = Object.entries(DOC_LABELS);

function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function localToday() {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 10);
}

// Dates are stored as YYYY-MM-DD. They are shown and typed in the order of the user's
// Home Assistant profile (Profile → Date format): day/month/year, unless it says
// month-day-year or year-month-day.
let dateOrder = "DMY";

function setDateOrder(locale) {
  const f = locale && locale.date_format;
  dateOrder = f === "MDY" || f === "YMD" ? f : "DMY";
}

function datePlaceholder() {
  return { DMY: "dd/mm/yyyy", MDY: "mm/dd/yyyy", YMD: "yyyy-mm-dd" }[dateOrder];
}

function fmtDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  if (!m) return iso || "";
  const [, y, mo, d] = m;
  if (dateOrder === "MDY") return `${mo}/${d}/${y}`;
  if (dateOrder === "YMD") return `${y}-${mo}-${d}`;
  return `${d}/${mo}/${y}`;
}

// A typed date as YYYY-MM-DD, or null. Accepts / . - or spaces between the parts.
function parseDate(text) {
  const parts = String(text || "").trim().split(/[/.\-\s]+/);
  if (parts.length !== 3) return null;
  let y, mo, d;
  if (dateOrder === "YMD") [y, mo, d] = parts;
  else if (dateOrder === "MDY") [mo, d, y] = parts;
  else [d, mo, y] = parts;
  if (!/^\d{4}$/.test(y) || !/^\d{1,2}$/.test(mo) || !/^\d{1,2}$/.test(d)) return null;
  const dt = new Date(Date.UTC(Number(y), Number(mo) - 1, Number(d)));
  if (dt.getUTCFullYear() !== Number(y) || dt.getUTCMonth() !== Number(mo) - 1 || dt.getUTCDate() !== Number(d)) {
    return null;
  }
  return `${y}-${mo.padStart(2, "0")}-${d.padStart(2, "0")}`;
}

function daysBetween(fromIso, toIso) {
  const a = Date.parse(fromIso + "T00:00:00");
  const b = Date.parse(toIso + "T00:00:00");
  return Math.round((a - b) / 86400000);
}

function errMessage(err) {
  return (err && (err.message || (err.body && err.body.message))) || String(err);
}

// True when the user has changed a form field from the value it was rendered with.
function isDirty(el) {
  if (el.type === "checkbox") return el.checked !== el.defaultChecked;
  if (el.tagName === "SELECT") {
    const def = Array.prototype.findIndex.call(el.options, (o) => o.defaultSelected);
    return el.selectedIndex !== Math.max(def, 0);
  }
  return el.value !== el.defaultValue;
}

function num(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return Number(value).toLocaleString(undefined, { maximumFractionDigits: digits });
}

function field(name, label, type, opts = {}) {
  return { name, label, type, ...opts };
}

function fieldHtml(f) {
  if (f.type === "checkbox") {
    return `<label class="cb"><input type="checkbox" name="${esc(f.name)}" ${f.checked ? "checked" : ""}> ${esc(f.label)}</label>`;
  }
  if (f.type === "select") {
    const opts = f.options
      .map(([value, label]) => `<option value="${esc(value)}" ${value === f.value ? "selected" : ""}>${esc(label)}</option>`)
      .join("");
    return `<label>${esc(f.label)}<select name="${esc(f.name)}">${opts}</select></label>`;
  }
  const hasValue = f.value !== undefined && f.value !== null && f.value !== "";
  if (f.type === "date") {
    // A text field in the profile's date order, plus 📅 for the browser's own date picker
    // (whose display format follows the browser's language, not Home Assistant's).
    return `<label>${esc(f.label)}<span class="date-field">` +
      `<input type="text" name="${esc(f.name)}" data-date autocomplete="off" placeholder="${datePlaceholder()}" ` +
      `${f.required ? "required" : ""} value="${hasValue ? esc(fmtDate(f.value)) : ""}">` +
      `<button type="button" class="pick" title="Pick a date">📅</button>` +
      `<input type="date" class="native" tabindex="-1" aria-hidden="true"></span></label>`;
  }
  const attrs = [
    f.required ? "required" : "",
    f.calc ? `data-calc="${f.calc}"` : "",
    f.type === "number" ? 'step="any"' : "",
    f.min !== undefined ? `min="${f.min}"` : "",
    hasValue ? `value="${esc(f.value)}"` : "",
    f.placeholder ? `placeholder="${esc(f.placeholder)}"` : "",
  ].join(" ");
  return `<label>${esc(f.label)}<input type="${f.type}" name="${esc(f.name)}" ${attrs}></label>`;
}

// With `editing` (the entry being changed) the form updates that entry instead of adding one.
// Unit price of a fuel or charging entry, or of the latest one in a log (newest first).
function unitPrice(item) {
  if (!item || !(item.quantity > 0) || item.cost == null) return undefined;
  return Math.round((item.cost / item.quantity) * 10000) / 10000;
}

// Quantity, price and total cost fields of the fuel and charging forms. The price has no
// name, so it is not sent: the service stores the total cost.
function costFields(qtyName, qtyLabel, unit, currency, e, latest) {
  return [
    field(qtyName, qtyLabel, "number", { required: true, min: 0, calc: "qty", value: e && e.quantity }),
    field("", `Price (${currency}/${unit})`, "number", { min: 0, calc: "price", value: unitPrice(e || latest) }),
    field("cost", `Total cost (${currency})`, "number", { required: true, min: 0, calc: "total", value: e && e.cost }),
  ];
}

function formHtml(service, fields, submitLabel = "Save", editing = null) {
  const when = editing ? fmtDate(editing.date || editing.expiry || "") : "";
  const note = editing ? `<p class="edit-note">Editing the entry ${when ? `of ${esc(when)}` : ""}</p>` : "";
  const buttons = editing
    ? `<button type="submit" class="primary">Update</button><button type="button" class="cancel" data-cancel>Cancel</button>`
    : `<button type="submit" class="primary">${esc(submitLabel)}</button>`;
  return `<form class="form ${editing ? "editing" : ""}" data-service="${esc(service)}" ${editing ? "data-edit" : ""}>` +
    `${note}${fields.map(fieldHtml).join("")}${buttons}</form>`;
}

function tableHtml(log, columns, items, editingId = null) {
  if (!items.length) return `<p class="muted">Nothing recorded yet.</p>`;
  const head = columns.map((c) => `<th>${esc(c.h)}</th>`).join("") + "<th></th>";
  const rows = items
    .map((item) => {
      const cells = columns.map((c) => `<td>${c.f(item)}</td>`).join("");
      return `<tr class="${item.id === editingId ? "editing" : ""}">${cells}<td class="actions">` +
        `<button class="edit" data-log="${esc(log)}" data-edit="${esc(item.id)}" title="Edit">✎</button>` +
        `<button class="danger" data-log="${esc(log)}" data-remove="${esc(item.id)}" title="Delete">✕</button></td></tr>`;
    })
    .join("");
  return `<div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
}

class CarReportCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._entryId = this._config.entry_id || null;
    this._tab = "overview";
    this._edit = null; // { log, id } of the entry shown in the form for editing
    this._cars = null;
    this._loadingCars = false;
    this._data = null;
  }

  set hass(hass) {
    this._hass = hass;
    const order = dateOrder;
    setDateOrder(hass.locale);
    if (!this._root) this._init();
    else if (order !== dateOrder && this._data && !this._busy()) this._render();
    if (!this._cars && !this._loadingCars) this._loadCars();
    else this._watch();
  }

  connectedCallback() {
    if (!this._onVisible) {
      this._onVisible = () => {
        if (document.visibilityState === "visible") this._requestReload();
      };
    }
    document.addEventListener("visibilitychange", this._onVisible);
    // Shown again after navigating away: the data may have changed meanwhile.
    if (this._data) this._requestReload();
  }

  disconnectedCallback() {
    document.removeEventListener("visibilitychange", this._onVisible);
  }

  getCardSize() {
    return 12;
  }

  static getStubConfig() {
    return {};
  }

  _init() {
    this._root = this.attachShadow({ mode: "open" });
    this._root.innerHTML = `
      <style>
        :host { display: block; }
        .wrap { padding: 16px; color: var(--primary-text-color); }
        .top { display: flex; gap: 8px; align-items: center; margin-bottom: 8px; }
        .top select { flex: 1; padding: 6px; font: inherit; }
        h2 { margin: 4px 0 12px; font-size: 1.2em; }
        nav { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
        nav button { background: none; border: 1px solid var(--divider-color); border-radius: 16px; padding: 4px 12px; cursor: pointer; color: inherit; font: inherit; }
        nav button.active { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 8px; margin-bottom: 12px; }
        .tile { border: 1px solid var(--divider-color); border-radius: 10px; padding: 8px; }
        .tile .label { font-size: 0.8em; color: var(--secondary-text-color); }
        .tile .value { font-size: 1.1em; font-weight: 600; }
        .tile.expiring { border-color: var(--error-color); }
        .form { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 8px; align-items: end; margin-bottom: 12px; }
        .form label { display: flex; flex-direction: column; font-size: 0.85em; color: var(--secondary-text-color); gap: 2px; }
        .form label.cb { flex-direction: row; align-items: center; gap: 6px; }
        .form input, .form select { padding: 6px; font: inherit; color: var(--primary-text-color); background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 6px; }
        button.primary { background: var(--primary-color); color: var(--text-primary-color, #fff); border: none; border-radius: 8px; padding: 8px 14px; cursor: pointer; font: inherit; }
        button.danger { background: none; border: none; color: var(--error-color); cursor: pointer; font: inherit; }
        button#refresh { background: none; border: 1px solid var(--divider-color); border-radius: 8px; padding: 4px 10px; cursor: pointer; color: inherit; font: inherit; }
        .table-wrap { overflow-x: auto; }
        table { width: 100%; border-collapse: collapse; font-size: 0.9em; }
        th, td { text-align: left; padding: 6px 4px; border-bottom: 1px solid var(--divider-color); white-space: nowrap; }
        .muted { color: var(--secondary-text-color); }
        #status { min-height: 1.2em; font-size: 0.9em; margin-bottom: 8px; }
        #status.error { color: var(--error-color); }
        #status.ok { color: var(--success-color, green); }
        .entry-id { font-size: 0.8em; margin: -8px 0 12px; }
        .entry-id code { user-select: all; }
        .date-field { position: relative; display: flex; gap: 4px; }
        .date-field input[type="text"] { flex: 1; min-width: 0; }
        .date-field .native { position: absolute; left: 0; bottom: 0; width: 1px; height: 1px; padding: 0; border: 0; opacity: 0; pointer-events: none; }
        button.pick, button.cancel { background: none; border: 1px solid var(--divider-color); border-radius: 6px; padding: 4px 8px; cursor: pointer; color: inherit; font: inherit; }
        button.cancel { border-radius: 8px; padding: 8px 14px; }
        .form.editing { border: 1px solid var(--primary-color); border-radius: 10px; padding: 8px; }
        .edit-note { grid-column: 1 / -1; margin: 0; color: var(--primary-color); font-weight: 600; }
        td.actions { white-space: nowrap; }
        button.edit { background: none; border: none; color: var(--primary-color); cursor: pointer; font: inherit; }
        tr.editing td { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.12); }
      </style>
      <ha-card>
        <div class="wrap">
          <div class="top">
            <select id="car" aria-label="Car"></select>
            <button id="refresh" title="Refresh">⟳</button>
          </div>
          <nav id="tabs"></nav>
          <div id="status"></div>
          <div id="content"></div>
        </div>
      </ha-card>`;

    const root = this._root;
    root.getElementById("car").addEventListener("change", (e) => {
      this._entryId = e.target.value;
      this._edit = null;
      this._load();
    });
    root.getElementById("refresh").addEventListener("click", () => this._load());
    root.getElementById("tabs").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-tab]");
      if (!btn) return;
      this._tab = btn.dataset.tab;
      this._edit = null;
      this._render();
    });
    const content = root.getElementById("content");
    content.addEventListener("submit", (e) => this._onSubmit(e));
    content.addEventListener("click", (e) => this._onClick(e));
    content.addEventListener("change", (e) => this._onChange(e));
    content.addEventListener("input", (e) => this._onCostInput(e));
  }

  // Quantity × price = total cost. Typing the quantity or the price fills in the total;
  // typing the total (e.g. from a receipt) works out the price instead.
  _onCostInput(e) {
    const role = e.target.dataset && e.target.dataset.calc;
    if (!role) return;
    const form = e.target.closest("form");
    const input = (r) => form.querySelector(`[data-calc="${r}"]`);
    const value = (r) => {
      const v = input(r).value.trim();
      return v === "" ? null : Number(v);
    };
    const qty = value("qty");
    const price = value("price");
    const total = value("total");
    const setTotal = () => { input("total").value = (Math.round(qty * price * 100) / 100).toFixed(2); };
    const setPrice = () => { input("price").value = String(Math.round((total / qty) * 10000) / 10000); };
    if (!(qty > 0)) return;
    if (role === "total") {
      if (total !== null) setPrice();
    } else if (role === "price") {
      if (price !== null) setTotal();
    } else if (price !== null) {
      setTotal();
    } else if (total !== null) {
      setPrice();
    }
  }

  _onClick(e) {
    const btn = e.target.closest("button");
    if (!btn) return;
    if (btn.dataset.edit) {
      this._startEdit(btn.dataset.log, btn.dataset.edit);
    } else if (btn.hasAttribute("data-cancel")) {
      this._edit = null;
      this._setStatus("");
      this._render();
      this._maybeReload();
    } else if (btn.classList.contains("pick")) {
      this._openPicker(btn);
    } else if (btn.dataset.remove) {
      this._onRemove(btn);
    }
  }

  _startEdit(log, id) {
    this._edit = { log, id };
    this._setStatus("");
    this._render();
    const form = this._root.querySelector("form[data-edit]");
    if (!form) return;
    form.scrollIntoView({ block: "nearest", behavior: "smooth" });
    const first = form.querySelector("input:not(.native), select");
    if (first) first.focus({ preventScroll: true });
  }

  _openPicker(btn) {
    const wrap = btn.closest(".date-field");
    const text = wrap.querySelector("input[data-date]");
    const native = wrap.querySelector("input.native");
    native.value = parseDate(text.value) || "";
    try {
      native.showPicker();
    } catch (err) {
      text.focus(); // No picker in this browser: type the date.
    }
  }

  _onChange(e) {
    const el = e.target;
    if (el.classList.contains("native")) {
      const text = el.closest(".date-field").querySelector("input[data-date]");
      if (el.value) text.value = fmtDate(el.value);
    } else if (el.dataset && el.dataset.date !== undefined) {
      const iso = parseDate(el.value);
      if (iso) el.value = fmtDate(iso); // tidy 1.2.2027 into 01/02/2027
    }
  }

  async _loadCars() {
    this._loadingCars = true;
    try {
      const res = await this._hass.callWS({ type: "car_report/cars" });
      this._cars = res.cars || [];
      if (!this._entryId && this._cars.length) this._entryId = this._cars[0].entry_id;
      const select = this._root.getElementById("car");
      select.innerHTML = this._cars
        .map((c) => `<option value="${esc(c.entry_id)}" ${c.entry_id === this._entryId ? "selected" : ""}>${esc(c.name)}</option>`)
        .join("");
      // A card pinned with entry_id shows only that car (one dashboard view per car).
      select.style.display = this._cars.length > 1 && !this._config.entry_id ? "" : "none";
      if (!this._cars.length) {
        this._setStatus("No cars yet. Add one in Settings → Devices & services → Car Report.", false);
        return;
      }
      await this._load();
    } catch (err) {
      this._setStatus(errMessage(err), true);
    } finally {
      this._loadingCars = false;
    }
  }

  async _load() {
    if (!this._entryId || !this._hass) return;
    if (this._loading) {
      this._loadAgain = true;
      return;
    }
    this._loading = true;
    try {
      this._data = await this._hass.callWS({ type: "car_report/data", entry_id: this._entryId });
      this._sig = this._signature();
      this._render();
    } catch (err) {
      this._setStatus(errMessage(err), true);
    } finally {
      this._loading = false;
      if (this._loadAgain) {
        this._loadAgain = false;
        this._load();
      }
    }
  }

  // Auto-refresh: reload when one of this car's entities changes (an entry added on another
  // device or by an automation, the days-left update after midnight). An entry that changes
  // no sensor, such as an older document, still needs the refresh button.

  _carEntityIds() {
    const { entities, devices } = this._hass;
    if (!entities || !devices) return null;
    if (this._idsFor === this._entryId && this._idsFrom === entities) return this._ids;
    this._ids = Object.keys(entities).filter((id) => {
      const ent = entities[id];
      const dev = ent.platform === "car_report" && ent.device_id && devices[ent.device_id];
      return Boolean(dev && (dev.config_entries || []).includes(this._entryId));
    });
    this._idsFor = this._entryId;
    this._idsFrom = entities;
    return this._ids;
  }

  _signature() {
    const ids = this._carEntityIds();
    if (!ids) return null;
    return ids.map((id) => `${id}@${(this._hass.states[id] || {}).last_updated || ""}`).join("|");
  }

  _watch() {
    if (!this._data) return;
    const sig = this._signature();
    if (sig !== null && sig !== this._sig) {
      this._sig = sig;
      this._pendingReload = true;
    }
    this._maybeReload();
  }

  _requestReload() {
    this._pendingReload = true;
    this._maybeReload();
  }

  // Never re-render under the user: wait while a form has focus or unsaved input.
  _maybeReload() {
    if (!this._pendingReload || !this._data || this._busy()) return;
    this._pendingReload = false;
    this._load();
  }

  _busy() {
    const active = this._root.activeElement;
    if (active && active.closest && active.closest("form")) return true;
    // Not the hidden date pickers: their value only mirrors the text field.
    return Array.prototype.some.call(this._root.querySelectorAll("form input:not(.native), form select"), isDirty);
  }

  // The entry being edited in this log, or null.
  _editItem(log) {
    if (!this._edit || this._edit.log !== log) return null;
    return (this._data.logs[log] || []).find((i) => i.id === this._edit.id) || null;
  }

  _editId(log) {
    return this._edit && this._edit.log === log ? this._edit.id : null;
  }

  _tabs() {
    const v = this._data.config.vehicle_type;
    const tabs = [["overview", "Overview"]];
    if (v === "fuel" || v === "phev") tabs.push(["fuel", "Fuel"]);
    if (v === "electric" || v === "phev") tabs.push(["charge", "Charging"]);
    tabs.push(["service", "Service"], ["documents", "Documents"], ["parts", "Parts"]);
    return tabs;
  }

  _render() {
    if (!this._data) return;
    const tabs = this._tabs();
    if (!tabs.some(([key]) => key === this._tab)) this._tab = "overview";
    // The entry being edited was deleted meanwhile (here or on another device).
    if (this._edit && !this._editItem(this._edit.log)) this._edit = null;

    this._root.getElementById("tabs").innerHTML = tabs
      .map(([key, label]) => `<button data-tab="${key}" class="${key === this._tab ? "active" : ""}">${esc(label)}</button>`)
      .join("");

    const content = this._root.getElementById("content");
    const html = {
      overview: () => this._overview(),
      fuel: () => this._fuel(),
      charge: () => this._charge(),
      service: () => this._service(),
      documents: () => this._documents(),
      parts: () => this._parts(),
    }[this._tab]();
    content.innerHTML = html;
  }

  _setStatus(message, isError) {
    const el = this._root.getElementById("status");
    el.textContent = message || "";
    el.className = message ? (isError ? "error" : "ok") : "";
  }

  get _unit() {
    return this._data.config.distance_unit;
  }

  get _currency() {
    return this._data.config.currency;
  }

  _overview() {
    const s = this._data.summary;
    const cfg = this._data.config;
    const tiles = [];
    tiles.push(tile("Odometer", s.odometer === null ? "—" : `${num(s.odometer, 0)} ${this._unit}`));
    if (cfg.vehicle_type !== "electric") {
      tiles.push(tile("Fuel consumption", s.fuel_consumption === null ? "—" : `${num(s.fuel_consumption)} ${s.fuel_consumption_unit}`));
      tiles.push(tile("Fuel spent", `${num(s.fuel_total_cost)} ${this._currency}`));
    }
    if (cfg.vehicle_type !== "fuel") {
      tiles.push(tile("Energy consumption", s.energy_consumption === null ? "—" : `${num(s.energy_consumption)} ${s.energy_consumption_unit}`));
      tiles.push(tile("Charging spent", `${num(s.energy_total_cost)} ${this._currency}`));
    }
    tiles.push(tile("Service spent", `${num(s.service_total_cost)} ${this._currency}`));
    tiles.push(
      tile(
        "Next service",
        s.next_service_date
          ? fmtDate(s.next_service_date)
          : s.next_service_km !== null ? `at ${num(s.next_service_km, 0)} ${this._unit}` : "—"
      )
    );

    tiles.push(tile("Parts to replace", s.parts_due ? String(s.parts_due) : "none", s.parts_due > 0));

    const docTiles = Object.entries(s.documents).map(([key, d]) => {
      const label = DOC_LABELS[key] || key;
      if (!d.expiry) return tile(label, "not recorded", false);
      const value = `${fmtDate(d.expiry)} · ${d.days_left} d`;
      return tile(label, value, d.expiring);
    });

    const e = this._editItem("odometer");
    const odometerForm = formHtml("add_odometer", [
      field("odometer", `Odometer (${this._unit})`, "number", { required: true, min: 0, value: e && e.odometer }),
      field("date", "Date", "date", { required: true, value: e ? e.date : localToday() }),
      field("notes", "Notes", "text", { value: e && e.notes }),
    ], "Add reading", e);

    const odometerTable = tableHtml(
      "odometer",
      [
        { h: "Date", f: (i) => esc(fmtDate(i.date)) },
        { h: `Odometer (${this._unit})`, f: (i) => num(i.odometer, 0) },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      this._data.logs.odometer,
      this._editId("odometer")
    );

    return `<h2>${esc(cfg.name)}</h2>
      <p class="muted entry-id">entry_id <code>${esc(this._data.entry_id)}</code> · for car_report actions in scripts and automations</p>
      <div class="tiles">${tiles.join("")}</div>
      <div class="tiles">${docTiles.join("")}</div>
      ${odometerForm}${odometerTable}`;
  }

  _fuel() {
    const cfg = this._data.config;
    const e = this._editItem("fuel");
    const form = formHtml("add_fuel", [
      field("date", "Date", "date", { required: true, value: e ? e.date : localToday() }),
      field("odometer", `Odometer (${this._unit})`, "number", { required: true, min: 0, value: e && e.odometer }),
      ...costFields("liters", "Litres", "L", this._currency, e, this._data.logs.fuel[0]),
      { name: "full_tank", label: "Full tank", type: "checkbox", checked: e ? e.full !== false : true },
      field("notes", "Notes", "text", { value: e && e.notes }),
    ], "Save", e);
    const table = tableHtml(
      "fuel",
      [
        { h: "Date", f: (i) => esc(fmtDate(i.date)) },
        { h: `Odometer (${this._unit})`, f: (i) => num(i.odometer, 0) },
        { h: "Litres", f: (i) => num(i.quantity, 2) },
        { h: `Cost (${this._currency})`, f: (i) => num(i.cost, 2) },
        { h: `${this._currency}/L`, f: (i) => (i.quantity > 0 ? num(i.cost / i.quantity, 3) : "—") },
        { h: "Full", f: (i) => (i.full ? "✓" : "—") },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      this._data.logs.fuel,
      this._editId("fuel")
    );
    return `<h2>Fuel · ${esc(cfg.name)}</h2>
      <div class="tiles">
        ${tile("Consumption", this._data.summary.fuel_consumption === null ? "—" : `${num(this._data.summary.fuel_consumption)} ${this._data.summary.fuel_consumption_unit}`)}
        ${tile("Litres total", num(this._data.summary.fuel_total_liters))}
        ${tile("Cost total", `${num(this._data.summary.fuel_total_cost)} ${this._currency}`)}
      </div>
      ${form}${table}`;
  }

  _charge() {
    const cfg = this._data.config;
    const e = this._editItem("charge");
    const form = formHtml("add_charge", [
      field("date", "Date", "date", { required: true, value: e ? e.date : localToday() }),
      field("odometer", `Odometer (${this._unit})`, "number", { required: true, min: 0, value: e && e.odometer }),
      ...costFields("kwh", "kWh added", "kWh", this._currency, e, this._data.logs.charge[0]),
      field("notes", "Notes", "text", { value: e && e.notes }),
    ], "Save", e);
    const table = tableHtml(
      "charge",
      [
        { h: "Date", f: (i) => esc(fmtDate(i.date)) },
        { h: `Odometer (${this._unit})`, f: (i) => num(i.odometer, 0) },
        { h: "kWh", f: (i) => num(i.quantity, 2) },
        { h: `Cost (${this._currency})`, f: (i) => num(i.cost, 2) },
        { h: `${this._currency}/kWh`, f: (i) => (i.quantity > 0 ? num(i.cost / i.quantity, 3) : "—") },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      this._data.logs.charge,
      this._editId("charge")
    );
    return `<h2>Charging · ${esc(cfg.name)}</h2>
      <div class="tiles">
        ${tile("Consumption", this._data.summary.energy_consumption === null ? "—" : `${num(this._data.summary.energy_consumption)} ${this._data.summary.energy_consumption_unit}`)}
        ${tile("kWh total", num(this._data.summary.energy_total_kwh))}
        ${tile("Cost total", `${num(this._data.summary.energy_total_cost)} ${this._currency}`)}
      </div>
      ${form}${table}`;
  }

  _service() {
    const e = this._editItem("service");
    const form = formHtml("add_service", [
      field("date", "Date", "date", { required: true, value: e ? e.date : localToday() }),
      field("description", "Description", "text", { required: true, value: e && e.description }),
      { name: "category", label: "Category", type: "select", options: CATEGORY_LABELS, value: e ? e.category : "service" },
      field("odometer", `Odometer (${this._unit})`, "number", { min: 0, value: e && e.odometer }),
      field("cost", `Cost (${this._currency})`, "number", { min: 0, value: e && e.cost }),
      field("next_due_date", "Next due date", "date", { value: e && e.next_due_date }),
      field("next_due_odometer", `Next due at (${this._unit})`, "number", { min: 0, value: e && e.next_due_odometer }),
      field("notes", "Notes", "text", { value: e && e.notes }),
    ], "Save", e);
    const table = tableHtml(
      "service",
      [
        { h: "Date", f: (i) => esc(fmtDate(i.date)) },
        { h: "Category", f: (i) => esc(i.category) },
        { h: "Description", f: (i) => esc(i.description) },
        { h: `Odometer (${this._unit})`, f: (i) => (i.odometer == null ? "—" : num(i.odometer, 0)) },
        { h: `Cost (${this._currency})`, f: (i) => num(i.cost, 2) },
        { h: "Next due", f: (i) => esc([i.next_due_date ? fmtDate(i.next_due_date) : null, i.next_due_odometer != null ? num(i.next_due_odometer, 0) + " " + this._unit : null].filter(Boolean).join(" / ") || "—") },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      this._data.logs.service,
      this._editId("service")
    );
    return `<h2>Service and repairs · ${esc(this._data.config.name)}</h2>
      <div class="tiles">
        ${tile("Entries", String(this._data.summary.service_count))}
        ${tile("Total cost", `${num(this._data.summary.service_total_cost)} ${this._currency}`)}
      </div>
      ${form}${table}`;
  }

  _documents() {
    const today = localToday();
    const s = this._data.summary;
    const cards = Object.entries(s.documents).map(([key, d]) => {
      const label = DOC_LABELS[key] || key;
      if (!d.expiry) return tile(label, "not recorded", false);
      return tile(label, `expires ${fmtDate(d.expiry)}`, d.expiring, `${d.days_left} days left`);
    });
    const e = this._editItem("documents");
    const form = formHtml("add_document", [
      { name: "doc_type", label: "Document", type: "select", options: DOC_OPTIONS, value: e && e.doc_type },
      field("start_date", "Start date", "date", { value: e && e.start_date }),
      field("expiry_date", "Expiry date", "date", { required: true, value: e && e.expiry }),
      field("cost", `Cost (${this._currency})`, "number", { min: 0, value: e && e.cost }),
      field("provider", "Provider", "text", { value: e && e.provider }),
      field("policy_number", "Policy / reference no.", "text", { value: e && e.policy_number }),
      field("notes", "Notes", "text", { value: e && e.notes }),
    ], "Add document", e);
    const table = tableHtml(
      "documents",
      [
        { h: "Document", f: (i) => esc(DOC_LABELS[i.doc_type] || i.doc_type) },
        { h: "Start", f: (i) => esc(i.start_date ? fmtDate(i.start_date) : "—") },
        { h: "Expires", f: (i) => esc(fmtDate(i.expiry)) },
        { h: "Days left", f: (i) => num(daysBetween(i.expiry, today), 0) },
        { h: "Cost", f: (i) => num(i.cost, 2) },
        { h: "Provider", f: (i) => esc(i.provider || "") },
        { h: "Policy", f: (i) => esc(i.policy_number || "") },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      this._data.logs.documents,
      this._editId("documents")
    );
    return `<h2>Documents · ${esc(this._data.config.name)}</h2>
      <div class="tiles">${cards.join("")}</div>
      ${form}${table}`;
  }

  _parts() {
    const today = localToday();
    const s = this._data.summary;
    const items = this._data.logs.parts;
    // Only the latest entry of each part counts; older ones are its earlier replacements.
    const current = new Set((s.parts || []).map((p) => p.id));
    const e = this._editItem("parts");
    const form = formHtml("add_part", [
      field("name", "Name", "text", { required: true, value: e && e.name, placeholder: "e.g. First-aid kit" }),
      field("date", "Last replaced", "date", { required: true, value: e ? e.date : localToday() }),
      field("expiry_date", "Replace by", "date", { value: e && e.expiry }),
      field("replace_after_months", "Or every (months)", "number", { min: 1, value: e && e.replace_after_months }),
      field("notes", "Notes", "text", { value: e && e.notes }),
    ], "Add part", e);
    const table = tableHtml(
      "parts",
      [
        { h: "Name", f: (i) => esc(i.name) },
        { h: "Last replaced", f: (i) => esc(fmtDate(i.date)) },
        { h: "Replace by", f: (i) => esc(fmtDate(i.replace_by)) },
        { h: "Days left", f: (i) => (current.has(i.id) ? num(daysBetween(i.replace_by, today), 0) : "replaced") },
        { h: "Every", f: (i) => (i.replace_after_months ? `${i.replace_after_months} months` : "—") },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      items,
      this._editId("parts")
    );
    return `<h2>Replaceable parts · ${esc(this._data.config.name)}</h2>
      <p class="muted">Things replaced after some time, such as a first-aid kit (trusă medicală) or a fire extinguisher (stingător).</p>
      <div class="tiles">
        ${tile("Parts", String(current.size))}
        ${tile("To replace soon", String(s.parts_due), s.parts_due > 0)}
      </div>
      ${form}${table}`;
  }

  async _onSubmit(e) {
    const form = e.target;
    if (!form.dataset || !form.dataset.service) return;
    e.preventDefault();
    const editing = form.hasAttribute("data-edit") ? this._edit : null;
    const data = { entry_id: this._entryId };
    // Not `form.elements`: Home Assistant's frontend loads an ElementInternals polyfill that
    // replaces it with a collection whose iterator throws "Method not implemented".
    for (const el of form.querySelectorAll("input, select, textarea")) {
      if (!el.name) continue;
      if (el.type === "checkbox") {
        data[el.name] = el.checked;
        continue;
      }
      const value = el.value.trim();
      if (value === "") {
        if (editing) data[el.name] = null; // clears the field
      } else if (el.dataset.date !== undefined) {
        const iso = parseDate(value);
        if (!iso) {
          this._setStatus(`"${value}" is not a date. Use ${datePlaceholder()}.`, true);
          el.focus();
          return;
        }
        data[el.name] = iso;
      } else if (el.type === "number") {
        data[el.name] = Number(value);
      } else {
        data[el.name] = value;
      }
    }
    if (editing) Object.assign(data, { log: editing.log, item_id: editing.id });
    try {
      await this._hass.callService("car_report", editing ? "update_entry" : form.dataset.service, data);
      if (editing) this._edit = null;
      this._setStatus(editing ? "Updated." : "Saved.", false);
      await this._load();
    } catch (err) {
      this._setStatus(errMessage(err), true);
    }
  }

  async _onRemove(btn) {
    if (!window.confirm("Delete this entry?")) return;
    try {
      await this._hass.callService("car_report", "remove_entry", {
        entry_id: this._entryId,
        log: btn.dataset.log,
        item_id: btn.dataset.remove,
      });
      this._setStatus("Deleted.", false);
      await this._load();
    } catch (err) {
      this._setStatus(errMessage(err), true);
    }
  }
}

function tile(label, value, expiring = false, sub = "") {
  return `<div class="tile ${expiring ? "expiring" : ""}"><div class="label">${esc(label)}</div>` +
    `<div class="value">${esc(value)}</div>${sub ? `<div class="label">${esc(sub)}</div>` : ""}</div>`;
}

/* 360° view from numbered photos, such as a car configurator's turntable frames.
 *
 *   type: custom:car-report-spin-card
 *   frames_url: https://…/{n}/36.jpg   required; {n} is the frame number, from 1
 *   frames: 36                          how many photos make one full turn
 *   start: 1                            the frame shown first
 *   auto_rotate: 12                     seconds per turn until it is touched; 0 = off
 *   aspect_ratio: "1920 / 720"          the shown crop of each photo (centred)
 *   background: "#fff"                  behind the photos
 *
 * Drag (mouse or finger) or use the arrow keys to turn it. Dragging right shows the
 * next frame: number the frames the way the car turns when you drag it right.
 */
class CarReportSpinCard extends HTMLElement {
  setConfig(config) {
    if (!config || typeof config.frames_url !== "string" || !config.frames_url.includes("{n}")) {
      throw new Error("Set frames_url, with {n} where the frame number goes.");
    }
    const frames = Number(config.frames ?? 36);
    if (!Number.isInteger(frames) || frames < 2) throw new Error("frames must be a whole number, 2 or more.");
    this._config = {
      start: 1,
      auto_rotate: 12,
      aspect_ratio: "1920 / 720",
      background: "#fff",
      ...config,
      frames,
    };
    this._frame = ((Math.round(Number(this._config.start) || 1) - 1) % frames + frames) % frames;
    this._touched = false;
    this._stopAuto();
    this._render();
  }

  set hass(_hass) {
    // Nothing live to show.
  }

  getCardSize() {
    return 4;
  }

  connectedCallback() {
    this._startAuto();
  }

  disconnectedCallback() {
    this._stopAuto();
  }

  _url(index) {
    return this._config.frames_url.replace("{n}", String(index + 1));
  }

  _render() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const c = this._config;
    this.shadowRoot.innerHTML = `
      <style>
        ha-card { overflow: hidden; background: ${esc(c.background)}; }
        .stage { position: relative; aspect-ratio: ${esc(c.aspect_ratio)}; cursor: grab;
          touch-action: pan-y; user-select: none; -webkit-user-select: none; outline: none; }
        .stage.dragging { cursor: grabbing; }
        .stage:focus-visible { box-shadow: inset 0 0 0 2px var(--primary-color); }
        img { display: block; width: 100%; height: 100%; object-fit: cover;
          object-position: center; pointer-events: none; }
        .hint { position: absolute; right: 12px; bottom: 10px; padding: 2px 10px;
          border-radius: 10px; background: rgba(0, 0, 0, 0.55); color: #fff;
          font-size: 12px; transition: opacity 0.4s; }
        .hint.hidden { opacity: 0; }
        .bar { position: absolute; left: 0; bottom: 0; height: 3px; width: 0;
          background: var(--primary-color); transition: width 0.2s, opacity 0.4s; }
        .bar.done { opacity: 0; }
      </style>
      <ha-card>
        <div class="stage" tabindex="0" role="img"
          aria-label="360° view. Drag it, or use the left and right arrow keys, to turn it.">
          <img alt="" draggable="false">
          <div class="hint">⟷ drag to turn</div>
          <div class="bar"></div>
        </div>
      </ha-card>`;
    this._stage = this.shadowRoot.querySelector(".stage");
    this._img = this.shadowRoot.querySelector("img");
    this._hint = this.shadowRoot.querySelector(".hint");
    this._bar = this.shadowRoot.querySelector(".bar");
    this._img.src = this._url(this._frame);
    this._preload();

    this._stage.addEventListener("pointerdown", (ev) => this._onDown(ev));
    this._stage.addEventListener("pointermove", (ev) => this._onMove(ev));
    this._stage.addEventListener("pointerup", (ev) => this._onUp(ev));
    this._stage.addEventListener("pointercancel", (ev) => this._onUp(ev));
    this._stage.addEventListener("keydown", (ev) => {
      if (ev.key !== "ArrowRight" && ev.key !== "ArrowLeft") return;
      ev.preventDefault();
      this._touch();
      this._show(this._frame + (ev.key === "ArrowRight" ? 1 : -1));
    });
  }

  _preload() {
    const total = this._config.frames;
    let done = 0;
    this._ready = false;
    // Keep the Image objects so the browser keeps the frames in memory.
    this._cache = Array.from({ length: total }, (_, i) => {
      const img = new Image();
      img.onload = img.onerror = () => {
        done += 1;
        this._bar.style.width = `${(done / total) * 100}%`;
        if (done === total) {
          this._bar.classList.add("done");
          this._ready = true;
          this._startAuto();
        }
      };
      img.src = this._url(i);
      return img;
    });
  }

  _show(index) {
    const n = this._config.frames;
    this._frame = ((index % n) + n) % n;
    this._img.src = this._url(this._frame);
  }

  _touch() {
    this._touched = true;
    this._stopAuto();
    this._hint.classList.add("hidden");
  }

  _onDown(ev) {
    if (ev.button !== undefined && ev.button !== 0) return;
    this._touch();
    this._drag = { x: ev.clientX, frame: this._frame, id: ev.pointerId };
    this._stage.setPointerCapture(ev.pointerId);
    this._stage.classList.add("dragging");
  }

  _onMove(ev) {
    if (!this._drag || ev.pointerId !== this._drag.id) return;
    // A drag across the whole width turns the car half way round.
    const perFrame = Math.max(this._stage.clientWidth / (this._config.frames / 2), 4);
    this._show(this._drag.frame + Math.round((ev.clientX - this._drag.x) / perFrame));
  }

  _onUp(ev) {
    if (!this._drag || ev.pointerId !== this._drag.id) return;
    this._drag = null;
    this._stage.classList.remove("dragging");
  }

  _startAuto() {
    const seconds = Number(this._config && this._config.auto_rotate);
    if (!this._ready || this._touched || this._timer || !seconds || !this.isConnected) return;
    this._timer = setInterval(() => this._show(this._frame + 1), (seconds * 1000) / this._config.frames);
  }

  _stopAuto() {
    clearInterval(this._timer);
    this._timer = null;
  }
}

customElements.define("car-report-card", CarReportCard);
customElements.define("car-report-spin-card", CarReportSpinCard);
window.customCards = window.customCards || [];
window.customCards.push(
  {
    type: "car-report-card",
    name: "Car Report",
    description: "Fuel or charging, service history, documents and expiry for one car.",
  },
  {
    type: "car-report-spin-card",
    name: "Car Report 360° view",
    description: "Turn a car round by dragging, from numbered photos such as a configurator's.",
  },
);
