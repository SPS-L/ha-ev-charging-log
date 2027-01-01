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
  const svg = ["svg", "rect", "line", "path", "circle", "g", "text"].includes(tag);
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

  async _load() {
    const request = ++this._request;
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

  _nowCard({ now, missing }) {
    this._nowText = h("strong");
    const details = [];
    if (now.id) {
      details.push(`${this._number(now.energy_kwh, 1)} kWh`);
      if (now.solar_share !== null) details.push(`solar ${this._percent(now.solar_share)}`);
      details.push(`since ${this._dateTime(now.since)}`);
    }
    return h("section", { class: "card now", "aria-label": "Now" },
      h("div", { class: "row" }, this._nowText, details.map((d) => h("span", {}, d))),
      missing.slice(0, 5).map((m) =>
        h("div", { class: "row missing" },
          h("span", {}, `Missing for ${this._dateTime(m.start)}: ${m.fields.map((f) => FIELD_NAMES[f]).join(", ")}`),
          h("button", { class: "main", onclick: () => this._fillIn(m) }, "Fill in"))),
      missing.length > 5 && h("p", { class: "muted" }, `and ${missing.length - 5} more`),
    );
  }

  /** Show the live state, which changes far more often than the log. */
  _updateNow() {
    if (!this._nowText || !this._data) return;
    const { connected, power_entity, watts_per_unit } = this._data.now;
    const power = Number(this._hass.states[power_entity]?.state) * watts_per_unit;
    let text = "Car not plugged in";
    if (connected === null) text = "Charger not available";
    else if (connected && power > 100) text = `Charging ${this._number(power / 1000, 1)} kW`;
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

  _barChart(box, { bars, series, label, tooltip, digits }) {
    const totals = bars.map((b) => series.reduce((sum, [name]) => sum + (b[name] || 0), 0));
    const frame = this._frame(box, 0, Math.max(...totals, 1), 180, digits);
    if (!frame) return;
    const { svg, area, y, show, hide } = frame;
    const slot = (area.right - area.left) / bars.length;
    const width = Math.min(24, Math.max(2, slot * 0.6));
    const every = Math.ceil(52 / slot);
    bars.forEach((b, i) => {
      const center = area.left + slot * (i + 0.5);
      let base = area.bottom;
      const drawn = series.filter(([name]) => b[name] > 0);
      drawn.forEach(([name, color], n) => {
        const gap = n ? 2 : 0;
        const size = area.bottom - y(b[name]) - gap;
        if (size > 0) {
          const top = base - gap - size;
          const r = n === drawn.length - 1 ? Math.min(4, size, width / 2) : 0;
          const x = center - width / 2;
          svg.append(h("path", {
            style: `fill: var(${color})`,
            d: `M${x},${top + size}V${top + r}q0,${-r} ${r},${-r}h${width - 2 * r}q${r},0 ${r},${r}V${top + size}z`,
          }));
        }
        base -= size + gap;
      });
      if (i % every === 0) {
        svg.append(h("text", { x: center, y: area.bottom + 17, "text-anchor": "middle" }, label(b)));
      }
      const rows = tooltip(b);
      const reveal = () => show(center, label(b), rows);
      svg.append(h("rect", {
        "data-hit": true, x: center - slot / 2, width: slot, y: area.top, height: area.bottom - area.top,
        tabindex: 0, role: "img", "aria-label": `${label(b)}: ${rows.map(([v, n]) => `${v} ${n}`).join(", ")}`,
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
    const cell = (label, text) => h("td", { class: "num", "data-label": label }, text);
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
      cell("g CO2/kWh", about("co2_g", this._number(r.co2_per_kwh))),
      cell("Cost", r.cost === null ? NO_DATA : `${this._number(r.cost, 2)} €`),
      cell("kWh/100 km", this._number(r.kwh_per_100km, 1)),
      h("td", { class: "full" }, chips, r.notes && h("div", { class: "notes" }, r.notes)),
      h("td", { class: "full" }, h("div", { class: "actions" },
        h("button", { "data-key": `edit-${r.id}`, onclick: () => this._recordDialog(r) }, "Edit"),
        flagged && h("button", { onclick: () => this._recordDialog(null, this._hourBefore(r)) }, "Add external charge"),
        flagged && h("button", { onclick: () => this._run(() => this._call("dismiss", { record_id: r.id, flag: flagged })) }, "Dismiss"))),
    );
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
