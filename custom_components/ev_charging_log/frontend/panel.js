/** Dashboard page of the EV Charging Log integration. */

const DOMAIN = "ev_charging_log";
const NO_DATA = "–";
const RETRY_MS = 10000;

const FLAGS = {
  missing_external: "Missing external charge?",
  low_usage: "Very low use, missing charge?",
  start_uncertain: "Start uncertain",
  end_uncertain: "End uncertain",
  large_gap: "Solar split partly guessed",
  counter_reset: "Energy counter was reset",
};
// Same value as CHARGING_THRESHOLD_W in core/split.py.
const CHARGING_W = 100;
// Used until the log has a charge to tell the usual power.
const ASSUMED_W = 3700;
// Top of the CO2 scale in g/kWh until the grid has a history.
const ASSUMED_HIGH = 1000;
// Colours of the CO2 scale, from 0 to its top.
const SCALE = [[46, 158, 79], [224, 161, 0], [204, 65, 42]];
const WORDS = ["Clean", "Medium", "Dirty"];
// Length of the stretch named as the usual lowest hours.
const BEST_HOURS = 3;
// Longest charge that is planned with the solar forecast.
const MAX_HOURS = 12;
const HOUR_MS = 3600e3;
const MINUTE_MS = 60e3;
// Gap to the solar forecast that is worth a remark: in W, and as a ratio.
const FAR_W = 1000;
const FAR_RATIO = 1.5;
const BODY = "M22 126 L20 98 Q21 87 36 84 L74 78 L101 47 Q106 41 116 41 L200 41 Q211 41 217 49 L235 77 Q248 81 249 94 L249 126 Z";
const BODY_LEFT = 20;
const BODY_WIDTH = 229;
const DISMISSIBLE = ["missing_external", "low_usage"];
const FIELD_NAMES = { km: "km", start_pct: "start %", end_pct: "end %" };

/** Form fields: label, kind of value, and where they may be edited. */
const FIELDS = {
  start: { label: "Date and time", type: "time", external: true },
  km: { label: "km", type: "km" },
  start_pct: { label: "Start %", type: "percent" },
  end_pct: { label: "End %", type: "percent" },
  energy_kwh: { label: "Energy (kWh)", type: "number", external: true, estimate: "energy_kwh" },
  co2_intensity: { label: "CO2 intensity (g/kWh)", type: "number", external: true, estimate: "co2_g" },
  cost_eur: { label: "Cost (€)", type: "number" },
  notes: { label: "Notes", type: "text" },
  trip_kwh_per_100km: { label: "Consumption shown by the car (kWh/100 km)", type: "number", trip: true },
  trip_km: { label: "Over how many km", type: "number", trip: true },
  trip_pct_used: { label: "Battery % used over them", type: "percent", trip: true },
};

const STYLE = `
:host {
  --solar: #f2a600; --grid: #257de0; --accent: #6a4ce2;
  --surface: var(--card-background-color, #fff);
  --ink: var(--primary-text-color, #212121);
  --ink-2: var(--secondary-text-color, #5f6368);
  --line: var(--divider-color, #e0e0e0);
  display: block; min-height: 100vh; container-type: inline-size;
  background: var(--primary-background-color, #fafafa); color: var(--ink);
  font-size: 14px; line-height: 1.45;
}
:host([dark]) { --solar: #d28e05; --grid: #338ced; --accent: #9887ef; }
* { box-sizing: border-box; }
header {
  display: flex; align-items: center; gap: 8px; min-height: 56px; padding: 4px 16px;
  background: var(--app-header-background-color, var(--primary-color)); color: var(--app-header-text-color, #fff);
}
h1 { font-size: 20px; font-weight: 400; margin: 0 auto 0 0; }
h2 { font-size: 16px; font-weight: 500; margin: 0 0 8px; }
button, input, textarea { font: inherit; color: inherit; }
button {
  min-height: 36px; padding: 6px 14px; border: 1px solid var(--line); border-radius: 18px;
  background: transparent; cursor: pointer;
}
header button { border-color: currentColor; }
button:hover:not(:disabled) { background: color-mix(in srgb, currentColor 10%, transparent); }
button:disabled { opacity: .4; cursor: default; }
button.main, button[aria-pressed="true"] {
  background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff);
}
button.danger { color: var(--error-color); border-color: currentColor; }
button.icon { min-width: 40px; padding: 6px; font-size: 18px; line-height: 1; }
button.menu { border: 0; }
:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
header :focus-visible { outline-color: currentColor; }
main { max-width: 1200px; margin: 0 auto; padding: 16px; display: grid; gap: 16px; }
main > *, .charts > * { min-width: 0; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 16px; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
.now strong { font-size: 18px; font-weight: 500; }
.present { display: grid; grid-template-columns: minmax(200px, 300px) 1fr; gap: 8px 32px; align-items: center; margin: 8px 0 16px; }
.rating .value { font-size: 24px; font-weight: 600; }
.rating .unit { font-size: 14px; font-weight: 400; color: var(--ink-2); }
.scale { position: relative; height: 10px; margin: 8px 0 4px; border-radius: 5px; }
.scale i {
  position: absolute; top: -4px; width: 6px; height: 18px; margin-left: -3px; border-radius: 3px;
  background: var(--ink); border: 1px solid var(--surface);
}
.ends { display: flex; justify-content: space-between; gap: 8px; font-size: 12px; }
.battery { margin: 12px 0 0; }
.price-now { font-size: 18px; font-weight: 500; }
.powers { margin-top: 8px; max-width: 480px; }
.powers[hidden], .note[hidden] { display: none; }
.powers th, .powers td { padding: 4px 8px 4px 0; }
.hours h3 { font-size: 14px; font-weight: 500; margin: 0 0 4px; }
.hours h3 { margin-right: auto; }
.hours .row { margin-bottom: 4px; }
.hours .powers { max-width: 640px; }
.hours p { margin: 4px 0 0; }
.hours .note { margin: 0 0 8px; padding-left: 8px; border-left: 3px solid var(--solar); }
.car path, .car rect, .car circle { transition: fill .6s, opacity .6s; }
.car .body { fill: var(--car); }
.car .empty { opacity: .28; }
.car .glass { fill: var(--surface); opacity: .85; }
.car .gap { fill: var(--surface); }
.car .seam { fill: none; stroke: var(--surface); stroke-width: 2; opacity: .6; }
.car .tyre { fill: #444; }
.car .hub { fill: #b3b3b3; }
.car .post { fill: var(--ink-2); opacity: .35; }
.car .cable { fill: none; stroke: var(--ink-2); stroke-width: 3; stroke-linecap: round; visibility: hidden; }
.car .flow { stroke: var(--car); stroke-dasharray: 5 9; }
.car.connected .post { opacity: 1; }
.car.connected .cable:not(.flow), .car.charging .flow { visibility: visible; }
.car.charging .flow { animation: flow 1s linear infinite; }
@keyframes flow { to { stroke-dashoffset: -14; } }
@media (prefers-reduced-motion: reduce) { .car * { animation: none !important; transition: none !important; } }
.log .car { display: inline-block; width: 30px; margin-right: 6px; vertical-align: -2px; }
.missing { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--line); }
.muted { color: var(--ink-2); }
.views { display: flex; gap: 8px; }
.period { display: flex; align-items: center; gap: 8px; margin-left: auto; }
.period span { min-width: 9em; text-align: center; font-weight: 500; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 16px; }
.tile .value { font-size: 28px; font-weight: 600; line-height: 1.3; }
.tile .unit { font-size: 14px; font-weight: 400; color: var(--ink-2); }
.remarks { margin: 0; padding-left: 20px; }
.charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(320px, 100%), 1fr)); gap: 16px; }
.wide { grid-column: 1 / -1; }
.legend { display: flex; gap: 16px; color: var(--ink-2); margin-bottom: 4px; }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; }
.chart { position: relative; }
svg { display: block; width: 100%; overflow: visible; }
svg text { fill: var(--ink-2); font-size: 12px; font-variant-numeric: tabular-nums; }
svg .rule { stroke: var(--line); stroke-width: 1; }
svg .divider { stroke: var(--ink-2); stroke-width: 1; stroke-dasharray: 3 3; }
[data-best] { fill: color-mix(in srgb, var(--accent) 18%, transparent); }
[data-hit] { fill: transparent; outline: none; }
[data-hit]:hover, [data-hit]:focus-visible { fill: color-mix(in srgb, var(--ink) 8%, transparent); }
.tooltip {
  position: absolute; z-index: 1; pointer-events: none; padding: 8px 10px; border-radius: 8px; white-space: nowrap;
  background: var(--surface); border: 1px solid var(--line); box-shadow: 0 2px 8px rgb(0 0 0 / .2);
}
.tooltip[hidden] { display: none; }
.tooltip b { font-weight: 600; }
details summary { cursor: pointer; color: var(--ink-2); margin-top: 12px; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th { text-align: left; font-weight: 500; color: var(--ink-2); }
th, td { padding: 8px 8px 8px 0; border-bottom: 1px solid var(--line); vertical-align: top; }
.num { text-align: right; }
td.num { white-space: nowrap; }
.scroll { overflow-x: auto; }
.chip {
  display: inline-block; margin: 0 4px 4px 0; padding: 1px 8px; border: 1px solid var(--line);
  border-radius: 10px; font-size: 12px; white-space: nowrap;
}
.chip.warn::before { content: "⚠ "; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.actions button { min-height: 30px; padding: 3px 10px; }
.notes { overflow-wrap: anywhere; }
.error { border-color: var(--error-color); }
dialog {
  width: min(480px, calc(100vw - 24px)); max-height: calc(100vh - 24px); overflow: auto; padding: 20px;
  border: 1px solid var(--line); border-radius: 16px; background: var(--surface); color: var(--ink);
}
dialog::backdrop { background: rgb(0 0 0 / .5); }
label { display: block; margin-top: 12px; }
label > span { display: block; color: var(--ink-2); margin-bottom: 2px; }
input, textarea {
  width: 100%; min-height: 40px; padding: 8px 10px; border: 1px solid var(--ink-2); border-radius: 8px;
  background: var(--surface);
}
.pair { display: grid; grid-template-columns: 1fr 1fr; gap: 0 12px; }
.price { display: grid; grid-template-columns: 1.4fr 1fr 1fr auto; gap: 8px; align-items: end; }
.problems { margin-top: 12px; color: var(--error-color); }
.buttons { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; }
.buttons .push { margin-left: auto; }
@container (max-width: 760px) {
  header { flex-wrap: wrap; padding: 8px 12px; }
  main { padding: 12px; gap: 12px; }
  .present { grid-template-columns: minmax(0, 300px); }
  .period { margin-left: 0; width: 100%; justify-content: space-between; }
  .tiles { grid-template-columns: 1fr 1fr; gap: 12px; }
  .tile { padding: 12px; }
  .tile .value { font-size: 24px; }
  .log thead { position: absolute; clip-path: inset(50%); width: 1px; height: 1px; overflow: hidden; }
  .log, .log tbody { display: block; }
  .log tr { display: grid; grid-template-columns: 1fr 1fr; gap: 4px 16px; padding: 12px 0; border-bottom: 1px solid var(--line); }
  .log td { display: flex; justify-content: space-between; gap: 8px; padding: 0; border: 0; text-align: right; }
  .log td::before { content: attr(data-label); color: var(--ink-2); }
  .log td.full { grid-column: 1 / -1; display: block; text-align: left; }
  .log td.full::before { content: none; }
  .log td:empty { display: none; }
}
`;

/** Build an element. Strings become text nodes, never markup. */
function h(tag, attributes = {}, ...children) {
  const svg = ["svg", "rect", "line", "path", "circle", "g", "text", "clipPath"].includes(tag);
  const element = svg
    ? document.createElementNS("http://www.w3.org/2000/svg", tag)
    : document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else element.setAttribute(name, value === true ? "" : value);
  }
  element.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return element;
}

/** Read a typed number with a comma or point. Returns NaN if it is not one. */
function parseNumber(text, type) {
  const clean = text.trim().replace(/\s|%$|km$/gi, "");
  let plain = clean.replace(",", ".");
  if (type === "km") {
    // A km reading has no decimals, so points and commas separate thousands.
    if (!/^(\d+|\d{1,3}([.,]\d{3})+)$/.test(clean)) return NaN;
    plain = clean.replace(/[.,]/g, "");
  }
  return /^\d+(\.\d+)?$/.test(plain) ? Number(plain) : NaN;
}

/** Return about four round axis steps that cover a range. */
function ticks(low, high) {
  const raw = (high - low) / 4 || 1;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw);
  const result = [];
  for (let v = Math.floor(low / step) * step; v < high + step * 0.999; v += step) result.push(v);
  return result;
}

/** Return the power taken from the grid. Must match grid_power() in core/split.py. */
function gridPower(policy, car, grid, solar) {
  const imported = Math.max(0, grid);
  const sun = Math.max(0, solar);
  if (policy === "car_first") return car - Math.min(car, sun);
  if (policy === "proportional") return imported + sun ? (car * imported) / (imported + sun) : car;
  return Math.min(car, imported);
}

/** Return the colour of a CO2 intensity on the scale from 0 to high. */
function scaleColor(value, high) {
  const at = Math.max(0, Math.min(1, value / high)) * (SCALE.length - 1);
  const low = Math.min(Math.floor(at), SCALE.length - 2);
  const mix = SCALE[low].map((c, i) => Math.round(c + (SCALE[low + 1][i] - c) * (at - low)));
  return `rgb(${mix.join(", ")})`;
}

/** Return the first hour of the lowest stretch of the day. */
function lowestStretch(hours) {
  const sum = (from) => Array.from({ length: BEST_HOURS }, (_, i) => hours[(from + i) % 24]).reduce((a, b) => a + b);
  return hours.reduce((best, _, i) => (sum(i) < sum(best) ? i : best), 0);
}

/** Return the average of a stretch, or null if a value is not known. */
function average(values) {
  return values.includes(null) ? null : values.reduce((a, b) => a + b, 0) / values.length;
}

class EvChargingPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._view = "month";
    this._anchor = null;
    this._data = null;
    this._error = null;
    this._request = 0;
    this._content = h("div", {}, h("main", {}, h("p", { class: "loading" }, "Loading…")));
    this.shadowRoot.append(h("style", {}, STYLE), this._content);
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this.toggleAttribute("dark", Boolean(hass.themes?.darkMode));
    if (first) this._start();
    else this._updateNow();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._data) this._render();
  }

  connectedCallback() {
    this._width = 0;
    this._observer = new ResizeObserver(([entry]) => {
      if (Math.abs(entry.contentRect.width - this._width) < 1) return;
      this._width = entry.contentRect.width;
      this._drawCharts();
    });
    this._observer.observe(this);
    this._start();
  }

  disconnectedCallback() {
    this._observer.disconnect();
    clearTimeout(this._retry);
    this._connection?.removeEventListener("ready", this._reconnected);
    this._connection = null;
    this._attempt = null;
    this._unsubscribe();
  }

  _unsubscribe() {
    const stop = this._stop;
    this._stop = null;
    // Fails when the connection it belonged to is gone, which ends it as well.
    Promise.resolve(stop?.()).catch(() => {});
  }

  _start() {
    if (!this._hass || !this.isConnected || this._connection) return;
    this._connection = this._hass.connection;
    this._reconnected = () => {
      this._stop = null;
      this._subscribe();
      this._load();
    };
    this._connection.addEventListener("ready", this._reconnected);
    this._subscribe();
    this._load();
  }

  /**
   * Hear about changes of the log. The connection could repeat this by itself
   * after Home Assistant restarts, but gives up if the integration is not yet
   * running at that moment.
   */
  async _subscribe(again = false) {
    clearTimeout(this._retry);
    const attempt = (this._attempt = {});
    try {
      const stop = await this._connection.subscribeMessage(
        () => this._load(),
        { type: `${DOMAIN}/subscribe` },
        { resubscribe: false },
      );
      if (attempt !== this._attempt) {
        Promise.resolve(stop()).catch(() => {});
        return;
      }
      this._stop = stop;
      if (again) this._load();
    } catch {
      if (attempt === this._attempt) {
        this._retry = setTimeout(() => this._subscribe(true), RETRY_MS);
      }
    }
  }

  _call(command, data = {}) {
    return this._hass.callWS({ type: `${DOMAIN}/${command}`, ...data });
  }

  /** Read the averages of the last minutes again. */
  async _loadRecent() {
    this._minute = Math.floor(Date.now() / MINUTE_MS);
    try {
      const recent = await this._call("recent");
      this._data.supply.recent = recent;
    } catch {
      // The next minute brings another try.
      return;
    }
    this._updateNow();
  }

  async _load() {
    const request = ++this._request;
    this._hour = Math.floor(Date.now() / HOUR_MS);
    this._minute = Math.floor(Date.now() / MINUTE_MS);
    const query = { view: this._view };
    if (this._anchor) query.anchor = this._anchor;
    try {
      const data = await this._call("overview", query);
      // A slow answer must not replace a newer one.
      if (request !== this._request) return;
      this._data = data;
      this._error = null;
    } catch (error) {
      if (request !== this._request) return;
      this._error = error?.message || "Home Assistant did not answer";
    }
    this._render();
  }

  // Formatting

  get _language() {
    return this._hass.locale?.language || this._hass.language || "en";
  }

  _number(value, digits = 0) {
    if (value === null || value === undefined) return NO_DATA;
    return new Intl.NumberFormat(this._language, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
  }

  _percent(share) {
    return share === null || share === undefined ? NO_DATA : `${this._number(share * 100)}%`;
  }

  _time(iso, options) {
    return new Intl.DateTimeFormat(this._language, {
      timeZone: this._hass.config?.time_zone,
      ...options,
    }).format(new Date(iso));
  }

  _dateTime(iso) {
    return this._time(iso, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  }

  /** Name a period given as YYYY, YYYY-MM or YYYY-MM-DD. */
  _label(text, style) {
    const [year, month, day] = text.split("-");
    if (!month) return year;
    const options = { timeZone: "UTC", month: style === "long" ? "long" : "short" };
    if (day) options.day = "numeric";
    if (style === "long") options.year = "numeric";
    return new Intl.DateTimeFormat(this._language, options).format(
      new Date(Date.UTC(year, month - 1, day || 1)),
    );
  }

  _periodName(anchor) {
    return this._view === "year" ? anchor.slice(0, 4) : this._label(anchor.slice(0, 7), "long");
  }

  /** Time in Home Assistant's zone, as a date-time input wants it. */
  _inputTime(iso) {
    const options = { timeZone: this._hass.config?.time_zone, dateStyle: "short", timeStyle: "short" };
    return new Intl.DateTimeFormat("sv-SE", options).format(new Date(iso)).replace(" ", "T");
  }

  // Page

  _render() {
    const focus = this.shadowRoot.activeElement?.dataset?.key;
    const data = this._data;
    const main = h("main");
    if (this._error) {
      main.append(
        h("div", { class: "card error row", role: "alert" },
          this._error,
          h("button", { onclick: () => this._load() }, "Try again")),
      );
    }
    this._charts = [];
    if (data) {
      main.append(
        this._nowCard(data),
        this._switch(data),
        this._tiles(data),
        ...this._remarks(data.period, data.price_problem),
        this._chartCards(data),
        this._log(data),
      );
    }
    this._content.replaceChildren(this._header(), main);
    this._updateNow();
    this._drawCharts();
    if (focus) this.shadowRoot.querySelector(`[data-key="${focus}"]`)?.focus();
  }

  _header() {
    const menu = () =>
      this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true }));
    return h("header", {},
      this._narrow && h("button", { class: "icon menu", "aria-label": "Open menu", onclick: menu }, "☰"),
      h("h1", {}, "EV charging"),
      h("button", { "data-key": "prices", onclick: () => this._pricesDialog() }, "Prices"),
      h("button", { "data-key": "csv", onclick: () => this._export() }, "Export CSV"),
      h("button", { "data-key": "external", onclick: () => this._recordDialog(null) }, "+ External charge"),
    );
  }

  _nowCard(data) {
    const { now, missing } = data;
    this._nowText = h("strong");
    this._note = null;
    const details = [];
    if (now.id) {
      details.push(`${this._number(now.energy_kwh, 1)} kWh`);
      if (now.solar_share !== null) details.push(`solar ${this._percent(now.solar_share)}`);
      details.push(`since ${this._dateTime(now.since)}`);
    }
    return h("section", { class: "card now", "aria-label": "Now" },
      h("div", { class: "row" }, this._nowText, details.map((d) => h("span", {}, d))),
      this._present(data),
      this._forecast(data.supply) || this._hours(data.supply),
      missing.slice(0, 5).map((m) =>
        h("div", { class: "row missing" },
          h("span", {}, `Missing for ${this._dateTime(m.start)}: ${m.fields.map((f) => FIELD_NAMES[f]).join(", ")}`),
          h("button", { class: "main", onclick: () => this._fillIn(m) }, "Fill in"))),
      missing.length > 5 && h("p", { class: "muted" }, `and ${missing.length - 5} more`),
    );
  }

  /** The car with the CO2 of its electricity. _updateNow fills in the values. */
  _present({ now, supply }) {
    const fill = h("rect", { x: BODY_LEFT, y: 0, height: 170 });
    const level = now.battery?.percent ?? 100;
    fill.setAttribute("width", (BODY_WIDTH * level) / 100);
    this._car = h("svg", { class: "car", viewBox: "0 36 320 114", role: "img" },
      h("clipPath", { id: "level" }, fill),
      h("line", { class: "rule", x1: 8, y1: 146, x2: 312, y2: 146 }),
      h("rect", { class: "post", x: 282, y: 66, width: 22, height: 80, rx: 4 }),
      ["cable", "cable flow"].map((name) =>
        h("path", { class: name, d: "M282 100 C262 138 262 84 245 84" })),
      h("path", { class: "body empty", d: BODY }),
      h("path", { class: "body", d: BODY, "clip-path": "url(#level)" }),
      h("path", { class: "glass", d: "M88 77 L109 52 Q111 50 115 50 L145 50 L145 77 Z M153 77 L153 50 L196 50 Q203 50 207 56 L219 77 Z" }),
      h("path", { class: "seam", d: "M149 80 L149 124 M158 88 L170 88" }),
      h("path", { class: "gap", d: "M36 128 a26 26 0 0 1 52 0 Z M182 128 a26 26 0 0 1 52 0 Z" }),
      [62, 208].flatMap((cx) => [
        h("circle", { class: "tyre", cx, cy: 126, r: 20 }), h("circle", { class: "hub", cx, cy: 126, r: 9 })]));
    this._ratingTitle = h("div", { class: "muted" });
    this._ratingValue = h("span", { class: "value" });
    this._ratingUnit = h("span", { class: "unit" }, " g CO2/kWh ");
    this._ratingWord = h("span", { class: "chip" });
    this._price = h("span", { class: "price-now" });
    this._powerTable = this._powers(supply);
    this._marker = h("i");
    const colors = SCALE.map((c) => `rgb(${c.join(", ")})`).join(", ");
    const top = !supply.high
      ? `${this._number(ASSUMED_HIGH)}`
      : `${this._number(supply.high)}, highest of the grid in the last 30 days`;
    return h("div", { class: "present" }, this._car,
      h("div", { class: "rating" }, this._ratingTitle,
        h("div", { class: "row" },
          h("span", {}, this._ratingValue, this._ratingUnit, this._ratingWord), this._price),
        h("div", { class: "scale", "aria-hidden": "true", style: `background: linear-gradient(to right, ${colors})` }, this._marker),
        h("div", { class: "ends muted" }, h("span", {}, "0"), h("span", {}, top)),
        this._powerTable, this._batteryLine(now.battery)));
  }

  _batteryLine(battery) {
    if (!battery) return null;
    let text = `About ${this._number(battery.added)} battery points added, estimated. Enter the start % to see the level.`;
    if (battery.typed) text = `Battery ${this._number(battery.percent)}%`;
    else if (battery.percent !== null) {
      const basis = battery.learned ? "your earlier charges" : "the battery capacity and 10% losses";
      text = `Battery about ${this._number(battery.percent)}%, estimated from ${basis}`;
    }
    return h("p", { class: "battery" }, text);
  }

  /** Usual CO2 intensity of the grid by hour of the day. */
  _hours({ hours, high }) {
    if (!hours) return null;
    const clock = (hour) => `${String(hour % 24).padStart(2, "0")}:00`;
    const best = lowestStretch(hours);
    const box = h("div", { class: "chart", "data-chart": "hours" });
    const bars = hours.map((value, hour) => ({ value, hour }));
    this._charts.push(() => this._barChart(box, {
      bars, digits: 0, height: 120, label: (b) => clock(b.hour),
      series: [["value", (b) => scaleColor(b.value, high || ASSUMED_HIGH)]],
      tooltip: (b) => [[`${this._number(b.value)} g CO2/kWh`, ""]],
    }));
    return h("div", { class: "hours" },
      h("h3", {}, "Usual CO2 of the grid by hour (g/kWh)"), box,
      h("p", { class: "muted" }, `Usually lowest from ${clock(best)} to ${clock(best + BEST_HOURS)}. Average of the last 30 days, not a forecast.`));
  }

  /**
   * Price or CO2 of charging in each hour of the solar forecast, and the best
   * time to start. Returns null if there is no forecast to use.
   */
  _forecast({ forecast, hours, high, policy, typical_w, typical_kwh, powers }) {
    if (!forecast) return null;
    const power = typical_w || powers[0] || ASSUMED_W;
    const day = (iso) => this._inputTime(iso).slice(0, 10);
    const bars = forecast.map(({ start, solar_w, house_w }) => {
      const time = this._inputTime(start).slice(11, 16);
      const grid = gridPower(policy, power, house_w + power - solar_w, solar_w);
      const co2 = hours ? hours[Number(time.slice(0, 2))] : NaN;
      return { time, day: day(start) === day(forecast[0].start) ? "today" : "tomorrow", ...this._mix(grid / power, co2) };
    });
    const kinds = ["price", "co2"].filter((kind) => bars.every((b) => b[kind] !== null));
    if (!kinds.length) return null;
    const kind = kinds.includes(this._kind) ? this._kind : kinds[0];
    const length = Math.min(bars.length, typical_kwh
      ? Math.max(1, Math.min(MAX_HOURS, Math.ceil((typical_kwh * 1000) / power))) : BEST_HOURS);
    const starts = bars.slice(0, bars.length - length + 1).map((b, i) => {
      const stretch = bars.slice(i, i + length);
      return { ...b, solar: average(stretch.map((s) => s.solar)), co2: average(stretch.map((s) => s.co2)), price: average(stretch.map((s) => s.price)) };
    });
    // A later start has to be better by more than a rounding error.
    const best = starts.reduce((b, s, i) => (s[kind] < starts[b][kind] - 1e-6 ? i : b), 0);
    bars.forEach((b, i) => {
      b.best = i >= best && i < best + length;
      b.divider = i > 0 && b.day !== bars[i - 1].day && b.day;
    });

    const amount = (b) => (kind === "price" ? `${this._priceText(b.price)}/kWh` : `${this._number(b.co2)} g CO2/kWh`);
    const box = h("div", { class: "chart", "data-chart": "forecast" });
    this._charts.push(() => this._barChart(box, {
      bars, height: 140, label: (b) => b.time, title: (b) => `${b.day} ${b.time}`,
      digits: kind === "price" ? 2 : 0, least: kind === "price" ? 0.1 : 1,
      series: [[kind, kind === "price" ? "--grid" : (b) => scaleColor(b.co2, high || ASSUMED_HIGH)]],
      tooltip: (b) => [[amount(b), ""], [this._percent(b.solar), "solar"]],
    }));
    const row = (name, s) => h("tr", {}, h("td", {}, name), this._rateTexts(s).map((t) => h("td", { class: "num" }, t)));
    const choose = (k) => h("button", {
      "data-key": `forecast-${k}`, "aria-pressed": String(k === kind),
      onclick: () => { this._kind = k; this._render(); },
    }, k === "price" ? "Price" : "CO2");
    const duration = `${length} ${length === 1 ? "hour" : "hours"} at ${this._number(power / 1000, 1)} kW`;
    const inputs = ["the solar forecast", "the usual use of the house"];
    if (kinds.includes("co2")) inputs.push("the usual CO2 of the grid");
    if (kinds.includes("price")) inputs.push("the present price");
    this._note = h("p", { class: "note", hidden: true });
    return h("div", { class: "hours" },
      h("div", { class: "row" },
        h("h3", {}, kind === "price" ? "Expected price of charging by hour (€/kWh)" : "Expected CO2 of charging by hour (g/kWh)"),
        kinds.length > 1 && h("span", { class: "views" }, kinds.map(choose))),
      this._note, box,
      this._rateTable(`By the forecast, ${duration}`, best
        ? [row("Start now", starts[0]), row(`Best start: ${starts[best].day} ${starts[best].time}`, starts[best])]
        : [row("Start now, the best time", starts[0])]),
      h("p", { class: "muted" }, `The best hours are shaded. Estimate from ${inputs.slice(0, -1).join(", ")} and ${inputs.at(-1)}.`));
  }

  /** Return the live value of a sensor, or the fixed price given in its place. */
  _read({ entity, factor, eur }) {
    if (!entity) return eur ?? NaN;
    const state = this._hass.states[entity]?.state;
    return state === undefined || state === "" || factor === null ? NaN : Number(state) * factor;
  }

  /**
   * What a kWh into the car is made of: solar share, CO2 in g and price in €,
   * each null if not known. power is what the car would take, with the average
   * of the last minutes for the rest, or null for what it takes now.
   */
  _rate(power) {
    const { supply } = this._data;
    const car = power ?? (this._read(supply.car) || 0);
    const { solar_w, house_w } = supply.recent || { solar_w: NaN, house_w: NaN };
    const grid = power === null
      ? gridPower(supply.policy, car, this._read(supply.grid), this._read(supply.solar) || 0)
      : gridPower(supply.policy, car, house_w + car - solar_w, solar_w);
    return this._mix(grid / car, this._read(supply.co2));
  }

  /** Return solar share, CO2 and price for a share from a grid with this CO2. */
  _mix(grid, intensity) {
    const { prices, solar_co2 } = this._data.supply;
    // A source that gives nothing needs no reading.
    const mix = (fromGrid, fromSolar) => {
      const value = (grid && grid * fromGrid) + (grid === 1 ? 0 : (1 - grid) * fromSolar);
      return Number.isFinite(value) ? value : null;
    };
    return {
      solar: mix(0, 1),
      co2: mix(intensity, solar_co2),
      price: mix(this._read(prices.grid), this._read(prices.solar)),
    };
  }

  _priceText(price) {
    return price === null ? NO_DATA : `${this._number(price, 2)} €`;
  }

  /** Compare charging at the lowest and highest power, if started now. */
  _powers({ powers }) {
    if (!powers.length) return null;
    this._powerRows = powers.map((power) => {
      const cells = [0, 1, 2].map(() => h("td", { class: "num" }));
      return { power, cells, row: h("tr", {}, h("td", {}, `${this._number(power / 1000, 1)} kW`), cells) };
    });
    return this._rateTable("If started now at", this._powerRows.map((r) => r.row));
  }

  _rateTable(title, rows) {
    return h("table", { class: "powers" },
      h("thead", {}, h("tr", {}, h("th", {}, title),
        ["Solar", "CO2/kWh", "Price/kWh"].map((t) => h("th", { class: "num" }, t)))),
      h("tbody", {}, rows));
  }

  _rateTexts({ solar, co2, price }) {
    return [this._percent(solar), co2 === null ? NO_DATA : `${this._number(co2)} g`, this._priceText(price)];
  }

  _updatePowers(charging) {
    if (!this._powerTable) return;
    this._powerTable.hidden = charging;
    for (const { power, cells } of this._powerRows) {
      const texts = this._rateTexts(this._rate(power));
      cells.forEach((cell, i) => { cell.textContent = texts[i]; });
    }
  }

  /** Say so when the panels give far more or less than the forecast of this hour. */
  _updateNote() {
    if (!this._note) return;
    const { forecast, recent } = this._data.supply;
    const expected = forecast[0].solar_w;
    const actual = recent?.solar_w ?? expected;
    const [low, high] = [Math.min(actual, expected), Math.max(actual, expected)];
    this._note.hidden = high - low < FAR_W || high < FAR_RATIO * low;
    const [amount, reason] = actual === high ? ["more", "short sunny break"] : ["less", "passing cloud"];
    const kw = (w) => `${this._number(w / 1000, 1)} kW`;
    this._note.textContent = `Your panels give much ${amount} than forecast right now: ${kw(actual)}, not ${kw(expected)}. This may be a ${reason}.`;
  }

  _updateCar(connected, charging) {
    const high = this._data.supply.high || ASSUMED_HIGH;
    const { typical_w, powers } = this._data.supply;
    const { co2: value, price } = this._rate(charging ? null : typical_w || powers[0] || ASSUMED_W);
    const known = value !== null;
    const share = known ? Math.max(0, Math.min(1, value / high)) : 0;
    const word = WORDS[Math.min(WORDS.length - 1, Math.floor(share * WORDS.length))];
    let title = `If you ${connected ? "start charging" : "plug in"} now, by the last 15 minutes`;
    if (charging) title = "Electricity of the car right now";
    this._ratingTitle.textContent = title;
    this._ratingValue.textContent = known ? this._number(value) : "No CO2 reading";
    this._ratingUnit.hidden = this._ratingWord.hidden = this._marker.hidden = !known;
    this._ratingWord.textContent = word;
    this._price.textContent = price === null ? "Price not known" : `${this._priceText(price)}/kWh`;
    this._updatePowers(charging);
    this._updateNote();
    this._marker.style.left = `${share * 100}%`;
    this._car.style.setProperty("--car", known ? scaleColor(value, high) : "var(--ink-2)");
    this._car.classList.toggle("connected", Boolean(connected));
    this._car.classList.toggle("charging", charging);
    this._car.setAttribute("aria-label",
      `Car. ${title}: ${known ? `${this._number(value)} g CO2/kWh, ${word.toLowerCase()}` : "no CO2 reading"}`);
  }

  /** Show the live state, which changes far more often than the log. */
  _updateNow() {
    if (!this._nowText || !this._data) return;
    // The forecast and the averages move on with the hour.
    if (this._hour !== Math.floor(Date.now() / HOUR_MS)) this._load();
    else if (this._minute !== Math.floor(Date.now() / MINUTE_MS)) this._loadRecent();
    const { connected, power_entity, watts_per_unit } = this._data.now;
    const power = Number(this._hass.states[power_entity]?.state) * watts_per_unit;
    const charging = Boolean(connected) && power > CHARGING_W;
    this._updateCar(connected, charging);
    let text = "Car not plugged in";
    if (connected === null) text = "Charger not available";
    else if (charging) text = `Charging ${this._number(power / 1000, 1)} kW`;
    else if (connected) text = "Plugged in, not charging";
    if (this._nowText.textContent !== text) this._nowText.textContent = text;
  }

  _switch(data) {
    const choose = (view) => {
      this._view = view;
      this._anchor = null;
      this._load();
    };
    const step = (anchor) => {
      this._anchor = anchor;
      this._load();
    };
    const view = ([name, label]) =>
      h("button", { "aria-pressed": String(data.view === name), "data-key": name, onclick: () => choose(name) }, label);
    return h("nav", { class: "row", "aria-label": "Period" },
      h("div", { class: "views" },
        [["month", "Month"], ["year", "Year"], ["lifetime", "Lifetime"]].map(view)),
      data.view !== "lifetime" &&
        h("div", { class: "period" },
          h("button", { class: "icon", "aria-label": "Earlier", "data-key": "earlier", disabled: !data.earlier, onclick: () => step(data.earlier) }, "‹"),
          h("span", {}, this._periodName(data.anchor)),
          h("button", { class: "icon", "aria-label": "Later", "data-key": "later", disabled: !data.later, onclick: () => step(data.later) }, "›")),
    );
  }

  _tiles({ period, previous, earlier }) {
    const tile = (name, label, unit, digits, scale = 1) => {
      const value = period[name];
      const before = previous?.[name];
      let note = null;
      if (value === null) note = "Not enough data yet";
      else if (before !== null && before !== undefined) {
        const change = (value - before) * scale;
        const size = this._number(Math.abs(change), digits);
        const than = `than ${this._periodName(earlier)}`;
        note = Number(Math.abs(change).toFixed(digits)) === 0
          ? `Same as ${this._periodName(earlier)}`
          : `${change > 0 ? "▲" : "▼"} ${size}${scale === 100 ? " points" : ""} ${change > 0 ? "more" : "less"} ${than}`;
      }
      return h("div", { class: "card tile", "data-figure": name },
        h("div", { class: "muted" }, label),
        h("div", { class: "value" },
          value === null ? NO_DATA : this._number(value * scale, digits),
          value !== null && h("span", { class: "unit" }, unit)),
        note && h("div", { class: "muted" }, note));
    };
    return h("section", { class: "tiles", "aria-label": "Main figures" },
      tile("kwh_per_100km", "Consumption", " kWh/100 km", 1),
      tile("co2_per_100km", "CO2", " g/100 km", 0),
      tile("cost_per_100km", "Cost", " €/100 km", 2),
      tile("solar_share", "Solar share", "%", 0, 100),
      tile("km_driven", "Driven", " km", 0));
  }

  _remarks(p, priceProblem) {
    const lines = [];
    if (priceProblem) lines.push(`The electricity price could not be updated: ${priceProblem}. The last price is still used.`);
    if (p.energy_kwh) {
      const cost = p.cost_eur === null ? "" : `, ${this._number(p.cost_eur, 2)} €`;
      lines.push(`${this._number(p.energy_kwh, 1)} kWh charged${cost}.`);
    }
    if (p.battery_kwh_per_100km !== null) {
      const losses = p.loss_share === null ? "" : `, so charging losses are about ${this._percent(p.loss_share)}`;
      lines.push(`From the battery: about ${this._number(p.battery_kwh_per_100km, 1)} kWh/100 km${losses}. Estimate based on the battery capacity in the settings.`);
    }
    if (p.km_driven > p.km_covered) {
      lines.push(`Figures per 100 km cover ${this._number(p.km_covered)} of ${this._number(p.km_driven)} km, because of missing or doubtful entries.`);
    }
    if (p.provisional) lines.push("Consumption is provisional until the charges before it add up to 40 battery points.");
    if (p.estimated) lines.push("CO2 and cost per 100 km are partly estimated.");
    if (p.incomplete.includes("cost")) lines.push("Cost is incomplete: the cost of at least one charge is not known. Set the electricity price with Prices, or type the cost in the charge.");
    if (p.incomplete.includes("co2")) lines.push("CO2 is incomplete: the emissions of at least one charge are not known.");
    return lines.length ? [h("ul", { class: "remarks muted" }, lines.map((l) => h("li", {}, l)))] : [];
  }

  // Charts

  _chartCards({ period, view, health }) {
    const bars = period.bars;
    const label = (b) => this._label(b.label);
    const energy = {
      name: "energy", view, bars, label, digits: 0,
      series: [["grid_kwh", "--grid"], ["solar_kwh", "--solar"]],
      tooltip: (b) => [
        [`${this._number(b.solar_kwh + b.grid_kwh, 1)} kWh`, "total"],
        [`${this._number(b.solar_kwh, 1)} kWh`, "solar", "--solar"],
        [`${this._number(b.grid_kwh, 1)} kWh`, "grid", "--grid"],
      ],
    };
    const single = (name, unit, digits) => ({
      name, view, bars, label, digits: 0, series: [[name, "--accent"]],
      tooltip: (b) => [[b[name] === null ? "Not enough data" : `${this._number(b[name], digits)} ${unit}`, ""]],
    });
    const legend = h("div", { class: "legend" },
      h("span", {}, h("i", { style: "background: var(--solar)" }), "Solar"),
      h("span", {}, h("i", { style: "background: var(--grid)" }), "Grid"));
    const card = (title, chart, ...extra) => {
      const box = h("div", { class: "chart", "data-chart": chart.name, "data-view": view });
      this._charts.push(() => this._barChart(box, chart));
      return h("section", { class: "card" }, h("h2", {}, title), ...extra, box);
    };
    const filled = bars.some((b) => b.solar_kwh + b.grid_kwh > 0);
    return h("div", { class: "charts" },
      filled && card("Energy charged (kWh)", energy, legend),
      filled && card("Consumption (kWh/100 km)", single("kwh_per_100km", "kWh/100 km", 1)),
      filled && card("CO2 (g/100 km)", single("co2_per_100km", "g/100 km", 0)),
      filled && view !== "month" && this._barTable(bars),
      this._healthCard(health, view));
  }

  _barTable(bars) {
    const cell = (value, digits) => h("td", { class: "num" }, this._number(value, digits));
    return h("details", { class: "card wide" },
      h("summary", { style: "margin-top: 0" }, "Show the charts as a table"),
      h("div", { class: "scroll" },
        h("table", {},
          h("thead", {}, h("tr", {}, h("th", {}, "Period"),
            ["Solar kWh", "Grid kWh", "kWh/100 km", "g CO2/100 km"].map((t) => h("th", { class: "num" }, t)))),
          h("tbody", {}, bars.map((b) =>
            h("tr", {}, h("td", {}, this._label(b.label)), cell(b.solar_kwh, 1), cell(b.grid_kwh, 1),
              cell(b.kwh_per_100km, 1), cell(b.co2_per_100km)))))));
  }

  _healthCard(health, view) {
    const parts = [h("h2", {}, "Battery health")];
    if (health.percent === null) {
      parts.push(
        h("p", {}, `${health.qualifying} of ${health.needed} charges collected. Not enough data yet.`),
        h("p", { class: "muted" }, "Counts home charges that add at least 40 battery points and have both % values."));
    } else {
      const box = h("div", { class: "chart", "data-chart": "health", "data-view": view });
      this._charts.push(() => this._healthChart(box, health.points));
      parts.push(
        h("p", {}, h("strong", {}, `${this._number(health.percent, 1)}%`),
          ` ± ${this._number(health.band, 1)} points, compared with the first ${health.needed} qualifying charges.`),
        box,
        h("p", { class: "muted" }, health.corrected
          ? `Corrected for about ${this._number(health.overhead_kw, 2)} kW the car itself uses while charging.`
          : "Not corrected for charging speed, because the charges so far were at similar power."));
    }
    const trips = health.trip_capacities;
    if (trips.length) {
      const [when, capacity] = trips.at(-1);
      parts.push(h("p", { class: "muted" },
        `Separate check from the car's own consumption figure: about ${this._number(capacity, 1)} kWh usable (${this._time(when, { dateStyle: "medium" })}).`));
    }
    return h("section", { class: "card wide" }, parts);
  }

  _drawCharts() {
    for (const draw of this._charts || []) draw();
  }

  /** Lay out axes. Returns null while the box has no width. */
  _frame(box, low, high, height, digits) {
    const width = box.clientWidth;
    if (width < 50) return null;
    const steps = ticks(low, high);
    const labels = steps.map((s) => this._number(s, digits));
    const left = 10 + 7 * Math.max(...labels.map((l) => l.length));
    const area = { left, right: width - 4, top: 8, bottom: height - 24 };
    const [first, last] = [steps[0], steps.at(-1)];
    const y = (v) => area.bottom - ((v - first) / (last - first)) * (area.bottom - area.top);
    const svg = h("svg", { viewBox: `0 0 ${width} ${height}`, height });
    steps.forEach((s, i) => svg.append(
      h("line", { class: "rule", x1: left, x2: area.right, y1: y(s), y2: y(s) }),
      h("text", { x: left - 6, y: y(s) + 4, "text-anchor": "end" }, labels[i])));
    const tooltip = h("div", { class: "tooltip", hidden: true });
    const show = (x, title, rows) => {
      tooltip.replaceChildren(h("div", { class: "muted" }, title), ...rows.map(([value, name, color]) =>
        h("div", {}, color && h("span", { style: `color: var(${color})`, "aria-hidden": "true" }, "▬ "),
          h("b", {}, value), name && ` ${name}`)));
      tooltip.hidden = false;
      const room = width - tooltip.offsetWidth;
      tooltip.style.left = `${Math.max(0, Math.min(room, x - tooltip.offsetWidth / 2))}px`;
      tooltip.style.top = `${-tooltip.offsetHeight + 4}px`;
    };
    const hide = () => { tooltip.hidden = true; };
    box.replaceChildren(svg, tooltip);
    return { svg, area, y, show, hide };
  }

  /**
   * Stacked bars. A colour is a CSS variable or a function of the bar. Bars
   * marked as best are shaded, and a divider names what begins with a bar.
   * least is the smallest top of the axis.
   */
  _barChart(box, { bars, series, label, title = label, tooltip, digits, height = 180, least = 1 }) {
    const totals = bars.map((b) => series.reduce((sum, [name]) => sum + (b[name] || 0), 0));
    const frame = this._frame(box, 0, Math.max(...totals, least), height, digits);
    if (!frame) return;
    const { svg, area, y, show, hide } = frame;
    const slot = (area.right - area.left) / bars.length;
    const width = Math.min(24, Math.max(2, slot * 0.6));
    const every = Math.ceil(52 / slot);
    bars.forEach((b, i) => {
      const center = area.left + slot * (i + 0.5);
      let base = area.bottom;
      if (b.best) {
        svg.append(h("rect", {
          "data-best": true, x: center - slot / 2, width: slot, y: area.top, height: area.bottom - area.top,
        }));
      }
      const drawn = series.filter(([name]) => b[name] > 0);
      drawn.forEach(([name, color], n) => {
        const gap = n ? 2 : 0;
        const size = area.bottom - y(b[name]) - gap;
        if (size > 0) {
          const top = base - gap - size;
          const r = n === drawn.length - 1 ? Math.min(4, size, width / 2) : 0;
          const x = center - width / 2;
          svg.append(h("path", {
            style: `fill: ${typeof color === "function" ? color(b) : `var(${color})`}`,
            d: `M${x},${top + size}V${top + r}q0,${-r} ${r},${-r}h${width - 2 * r}q${r},0 ${r},${r}V${top + size}z`,
          }));
        }
        base -= size + gap;
      });
      if (i % every === 0) {
        svg.append(h("text", { x: center, y: area.bottom + 17, "text-anchor": "middle" }, label(b)));
      }
      if (b.divider) {
        const x = center - slot / 2;
        svg.append(
          h("line", { class: "divider", x1: x, x2: x, y1: -8, y2: area.bottom }),
          h("text", { x: x + 5, y: 1 }, b.divider));
      }
      const rows = tooltip(b);
      const reveal = () => show(center, title(b), rows);
      svg.append(h("rect", {
        "data-hit": true, x: center - slot / 2, width: slot, y: area.top, height: area.bottom - area.top,
        tabindex: 0, role: "img", "aria-label": `${title(b)}: ${rows.map(([v, n]) => `${v} ${n}`).join(", ")}`,
        onpointermove: reveal, onfocus: reveal, onpointerleave: hide, onblur: hide,
      }));
    });
  }

  _healthChart(box, points) {
    const low = Math.min(...points.map((p) => p.percent - p.band));
    const high = Math.max(...points.map((p) => p.percent + p.band));
    const frame = this._frame(box, low, high, 200, high - low < 4 ? 1 : 0);
    if (!frame) return;
    const { svg, area, y, show, hide } = frame;
    const times = points.map((p) => Date.parse(p.when));
    const span = times.at(-1) - times[0];
    const inner = [area.left + 24, area.right - 24];
    const x = (t) => (span ? inner[0] + ((t - times[0]) / span) * (inner[1] - inner[0]) : (inner[0] + inner[1]) / 2);
    const line = (value, order = points) =>
      order.map((p) => `${x(Date.parse(p.when))},${y(value(p))}`).join("L");
    svg.append(
      h("path", {
        style: "fill: var(--accent); opacity: .14",
        d: `M${line((p) => p.percent + p.band)}L${line((p) => p.percent - p.band, [...points].reverse())}z`,
      }),
      h("path", {
        style: "fill: none; stroke: var(--accent); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round",
        d: `M${line((p) => p.percent)}`,
      }));
    const monthYear = (t) => this._time(t, { month: "short", year: "numeric" });
    const last = points.length - 1;
    const end = (i, anchor, at) => {
      const km = points[i].km === null ? "" : `, ${this._number(points[i].km)} km`;
      svg.append(h("text", { x: at, y: area.bottom + 17, "text-anchor": anchor }, `${monthYear(times[i])}${km}`));
    };
    end(0, "start", area.left);
    if (monthYear(times[0]) !== monthYear(times[last])) end(last, "end", area.right);
    const rule = h("line", { class: "rule", y1: area.top, y2: area.bottom, visibility: "hidden" });
    const dot = h("circle", { r: 4, style: "fill: var(--accent); stroke: var(--surface); stroke-width: 2" });
    let chosen = last;
    const place = (i) => {
      chosen = i;
      const p = points[i];
      const px = x(times[i]);
      for (const [name, value] of [["x1", px], ["x2", px], ["visibility", "visible"]]) rule.setAttribute(name, value);
      dot.setAttribute("cx", px);
      dot.setAttribute("cy", y(p.percent));
      const rows = [[`${this._number(p.percent, 1)}%`, `± ${this._number(p.band, 1)}`]];
      if (p.km !== null) rows.push([`${this._number(p.km)} km`, ""]);
      show(px, this._time(p.when, { dateStyle: "medium" }), rows);
    };
    dot.setAttribute("cx", x(times[chosen]));
    dot.setAttribute("cy", y(points[chosen].percent));
    const nearest = (event) => {
      const at = event.clientX - svg.getBoundingClientRect().left;
      const distance = (i) => Math.abs(x(times[i]) - at);
      place(points.reduce((best, _, i) => (distance(i) < distance(best) ? i : best), 0));
    };
    const leave = () => { hide(); rule.setAttribute("visibility", "hidden"); };
    const key = (event) => {
      const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (move) place(Math.max(0, Math.min(points.length - 1, chosen + move)));
    };
    svg.append(rule, dot, h("rect", {
      "data-hit": true, style: "fill: transparent", x: area.left, width: area.right - area.left, y: area.top,
      height: area.bottom - area.top, tabindex: 0, role: "img",
      "aria-label": "Battery health over time. Use the arrow keys to read the values.",
      onpointermove: nearest, onpointerleave: leave, onfocus: () => place(chosen), onblur: leave, onkeydown: key,
    }));
  }

  // Log

  _log({ records }) {
    if (!records.length) {
      return h("section", { class: "card" }, h("h2", {}, "Charges"), h("p", { class: "muted" }, "No charges in this period."));
    }
    const columns = [["Date", ""], ["km", "num"], ["Battery", "num"], ["kWh", "num"], ["Solar", "num"],
      ["g CO2/kWh", "num"], ["Cost", "num"], ["kWh/100 km", "num"], ["Remarks", ""], ["", ""]];
    return h("section", { class: "card" }, h("h2", {}, "Charges"),
      h("div", { class: "scroll" },
        h("table", { class: "log" },
          h("thead", {}, h("tr", {}, columns.map(([name, type]) => h("th", { class: type }, name || h("span", { "aria-label": "Actions" }))))),
          h("tbody", {}, records.map((r) => this._logRow(r))))));
  }

  _logRow(r) {
    const about = (field, text) => (r.estimated.includes(field) && text !== NO_DATA ? `≈ ${text}` : text);
    const cell = (label, text) => h("td", { class: "num", "data-label": label }, h("span", {}, text));
    const percent = (v) => (v === null ? "?" : `${this._number(v)}%`);
    const flagged = r.flags.find((f) => DISMISSIBLE.includes(f));
    const chips = [
      r.open && h("span", { class: "chip" }, "In progress"),
      r.kind === "external" && h("span", { class: "chip" }, "External"),
      Object.keys(r.original).length > 0 && h("span", { class: "chip" }, "Edited"),
      r.estimated.length > 0 && h("span", { class: "chip" }, "≈ estimated"),
      r.flags.map((f) => h("span", { class: "chip warn" }, FLAGS[f] || f)),
    ].flat().filter(Boolean);
    return h("tr", { "data-record": r.id },
      h("td", { class: "full" }, h("strong", {}, this._dateTime(r.start))),
      cell("km", this._number(r.km)),
      cell("Battery", `${percent(r.start_pct)} → ${percent(r.end_pct)}`),
      cell("kWh", about("energy_kwh", this._number(r.energy_kwh, 1))),
      cell("Solar", r.energy_kwh && r.solar_kwh !== null ? this._percent(r.solar_kwh / r.energy_kwh) : NO_DATA),
      cell("g CO2/kWh", [this._smallCar(r.co2_per_kwh), about("co2_g", this._number(r.co2_per_kwh))]),
      cell("Cost", r.cost === null ? NO_DATA : `${this._number(r.cost, 2)} €`),
      cell("kWh/100 km", this._number(r.kwh_per_100km, 1)),
      h("td", { class: "full" }, chips, r.notes && h("div", { class: "notes" }, r.notes)),
      h("td", { class: "full" }, h("div", { class: "actions" },
        h("button", { "data-key": `edit-${r.id}`, onclick: () => this._recordDialog(r) }, "Edit"),
        flagged && h("button", { onclick: () => this._recordDialog(null, this._hourBefore(r)) }, "Add external charge"),
        flagged && h("button", { onclick: () => this._run(() => this._call("dismiss", { record_id: r.id, flag: flagged })) }, "Dismiss"))),
    );
  }

  /** A car in the colour of a charge, next to its CO2 value. */
  _smallCar(value) {
    if (value === null) return null;
    const color = scaleColor(value, this._data.supply.high || ASSUMED_HIGH);
    return h("svg", { class: "car", viewBox: "16 38 238 112", "aria-hidden": "true", style: `--car: ${color}` },
      h("path", { class: "body", d: BODY }),
      [62, 208].map((cx) => h("circle", { class: "tyre", cx, cy: 126, r: 22 })));
  }

  _hourBefore(r) {
    return new Date(Date.parse(r.start) - 3600e3).toISOString();
  }

  /** Run a command outside a dialog and show a failure at the top. */
  async _run(action) {
    try {
      await action();
      await this._load();
    } catch (error) {
      this._error = error?.message || "This did not work";
      this._render();
    }
  }

  async _export() {
    await this._run(async () => {
      const { filename, content } = await this._call("export_csv");
      // The mark at the start makes spreadsheets read the file as UTF-8.
      const url = URL.createObjectURL(new Blob(["\ufeff", content], { type: "text/csv" }));
      h("a", { href: url, download: filename }).click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    });
  }

  async _fillIn({ id, start }) {
    let record = this._data.records.find((r) => r.id === id);
    if (!record) {
      // The record belongs to a period that is not on screen.
      const day = this._inputTime(start).slice(0, 10);
      await this._run(async () => {
        const data = await this._call("overview", { view: "month", anchor: day });
        record = data.records.find((r) => r.id === id);
      });
    }
    if (record) this._recordDialog(record);
  }

  // Dialogs

  _dialog(title, content) {
    const dialog = h("dialog", { "aria-label": title }, h("h2", {}, title), content);
    dialog.addEventListener("close", () => dialog.remove());
    this.shadowRoot.append(dialog);
    dialog.showModal();
    return dialog;
  }

  /** Wire the save button. save(force) returns problems or throws. */
  _saving(dialog, problems, button, save) {
    let force = false;
    const reset = () => {
      force = false;
      button.textContent = "Save";
    };
    dialog.addEventListener("input", reset);
    return async (event) => {
      event.preventDefault();
      button.disabled = true;
      try {
        const found = await save(force);
        if (!found.length) {
          dialog.close();
          this._load();
          return;
        }
        problems.replaceChildren(...found.map((p) => h("div", {}, `${p.message}.`)));
        force = true;
        button.textContent = "Save anyway";
      } catch (error) {
        reset();
        problems.replaceChildren(error?.message || "Home Assistant did not answer");
      } finally {
        button.disabled = false;
      }
    };
  }

  _input(name, value, placeholder) {
    const { type } = FIELDS[name];
    const attributes = { name, placeholder, autocomplete: "off" };
    if (type === "text") return h("textarea", { ...attributes, rows: 2 }, value || "");
    if (type === "time") return h("input", { ...attributes, type: "datetime-local", required: true, value });
    const mode = type === "km" ? "numeric" : "decimal";
    return h("input", { ...attributes, type: "text", inputmode: mode, value });
  }

  /** Read a form field. Throws with a message for the owner. */
  _value(name, text) {
    const { type, label } = FIELDS[name];
    if (type === "text") return text;
    if (type === "time") {
      if (!text) throw new Error(`${label} is missing`);
      return text;
    }
    if (!text.trim()) return null;
    const value = parseNumber(text, type);
    if (Number.isNaN(value)) throw new Error(`${label} is not a number`);
    if (type === "percent" && value > 100) throw new Error(`${label} must be between 0 and 100`);
    return value;
  }

  _recordDialog(record, start = null) {
    const external = !record || record.kind === "external";
    const inputs = {};
    const initial = {};
    const field = (name) => {
      const { label, type, estimate } = FIELDS[name];
      let value = record?.[name] ?? null;
      let placeholder = null;
      if (estimate && (!record || record.estimated.includes(estimate))) {
        placeholder = value === null ? "Estimated if empty" : `Estimated: ${this._number(value, 1)}`;
        value = null;
      }
      if (type === "time") value = this._inputTime(record?.start ?? start ?? new Date().toISOString());
      const text = value === null ? "" : typeof value === "number" ? String(Number(value.toFixed(3))) : value;
      initial[name] = text;
      inputs[name] = this._input(name, text, placeholder);
      return h("label", {}, h("span", {}, label), inputs[name]);
    };
    const problems = h("div", { class: "problems", role: "alert" });
    const save = h("button", { class: "main", type: "submit" }, "Save");
    const buttons = h("div", { class: "buttons" });
    const cancel = h("button", { type: "button", onclick: () => dialog.close() }, "Cancel");
    const normal = [];
    if (record) {
      normal.push(h("button", { type: "button", class: "danger", onclick: () => confirmDelete() }, "Delete"));
      if (Object.keys(record.original).length) {
        normal.push(h("button", { type: "button", onclick: () => act("undo") }, "Undo edit"));
      }
    }
    cancel.classList.add("push");
    normal.push(cancel, save);
    buttons.append(...normal);

    const act = async (command) => {
      try {
        await this._call(command, { record_id: record.id });
        dialog.close();
        this._load();
      } catch (error) {
        problems.replaceChildren(error?.message || "Home Assistant did not answer");
      }
    };
    const confirmDelete = () => {
      problems.replaceChildren("Delete this charge? This cannot be undone.");
      buttons.replaceChildren(
        h("button", { type: "button", class: "push", onclick: keep }, "Keep it"),
        h("button", { type: "button", class: "danger", onclick: () => act("delete") }, "Delete for good"));
    };
    const keep = () => {
      problems.replaceChildren();
      buttons.replaceChildren(...normal);
    };

    const names = Object.keys(FIELDS);
    const pairs = h("div", { class: "pair" }, field("start_pct"), field("end_pct"));
    const extra = names.filter((n) => FIELDS[n].external && n !== "start");
    const trip = names.filter((n) => FIELDS[n].trip);
    const form = h("form", { novalidate: true },
      external && field("start"), field("km"), pairs,
      external && h("div", { class: "pair" }, extra.map(field)),
      field("cost_eur"), field("notes"),
      !external && h("details", { open: trip.some((n) => record[n] !== null) },
        h("summary", {}, "Consumption shown by the car (optional)"), trip.map(field)),
      record && !external && h("p", { class: "muted" }, this._measured(record)),
      record && this._originals(record),
      problems, buttons);
    const title = record ? `Charge of ${this._dateTime(record.start)}` : "External charge";
    const dialog = this._dialog(title, form);

    form.addEventListener("submit", this._saving(dialog, problems, save, async (force) => {
      const changes = {};
      for (const [name, input] of Object.entries(inputs)) {
        const text = input.value;
        const changed = record ? text !== initial[name] : text.trim() !== "" || name === "start";
        if (changed) changes[name] = this._value(name, text);
      }
      if (external) {
        for (const name of ["start_pct", "end_pct"]) {
          if (!inputs[name].value.trim()) throw new Error(`${FIELDS[name].label} is missing`);
        }
      }
      if (!record) return (await this._call("add_external", { data: changes, force })).problems;
      if (!Object.keys(changes).length) return [];
      return (await this._call("update", { record_id: record.id, changes, force })).problems;
    }));
    const empty = Object.values(inputs).find((i) => !i.value && i.name !== "start");
    (record && !record.open ? empty : inputs.km)?.focus();
  }

  _measured(r) {
    const parts = [
      `${this._dateTime(r.start)} to ${r.end ? this._dateTime(r.end) : "now"}`,
      `${this._number(r.charging_hours, 1)} h charging`,
      `${this._number(r.solar_kwh, 1)} kWh solar`,
      `${this._number(r.grid_kwh, 1)} kWh grid`,
      `${this._number(r.co2_g === null ? null : r.co2_g / 1000, 1)} kg CO2`,
    ];
    return `Measured: ${parts.join(", ")}.`;
  }

  _originals(r) {
    const shown = Object.entries(r.original).filter(([name]) => FIELDS[name]);
    if (!shown.length) return null;
    const text = ([name, value]) => {
      const plain = name === "start" ? this._dateTime(value)
        : typeof value === "number" ? this._number(value, Number.isInteger(value) ? 0 : 2) : value;
      return `${FIELDS[name].label} ${plain}`;
    };
    return h("p", { class: "muted" }, `Before editing: ${shown.map(text).join(", ")}.`);
  }

  async _pricesDialog() {
    let prices;
    await this._run(async () => { ({ prices } = await this._call("prices_get")); });
    if (!prices) return;
    const list = h("div");
    const add = (p) => {
      const input = (label, value, attributes) =>
        h("label", {}, h("span", {}, label), h("input", { value, autocomplete: "off", ...attributes }));
      const number = { type: "text", inputmode: "decimal" };
      const line = h("div", { class: "price" },
        input("Valid from", p.valid_from, { type: "date" }),
        input("Grid (€/kWh)", p.grid_eur, number),
        input("Solar (€/kWh)", p.solar_eur, number),
        h("button", { type: "button", class: "icon", "aria-label": "Remove price", onclick: () => line.remove() }, "✕"));
      list.append(line);
    };
    prices.forEach(add);
    const problems = h("div", { class: "problems", role: "alert" });
    const save = h("button", { class: "main", type: "submit" }, "Save");
    const form = h("form", { novalidate: true },
      h("p", { class: "muted" }, "Each price applies from its date until the next one. Changes recalculate the charges they cover."),
      list,
      problems,
      h("div", { class: "buttons" },
        h("button", { type: "button", onclick: () => add({ valid_from: "", grid_eur: "", solar_eur: 0 }) }, "Add price"),
        h("button", { type: "button", class: "push", onclick: () => dialog.close() }, "Cancel"),
        save));
    const dialog = this._dialog("Electricity prices", form);
    form.addEventListener("submit", this._saving(dialog, problems, save, async () => {
      const lines = [...list.children].map((line) => {
        const [from, grid, solar] = [...line.querySelectorAll("input")].map((i) => i.value);
        const price = { valid_from: from, grid_eur: parseNumber(grid), solar_eur: parseNumber(solar) };
        if (!from) throw new Error("A date is missing");
        if (Number.isNaN(price.grid_eur) || Number.isNaN(price.solar_eur)) throw new Error("A price is not a number");
        return price;
      });
      await this._call("prices_set", { prices: lines });
      return [];
    }));
  }
}

customElements.define("ev-charging-panel", EvChargingPanel);
