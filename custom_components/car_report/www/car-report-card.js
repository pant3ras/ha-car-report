/* Car Report dashboard card. Plain JS custom element, no build step.
 *
 * Lovelace config:
 *   type: custom:car-report-card
 *   entry_id: <optional, the car's entry id; if omitted a car picker is shown>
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
      .map(([value, label]) => `<option value="${esc(value)}">${esc(label)}</option>`)
      .join("");
    return `<label>${esc(f.label)}<select name="${esc(f.name)}">${opts}</select></label>`;
  }
  const attrs = [
    f.required ? "required" : "",
    f.type === "number" ? 'step="any"' : "",
    f.min !== undefined ? `min="${f.min}"` : "",
    f.value !== undefined ? `value="${esc(f.value)}"` : "",
    f.placeholder ? `placeholder="${esc(f.placeholder)}"` : "",
  ].join(" ");
  return `<label>${esc(f.label)}<input type="${f.type}" name="${esc(f.name)}" ${attrs}></label>`;
}

function formHtml(service, fields, submitLabel = "Save") {
  return `<form class="form" data-service="${esc(service)}">${fields.map(fieldHtml).join("")}` +
    `<button type="submit" class="primary">${esc(submitLabel)}</button></form>`;
}

function tableHtml(log, columns, items) {
  if (!items.length) return `<p class="muted">Nothing recorded yet.</p>`;
  const head = columns.map((c) => `<th>${esc(c.h)}</th>`).join("") + "<th></th>";
  const rows = items
    .map((item) => {
      const cells = columns.map((c) => `<td>${c.f(item)}</td>`).join("");
      return `<tr>${cells}<td><button class="danger" data-log="${esc(log)}" data-remove="${esc(item.id)}" title="Delete">✕</button></td></tr>`;
    })
    .join("");
  return `<div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
}

class CarReportCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._entryId = this._config.entry_id || null;
    this._tab = "overview";
    this._cars = null;
    this._loadingCars = false;
    this._data = null;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._root) this._init();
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
      this._load();
    });
    root.getElementById("refresh").addEventListener("click", () => this._load());
    root.getElementById("tabs").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-tab]");
      if (!btn) return;
      this._tab = btn.dataset.tab;
      this._render();
    });
    root.getElementById("content").addEventListener("submit", (e) => this._onSubmit(e));
    root.getElementById("content").addEventListener("click", (e) => this._onRemove(e));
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
    return Array.prototype.some.call(this._root.querySelectorAll("form input, form select"), isDirty);
  }

  _tabs() {
    const v = this._data.config.vehicle_type;
    const tabs = [["overview", "Overview"]];
    if (v === "fuel" || v === "phev") tabs.push(["fuel", "Fuel"]);
    if (v === "electric" || v === "phev") tabs.push(["charge", "Charging"]);
    tabs.push(["service", "Service"], ["documents", "Documents"]);
    return tabs;
  }

  _render() {
    if (!this._data) return;
    const tabs = this._tabs();
    if (!tabs.some(([key]) => key === this._tab)) this._tab = "overview";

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
        s.next_service_date || (s.next_service_km !== null ? `at ${num(s.next_service_km, 0)} ${this._unit}` : "—")
      )
    );

    const docTiles = Object.entries(s.documents).map(([key, d]) => {
      const label = DOC_LABELS[key] || key;
      if (!d.expiry) return tile(label, "not recorded", false);
      const value = `${d.expiry} · ${d.days_left} d`;
      return tile(label, value, d.expiring);
    });

    const odometerForm = formHtml("add_odometer", [
      field("odometer", `Odometer (${this._unit})`, "number", { required: true, min: 0 }),
      field("date", "Date", "date", { value: localToday() }),
      field("notes", "Notes", "text"),
    ], "Add reading");

    const odometerTable = tableHtml(
      "odometer",
      [
        { h: "Date", f: (i) => esc(i.date) },
        { h: `Odometer (${this._unit})`, f: (i) => num(i.odometer, 0) },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      this._data.logs.odometer
    );

    return `<h2>${esc(cfg.name)}</h2>
      <p class="muted entry-id">entry_id <code>${esc(this._data.entry_id)}</code> · for car_report actions in scripts and automations</p>
      <div class="tiles">${tiles.join("")}</div>
      <div class="tiles">${docTiles.join("")}</div>
      ${odometerForm}${odometerTable}`;
  }

  _fuel() {
    const cfg = this._data.config;
    const form = formHtml("add_fuel", [
      field("date", "Date", "date", { value: localToday() }),
      field("odometer", `Odometer (${this._unit})`, "number", { required: true, min: 0 }),
      field("liters", "Litres", "number", { required: true, min: 0 }),
      field("cost", `Total cost (${this._currency})`, "number", { required: true, min: 0 }),
      { name: "full_tank", label: "Full tank", type: "checkbox", checked: true },
      field("notes", "Notes", "text"),
    ]);
    const table = tableHtml(
      "fuel",
      [
        { h: "Date", f: (i) => esc(i.date) },
        { h: `Odometer (${this._unit})`, f: (i) => num(i.odometer, 0) },
        { h: "Litres", f: (i) => num(i.quantity, 2) },
        { h: `Cost (${this._currency})`, f: (i) => num(i.cost, 2) },
        { h: `${this._currency}/L`, f: (i) => (i.quantity > 0 ? num(i.cost / i.quantity, 3) : "—") },
        { h: "Full", f: (i) => (i.full ? "✓" : "—") },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      this._data.logs.fuel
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
    const form = formHtml("add_charge", [
      field("date", "Date", "date", { value: localToday() }),
      field("odometer", `Odometer (${this._unit})`, "number", { required: true, min: 0 }),
      field("kwh", "kWh added", "number", { required: true, min: 0 }),
      field("cost", `Total cost (${this._currency})`, "number", { required: true, min: 0 }),
      field("notes", "Notes", "text"),
    ]);
    const table = tableHtml(
      "charge",
      [
        { h: "Date", f: (i) => esc(i.date) },
        { h: `Odometer (${this._unit})`, f: (i) => num(i.odometer, 0) },
        { h: "kWh", f: (i) => num(i.quantity, 2) },
        { h: `Cost (${this._currency})`, f: (i) => num(i.cost, 2) },
        { h: `${this._currency}/kWh`, f: (i) => (i.quantity > 0 ? num(i.cost / i.quantity, 3) : "—") },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      this._data.logs.charge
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
    const form = formHtml("add_service", [
      field("date", "Date", "date", { value: localToday() }),
      field("description", "Description", "text", { required: true }),
      { name: "category", label: "Category", type: "select", options: CATEGORY_LABELS },
      field("odometer", `Odometer (${this._unit})`, "number", { min: 0 }),
      field("cost", `Cost (${this._currency})`, "number", { min: 0 }),
      field("next_due_date", "Next due date", "date"),
      field("next_due_odometer", `Next due at (${this._unit})`, "number", { min: 0 }),
      field("notes", "Notes", "text"),
    ]);
    const table = tableHtml(
      "service",
      [
        { h: "Date", f: (i) => esc(i.date) },
        { h: "Category", f: (i) => esc(i.category) },
        { h: "Description", f: (i) => esc(i.description) },
        { h: `Odometer (${this._unit})`, f: (i) => (i.odometer == null ? "—" : num(i.odometer, 0)) },
        { h: `Cost (${this._currency})`, f: (i) => num(i.cost, 2) },
        { h: "Next due", f: (i) => esc([i.next_due_date, i.next_due_odometer != null ? num(i.next_due_odometer, 0) + " " + this._unit : null].filter(Boolean).join(" / ") || "—") },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      this._data.logs.service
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
      return tile(label, `expires ${d.expiry}`, d.expiring, `${d.days_left} days left`);
    });
    const form = formHtml("add_document", [
      { name: "doc_type", label: "Document", type: "select", options: DOC_OPTIONS },
      field("start_date", "Start date", "date"),
      field("expiry_date", "Expiry date", "date", { required: true }),
      field("cost", `Cost (${this._currency})`, "number", { min: 0 }),
      field("provider", "Provider", "text"),
      field("policy_number", "Policy / reference no.", "text"),
      field("notes", "Notes", "text"),
    ], "Add document");
    const table = tableHtml(
      "documents",
      [
        { h: "Document", f: (i) => esc(DOC_LABELS[i.doc_type] || i.doc_type) },
        { h: "Start", f: (i) => esc(i.start_date || "—") },
        { h: "Expires", f: (i) => esc(i.expiry) },
        { h: "Days left", f: (i) => num(daysBetween(i.expiry, today), 0) },
        { h: "Cost", f: (i) => num(i.cost, 2) },
        { h: "Provider", f: (i) => esc(i.provider || "") },
        { h: "Policy", f: (i) => esc(i.policy_number || "") },
        { h: "Notes", f: (i) => esc(i.notes || "") },
      ],
      this._data.logs.documents
    );
    return `<h2>Documents · ${esc(this._data.config.name)}</h2>
      <div class="tiles">${cards.join("")}</div>
      ${form}${table}`;
  }

  async _onSubmit(e) {
    const form = e.target;
    if (!form.dataset || !form.dataset.service) return;
    e.preventDefault();
    const data = { entry_id: this._entryId };
    // Not `form.elements`: Home Assistant's frontend loads an ElementInternals polyfill that
    // replaces it with a collection whose iterator throws "Method not implemented".
    for (const el of form.querySelectorAll("input, select, textarea")) {
      if (!el.name) continue;
      if (el.type === "checkbox") {
        data[el.name] = el.checked;
      } else if (el.value === "") {
        continue;
      } else if (el.type === "number") {
        data[el.name] = Number(el.value);
      } else {
        data[el.name] = el.value;
      }
    }
    try {
      await this._hass.callService("car_report", form.dataset.service, data);
      this._setStatus("Saved.", false);
      await this._load();
    } catch (err) {
      this._setStatus(errMessage(err), true);
    }
  }

  async _onRemove(e) {
    const btn = e.target.closest("button[data-remove]");
    if (!btn) return;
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

customElements.define("car-report-card", CarReportCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "car-report-card",
  name: "Car Report",
  description: "Fuel or charging, service history, documents and expiry for one car.",
});
