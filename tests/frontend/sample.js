// Answers of the "overview" command for the harness.
const HOUR = 3600e3;
const base = Date.UTC(2027, 0, 4, 18);

function record(i, values) {
  const start = base + i * 72 * HOUR;
  return {
    id: `r${i}`, kind: "home", open: false,
    start: new Date(start).toISOString(), end: new Date(start + 9 * HOUR).toISOString(),
    energy_kwh: 24, solar_kwh: 6, grid_kwh: 18, co2_g: 18000, co2_per_kwh: 750, charging_hours: 6.2,
    km: 45000 + 200 * i, start_pct: 40, end_pct: 80, cost: 6.05, cost_eur: null, co2_intensity: null,
    kwh_per_100km: i ? 12 + (i % 3) : null, interval_note: "", flags: [], estimated: [], dismissed: [],
    original: {}, notes: "", trip_kwh_per_100km: null, trip_km: null, trip_pct_used: null, ...values,
  };
}

const records = [
  record(0, { solar_kwh: 0, grid_kwh: 36, energy_kwh: 36, start_pct: 20, co2_g: 36000, co2_per_kwh: 1000, cost: 12.1 }),
  record(1, { original: { km: 54200 }, notes: 'Rain <img src=x onerror="window.hacked=1">' }),
  record(2, { kind: "external", km: null, energy_kwh: 20, solar_kwh: null, grid_kwh: null, cost: null, kwh_per_100km: null, estimated: ["energy_kwh", "co2_g"] }),
  record(3, { start_pct: 85, flags: ["missing_external"], kwh_per_100km: null, interval_note: "An external charge is probably missing" }),
  record(4, { open: true, end: null, km: null, start_pct: null, end_pct: null, energy_kwh: 4.6, solar_kwh: 0, grid_kwh: 4.6, kwh_per_100km: null, cost: 1.55 }),
];

const bar = (label, solar, grid, kwh) => ({
  label, solar_kwh: solar, grid_kwh: grid, kwh_per_100km: kwh, co2_per_100km: kwh === null ? null : kwh * 800,
});

const bars = {
  month: records.map((r, i) => bar(`2027-01-${String(4 + 3 * i).padStart(2, "0")}`, r.solar_kwh || 0, r.energy_kwh - (r.solar_kwh || 0), r.kwh_per_100km)),
  year: Array.from({ length: 12 }, (_, i) => bar(`2027-${String(i + 1).padStart(2, "0")}`, i < 9 ? 20 + 9 * i : 0, i < 9 ? 120 - 6 * i : 0, i < 9 ? 17 - i / 2 : null)),
  lifetime: [bar("2027", 400, 900, 14.9), bar("2028", 620, 800, 15.3), bar("2029", 650, 760, 15.6)],
};

const figures = (view) => ({
  kwh_per_100km: 14.2, battery_kwh_per_100km: 12.4, co2_per_100km: 11360, cost_per_100km: 3.81, solar_share: 0.31,
  loss_share: 0.127, km_driven: 600, km_covered: 400, energy_kwh: 108.6, cost_eur: 25.75, provisional: false,
  estimated: true, incomplete: ["cost"], bars: bars[view],
});

const empty = {
  kwh_per_100km: null, battery_kwh_per_100km: null, co2_per_100km: null, cost_per_100km: null, solar_share: null,
  loss_share: null, km_driven: 0, km_covered: 0, energy_kwh: 0, cost_eur: null, provisional: false,
  estimated: false, incomplete: [], bars: [],
};

const points = Array.from({ length: 24 }, (_, i) => ({
  when: new Date(base + i * 30 * 24 * HOUR).toISOString(), km: 46000 + 900 * i, percent: 100 - i * 0.18 + (i % 3) * 0.2, band: 1.4,
}));
const health = (full) => ({
  qualifying: full ? 33 : 6, needed: 10, overhead_kw: full ? 0.24 : null, corrected: full,
  percent: full ? points.at(-1).percent : null, band: full ? 1.4 : null, points: full ? points : [],
  trip_capacities: full ? [["2027-01-07T18:00:00+00:00", 50.2]] : [],
});

// Lowest from 11:00 to 14:00.
const hours = Array.from({ length: 24 }, (_, i) => 900 - Math.max(0, 480 - 60 * Math.abs(i - 12)));

// From 10:00 in Athens to the end of the next day, which is sunny.
const sun = [
  { 10: 2000, 11: 1500, 12: 800, 13: 1500, 14: 2500, 15: 1500, 16: 200 },
  { 8: 1000, 9: 3000, 10: 4400, 11: 4400, 12: 4400, 13: 4400, 14: 3000, 15: 1000 },
];
const forecast = Array.from({ length: 38 }, (_, i) => ({
  start: new Date(Date.UTC(2027, 0, 16, 8 + i)).toISOString(),
  solar_w: sun[Math.floor((10 + i) / 24)][(10 + i) % 24] || 0, house_w: 500,
}));

export function overview(msg, log) {
  const view = msg.view;
  const anchor = msg.anchor || "2027-01-01";
  const none = log === "empty";
  const started = log === "charging";
  const full = log === "full" || started;
  const shown = started ? records.map((r) => (r.open ? { ...r, km: 45800, start_pct: 53 } : r)) : records;
  return {
    view, anchor,
    earlier: view === "lifetime" || none || anchor < "2027-01-01" ? null : view === "year" ? "2026-01-01" : "2026-12-01",
    later: view !== "lifetime" && anchor < "2027-01-01" ? "2027-01-01" : null,
    now: none
      ? { connected: false, id: null, since: null, energy_kwh: null, solar_share: null, power_entity: "sensor.power", watts_per_unit: log === "kw" ? 1000 : 1, battery: null }
      : { connected: true, id: "r4", since: records[4].start, energy_kwh: 4.6, solar_share: 0, power_entity: "sensor.power", watts_per_unit: log === "kw" ? 1000 : 1,
          battery: { percent: log === "charging" ? 62.4 : null, added: 9.1, learned: false, typed: false } },
    supply: {
      car: { entity: "sensor.power", factor: log === "kw" ? 1000 : 1 }, grid: { entity: "sensor.grid", factor: 1 },
      solar: { entity: "sensor.solar", factor: 1 }, co2: { entity: "sensor.co2", factor: 1 },
      policy: log === "carfirst" ? "car_first" : "house_first", solar_co2: 0, typical_w: none ? null : 3900, typical_kwh: none ? null : 11.2,
      forecast: log.startsWith("forecast") ? forecast : null,
      powers: none ? [] : [3600, 10700],
      prices: {
        grid: log === "pricesensor" ? { entity: "sensor.price", factor: 0.01 } : { eur: none || log === "forecastnoprice" ? null : 0.3 },
        solar: { eur: none ? null : 0 },
      },
      high: none ? null : log === "zero" ? 0 : 1000, hours: none ? null : hours,
    },
    missing: none || started ? [] : [{ id: "r4", start: records[4].start, kind: "home", fields: ["km", "start_pct"] }],
    period: none ? empty : figures(view),
    previous: none || view === "lifetime" || anchor < "2027-01-01" ? null : { ...figures(view), kwh_per_100km: 15.4, solar_share: 0.25, cost_per_100km: null },
    price_problem: log === "noprice" ? "the service could not be reached" : null,
    health: none ? { ...health(false), qualifying: 0 } : health(full),
    records: none ? [] : [...shown].reverse(),
  };
}
