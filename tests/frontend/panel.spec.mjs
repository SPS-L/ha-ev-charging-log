import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join } from "node:path";
import { after, before, test } from "node:test";
import { chromium } from "playwright";

const root = join(import.meta.dirname, "../..");
const types = { ".html": "text/html", ".js": "text/javascript" };
let server, browser, url;

before(async () => {
  server = createServer((request, response) => {
    const path = join(root, new URL(request.url, "http://x").pathname);
    if (!existsSync(path)) return response.writeHead(404).end();
    response.writeHead(200, { "content-type": types[extname(path)] || "text/plain" }).end(readFileSync(path));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  url = `http://127.0.0.1:${server.address().port}/tests/frontend/harness.html`;
  browser = await chromium.launch();
});

after(async () => {
  await browser?.close();
  server?.close();
});

/** Open the page and fail the test on any script error. */
function page(name, query, run, size = { width: 1200, height: 900 }) {
  test(name, async () => {
    const tab = await browser.newPage({ viewport: size, timezoneId: "America/New_York" });
    tab.setDefaultTimeout(4000);
    const errors = [];
    tab.on("pageerror", (e) => errors.push(e.message));
    await tab.goto(`${url}${query}`);
    await tab.getByRole("heading", { name: "EV charging" }).waitFor();
    await tab.locator(".loading").waitFor({ state: "detached" });
    await run(tab);
    assert.deepEqual(errors, []);
    await tab.close();
  });
}

const calls = (tab, name) =>
  tab.evaluate((n) => window.calls.filter((c) => c.type === `ev_charging_log/${n}`), name);
const row = (tab, id) => tab.locator(`[data-record="${id}"]`);

page("view switch and arrows", "", async (tab) => {
  assert.equal((await calls(tab, "overview")).at(-1).view, "month");
  assert.ok(await tab.getByText("January 2027", { exact: true }).isVisible());
  assert.ok(await tab.getByRole("button", { name: "Later" }).isDisabled());
  await tab.getByRole("button", { name: "Earlier" }).click();
  await tab.getByText("December 2026", { exact: true }).waitFor();
  assert.equal((await calls(tab, "overview")).at(-1).anchor, "2026-12-01");
  assert.ok(await tab.getByRole("button", { name: "Earlier" }).isDisabled());
  await tab.getByRole("button", { name: "Year", exact: true }).click();
  await tab.locator('.chart[data-view="year"]').first().waitFor();
  assert.equal((await calls(tab, "overview")).at(-1).view, "year");
  await tab.getByRole("button", { name: "Lifetime" }).click();
  await tab.locator('.chart[data-view="lifetime"]').first().waitFor();
  assert.equal(await tab.getByRole("button", { name: "Earlier" }).count(), 0);
  assert.equal(await tab.getByRole("button", { name: "Lifetime" }).getAttribute("aria-pressed"), "true");
});

page("main figures with change and remarks", "", async (tab) => {
  const tile = tab.locator('[data-figure="kwh_per_100km"]');
  assert.match(await tile.innerText(), /14\.2/);
  assert.match(await tile.innerText(), /1\.2 .*December 2026/);
  assert.match(await tab.locator('[data-figure="solar_share"]').innerText(), /31%/);
  const remarks = await tab.locator(".remarks").innerText();
  assert.match(remarks, /400 of 600 km/);
  assert.match(remarks, /incomplete/i);
  assert.match(remarks, /estimated/i);
  assert.match(remarks, /12\.4/);
});

page("live charging power", "", async (tab) => {
  assert.match(await tab.locator(".now").innerText(), /Charging.*3\.9 kW/s);
  await tab.evaluate(() => window.setPower(0));
  assert.match(await tab.locator(".now").innerText(), /Plugged in, not charging/);
  assert.match(await tab.locator(".now").innerText(), /4\.6 kWh/);
});

page("fill in a missing entry", "", async (tab) => {
  await tab.getByRole("button", { name: "Fill in" }).click();
  await tab.getByLabel("km", { exact: true }).fill("45.800");
  await tab.getByLabel("Start %").fill("34");
  await tab.getByRole("button", { name: "Save", exact: true }).click();
  await tab.locator("dialog[open]").waitFor({ state: "detached" });
  const [call] = await calls(tab, "update");
  assert.equal(call.record_id, "r4");
  assert.deepEqual(call.changes, { km: 45800, start_pct: 34 });
});

page("a problem can be overridden", "", async (tab) => {
  await tab.evaluate(() => {
    window.answers.update = (msg) => ({
      problems: msg.force ? [] : [{ field: "km", message: "km 44000 is below the previous 45000" }],
    });
  });
  await row(tab, "r1").getByRole("button", { name: "Edit" }).click();
  await tab.getByLabel("km", { exact: true }).fill("44000");
  await tab.getByRole("button", { name: "Save", exact: true }).click();
  await tab.getByText("below the previous 45000").waitFor();
  await tab.getByRole("button", { name: "Save anyway" }).click();
  await tab.locator("dialog[open]").waitFor({ state: "detached" });
  assert.deepEqual((await calls(tab, "update")).map((c) => c.force), [false, true]);
});

page("text that is not a number is refused", "", async (tab) => {
  await row(tab, "r1").getByRole("button", { name: "Edit" }).click();
  await tab.getByLabel("End %").fill("abc");
  await tab.getByRole("button", { name: "Save", exact: true }).click();
  await tab.getByText("End % is not a number").waitFor();
  await tab.getByLabel("End %").fill("134");
  await tab.getByRole("button", { name: "Save", exact: true }).click();
  await tab.getByText("End % must be between 0 and 100").waitFor();
  assert.equal((await calls(tab, "update")).length, 0);
});

page("an update does not close or reset an open form", "", async (tab) => {
  await row(tab, "r1").getByRole("button", { name: "Edit" }).click();
  await tab.getByLabel("km", { exact: true }).fill("45300");
  const before = (await calls(tab, "overview")).length;
  await tab.evaluate(() => window.notify({}));
  await tab.waitForFunction((n) => window.calls.filter((c) => c.type.endsWith("overview")).length > n, before);
  assert.equal(await tab.getByLabel("km", { exact: true }).inputValue(), "45300");
});

page("edited record can be undone", "", async (tab) => {
  assert.match(await row(tab, "r1").innerText(), /Edited/);
  await row(tab, "r1").getByRole("button", { name: "Edit" }).click();
  await tab.getByText("54,200").waitFor();
  await tab.getByRole("button", { name: "Undo edit" }).click();
  await tab.locator("dialog[open]").waitFor({ state: "detached" });
  assert.equal((await calls(tab, "undo"))[0].record_id, "r1");
});

page("delete asks first", "", async (tab) => {
  await row(tab, "r1").getByRole("button", { name: "Edit" }).click();
  await tab.getByRole("button", { name: "Delete", exact: true }).click();
  await tab.getByText("cannot be undone").waitFor();
  await tab.getByRole("button", { name: "Keep it" }).click();
  assert.equal((await calls(tab, "delete")).length, 0);
  await tab.getByRole("button", { name: "Delete", exact: true }).click();
  await tab.getByRole("button", { name: "Delete for good" }).click();
  await tab.locator("dialog[open]").waitFor({ state: "detached" });
  assert.equal((await calls(tab, "delete"))[0].record_id, "r1");
});

page("flagged record", "", async (tab) => {
  await row(tab, "r3").getByRole("button", { name: "Dismiss" }).click();
  await tab.waitForFunction(() => window.calls.some((c) => c.type.endsWith("/dismiss")));
  assert.deepEqual((await calls(tab, "dismiss"))[0], { type: "ev_charging_log/dismiss", record_id: "r3", flag: "missing_external" });
  await row(tab, "r3").getByRole("button", { name: "Add external charge" }).click();
  await tab.getByLabel("Start %").fill("30");
  await tab.getByLabel("End %").fill("85");
  await tab.getByLabel("Cost (€)").fill("12,50");
  await tab.getByRole("button", { name: "Save", exact: true }).click();
  await tab.locator("dialog[open]").waitFor({ state: "detached" });
  const { data, force } = (await calls(tab, "add_external"))[0];
  assert.equal(force, false);
  assert.equal(data.cost_eur, 12.5);
  // An hour before the flagged session, in Home Assistant's time zone.
  assert.equal(data.start, "2027-01-13T19:00");
  assert.ok(!("energy_kwh" in data));
});

page("measured values are locked for home sessions only", "", async (tab) => {
  await row(tab, "r1").getByRole("button", { name: "Edit" }).click();
  assert.equal(await tab.getByLabel("Energy (kWh)").count(), 0);
  await tab.getByRole("button", { name: "Cancel" }).click();
  await row(tab, "r2").getByRole("button", { name: "Edit" }).click();
  assert.equal(await tab.getByLabel("Energy (kWh)").inputValue(), "");
  await tab.getByRole("button", { name: "Save", exact: true }).click();
  await tab.locator("dialog[open]").waitFor({ state: "detached" });
  assert.equal((await calls(tab, "update")).length, 0);
});

page("prices", "", async (tab) => {
  await tab.getByRole("button", { name: "Prices" }).click();
  await tab.getByRole("button", { name: "Add price" }).click();
  await tab.getByLabel("Valid from").nth(1).fill("2027-01-01");
  await tab.getByLabel("Grid (€/kWh)").nth(1).fill("0,35");
  await tab.getByLabel("Solar (€/kWh)").nth(1).fill("0");
  await tab.getByRole("button", { name: "Save", exact: true }).click();
  await tab.locator("dialog[open]").waitFor({ state: "detached" });
  assert.deepEqual((await calls(tab, "prices_set"))[0].prices, [
    { valid_from: "2026-01-01", grid_eur: 0.3, solar_eur: 0 },
    { valid_from: "2027-01-01", grid_eur: 0.35, solar_eur: 0 },
  ]);
});

page("CSV download", "", async (tab) => {
  await tab.evaluate(() => { window.answers.export_csv = { filename: "ev.csv", content: "km\r\n1\r\n" }; });
  const [download] = await Promise.all([
    tab.waitForEvent("download"),
    tab.getByRole("button", { name: "Export CSV" }).click(),
  ]);
  assert.equal(download.suggestedFilename(), "ev.csv");
});

page("empty log", "?log=empty", async (tab) => {
  const text = await tab.locator("main").innerText();
  assert.match(text, /Not enough data yet/);
  assert.match(text, /Car not plugged in/);
  assert.match(text, /0 of 10 charges/);
  assert.doesNotMatch(text, /NaN|null|undefined|Infinity/);
});

page("no stray values with a full log", "", async (tab) => {
  for (const view of ["Month", "Year", "Lifetime"]) {
    await tab.getByRole("button", { name: view, exact: true }).click();
    await tab.locator(`.chart[data-view="${view.toLowerCase()}"]`).first().waitFor();
    const text = await tab.locator("ev-charging-panel").evaluate((e) => e.shadowRoot.textContent);
    assert.doesNotMatch(text, /NaN|null|undefined|Infinity/);
  }
});

page("notes are shown as text", "", async (tab) => {
  assert.match(await row(tab, "r1").innerText(), /<img src=x/);
  assert.equal(await tab.evaluate(() => window.hacked), undefined);
});

page("charts answer to keyboard and pointer", "", async (tab) => {
  await tab.locator('.chart[data-chart="energy"] [data-hit]').first().focus();
  assert.match(await tab.locator(".tooltip:visible").innerText(), /36(\.0)? kWh/);
  await tab.locator('.chart[data-chart="energy"] [data-hit]').first().blur();
  await tab.locator('.chart[data-chart="health"]').hover();
  assert.match(await tab.locator(".tooltip:visible").innerText(), /km/);
});

page("battery health axis shows date and km", "", async (tab) => {
  const axis = await tab.locator('.chart[data-chart="health"] svg').evaluate((e) => e.textContent);
  assert.match(axis, /Jan 2027, 46,000 km/);
  assert.match(axis, /66,700 km/);
});

page("a failed request shows a message", "", async (tab) => {
  await tab.evaluate(() => { window.answers.overview = () => { throw { code: "not_loaded", message: "EV Charging Log is not running" }; }; });
  await tab.evaluate(() => window.notify({}));
  await tab.getByText("EV Charging Log is not running").waitFor();
  await tab.evaluate(() => { delete window.answers.overview; });
  await tab.getByRole("button", { name: "Try again" }).click();
  await tab.getByText("EV Charging Log is not running").waitFor({ state: "detached" });
});

page("updates continue after a restart of Home Assistant", "", async (tab) => {
  await tab.clock.install();
  await tab.evaluate(() => { window.refuse = true; window.notify = null; window.reconnect(); });
  await tab.evaluate(() => { window.refuse = false; });
  const before = (await calls(tab, "overview")).length;
  await tab.clock.runFor(11000);
  await tab.waitForFunction(() => window.notify !== null);
  await tab.waitForFunction((n) => window.calls.filter((c) => c.type.endsWith("overview")).length > n, before);
});

page("charging power in kW is shown in kW", "?log=kw", async (tab) => {
  await tab.evaluate(() => window.setPower(3.9));
  await tab.getByText("Charging 3.9 kW").waitFor();
});

page("a failed price update is shown", "?log=noprice", async (tab) => {
  assert.match(await tab.locator(".remarks").innerText(), /could not be updated: the service could not be reached/);
});

page("km with decimals is refused", "", async (tab) => {
  await row(tab, "r1").getByRole("button", { name: "Edit" }).click();
  await tab.getByLabel("km", { exact: true }).fill("45210.5");
  await tab.getByRole("button", { name: "Save", exact: true }).click();
  await tab.getByText("km is not a number").waitFor();
  assert.equal((await calls(tab, "update")).length, 0);
});

const states = (tab, changes) => tab.evaluate((c) => window.setStates(c), changes);
const steady = (tab, changes) => tab.evaluate((c) => window.setSteady(c), changes);
const car = (tab) => tab.locator(".now .car");
const color = (tab) => car(tab).evaluate((e) => e.style.getPropertyValue("--car"));
const rating = (tab) => tab.locator(".rating").innerText();

page("the car takes the colour of its electricity", "", async (tab) => {
  assert.match(await rating(tab), /Electricity of the car right now\s*800 g CO2\/kWh\s*Dirty/);
  const dirty = await color(tab);
  // 1,300 of 3,900 W from the grid.
  await states(tab, { "sensor.grid": 1300 });
  assert.match(await rating(tab), /267 g CO2\/kWh\s*Clean/);
  assert.match(await car(tab).getAttribute("aria-label"), /267 g CO2\/kWh, clean/);
  const mixed = await color(tab);
  await states(tab, { "sensor.grid": -500 });
  assert.match(await rating(tab), /\b0 g CO2\/kWh\s*Clean/);
  assert.equal(new Set([dirty, mixed, await color(tab)]).size, 3);
});

page("a car that is not charging shows what starting now would give", "", async (tab) => {
  // Export of 1,200 W leaves 2,700 of the usual 3,900 W to the grid.
  await steady(tab, { "sensor.power": 0, "sensor.grid": -1200, "sensor.solar": 1800 });
  assert.match(await rating(tab), /If you start charging now, by the last 15 minutes\s*554 g CO2\/kWh\s*Medium/);
  assert.equal(await car(tab).evaluate((e) => e.classList.contains("charging")), false);
});

page("a short sunny break does not change what starting now would give", "", async (tab) => {
  await steady(tab, { "sensor.power": 0, "sensor.grid": 500 });
  assert.match(await rating(tab), /\b800 g CO2\/kWh/);
  await states(tab, { "sensor.power": 0, "sensor.grid": -4000, "sensor.solar": 4500 });
  assert.match(await rating(tab), /\b800 g CO2\/kWh/);
  // The averages are read again every minute, and follow.
  await tab.evaluate(() => { const real = Date.now; Date.now = () => real() + 60e3; });
  await states(tab, { "sensor.power": 0, "sensor.grid": -4000, "sensor.solar": 4500 });
  await tab.getByText("0 g", { exact: true }).first().waitFor();
  assert.match(await rating(tab), /\b0 g CO2\/kWh/);
  await states(tab, { "sensor.power": 0 });
  assert.equal((await calls(tab, "recent")).length, 1);
});

page("price of the electricity now", "", async (tab) => {
  assert.match(await rating(tab), /0\.30 €\/kWh/);
  await states(tab, { "sensor.grid": 1300 });
  assert.match(await rating(tab), /0\.10 €\/kWh/);
});

page("price from a sensor", "?log=pricesensor", async (tab) => {
  assert.match(await rating(tab), /0\.20 €\/kWh/);
  await states(tab, { "sensor.price": "unavailable" });
  assert.match(await rating(tab), /Price not known/);
});

page("slowest and fastest charging are compared", "", async (tab) => {
  assert.equal(await tab.locator(".powers").isVisible(), false);
  // 2,490 W of export is left for the car.
  await steady(tab, { "sensor.power": 0, "sensor.grid": -2490, "sensor.solar": 3150 });
  const lines = (await tab.locator(".powers tbody tr").allInnerTexts()).map((t) => t.replace(/\s+/g, " ").trim());
  assert.deepEqual(lines, ["3.6 kW 69% 247 g 0.09 €", "10.7 kW 23% 614 g 0.23 €"]);
  await steady(tab, { "sensor.power": 0, "sensor.grid": "unavailable" });
  assert.match(await tab.locator(".powers tbody tr").first().innerText(), /3\.6 kW\s+–\s+–\s+–/);
});

page("car first takes all the solar power", "?log=carfirst", async (tab) => {
  await steady(tab, { "sensor.power": 0, "sensor.grid": 200, "sensor.solar": 1950 });
  assert.match(await rating(tab), /400 g CO2\/kWh/);
});

page("grey car without a CO2 reading", "", async (tab) => {
  await states(tab, { "sensor.co2": "unavailable" });
  assert.match(await rating(tab), /No CO2 reading/);
  assert.match(await color(tab), /--ink-2/);
  // Solar power alone needs no reading of the grid.
  await states(tab, { "sensor.co2": "unavailable", "sensor.grid": -100 });
  assert.match(await rating(tab), /\b0 g CO2\/kWh/);
});

page("a grid above the last 30 days stays on the scale", "", async (tab) => {
  await states(tab, { "sensor.co2": 1200 });
  assert.match(await rating(tab), /1,200 g CO2\/kWh\s*Dirty/);
  assert.equal(await tab.locator(".scale i").evaluate((e) => e.style.left), "100%");
});

page("the car has two wheels and no stray text", "", async (tab) => {
  assert.equal(await car(tab).locator(".tyre").count(), 2);
  assert.equal(await car(tab).evaluate((e) => e.textContent), "");
});

page("a grid that was always at zero", "?log=zero", async (tab) => {
  await states(tab, { "sensor.grid": -100 });
  assert.match(await rating(tab), /\b0 g CO2\/kWh\s*Clean/);
  assert.doesNotMatch(await color(tab), /NaN/);
});

page("battery level fills the car", "?log=charging", async (tab) => {
  assert.match(await tab.locator(".now").innerText(), /Battery about 62%, estimated/);
  const width = Number(await car(tab).locator("clipPath rect").getAttribute("width"));
  assert.ok(Math.abs(width / 229 - 0.624) < 0.01);
});

page("without a start percentage only the added part is shown", "", async (tab) => {
  assert.match(await tab.locator(".now").innerText(), /About 9 battery points added, estimated\. Enter the start % to see the level\./);
});

page("usual CO2 by hour", "", async (tab) => {
  assert.match(await tab.locator(".hours").innerText(), /Usually lowest from 11:00 to 14:00/);
  assert.match(await tab.locator(".hours").innerText(), /not a forecast/);
  await tab.locator('.hours [data-hit]').nth(12).hover();
  assert.match(await tab.locator(".hours .tooltip").innerText(), /12:00[^]*420 g CO2\/kWh/);
});

const plan = async (tab) =>
  (await tab.locator(".hours tbody tr").allInnerTexts()).map((t) => t.replace(/\s+/g, " ").trim());

page("forecast of the price and the CO2", "?log=forecast", async (tab) => {
  const card = tab.locator(".hours");
  assert.deepEqual(await plan(tab), ["Start now 24% 359 g 0.23 €", "Best start: tomorrow 10:00 100% 0 g 0.00 €"]);
  assert.match(await card.innerText(), /3 hours at 3\.9 kW/);
  assert.match(await card.innerText(), /estimate/i);
  assert.equal(await card.locator("[data-hit]").count(), 38);
  assert.equal(await card.locator("[data-best]").count(), 3);
  assert.equal(await card.locator("svg text", { hasText: "tomorrow" }).count(), 1);
  await card.locator("[data-hit]").first().hover();
  assert.match(await card.locator(".tooltip").innerText(), /today 10:00[^]*0\.18 €\/kWh[^]*38% solar/);
  await card.getByRole("button", { name: "CO2" }).click();
  await card.locator("[data-hit]").first().hover();
  assert.match(await card.locator(".tooltip").innerText(), /332 g CO2\/kWh/);
});

page("forecast without a price shows the CO2", "?log=forecastnoprice", async (tab) => {
  assert.equal((await plan(tab))[0], "Start now 24% 359 g –");
  assert.equal(await tab.locator(".hours").getByRole("button").count(), 0);
});

page("solar power far from the forecast is pointed out", "?log=forecast", async (tab) => {
  const note = tab.locator(".hours .note");
  // The forecast for this hour is 2,000 W.
  await steady(tab, { "sensor.power": 0, "sensor.grid": -1700, "sensor.solar": 2200 });
  assert.equal(await note.isVisible(), false);
  await steady(tab, { "sensor.power": 0, "sensor.grid": -4000, "sensor.solar": 4500 });
  assert.match(await note.innerText(), /much more than forecast right now: 4\.5 kW, not 2\.0 kW\. This may be a short sunny break\./);
  await steady(tab, { "sensor.power": 0, "sensor.grid": 300, "sensor.solar": 200 });
  assert.match(await note.innerText(), /much less than forecast right now: 0\.2 kW, not 2\.0 kW\. This may be a passing cloud\./);
});

page("forecast is read again every hour", "?log=forecast", async (tab) => {
  const before = (await calls(tab, "overview")).length;
  await states(tab, {});
  assert.equal((await calls(tab, "overview")).length, before);
  await tab.evaluate(() => { const real = Date.now; Date.now = () => real() + 3600e3; });
  await states(tab, {});
  await states(tab, {});
  assert.equal((await calls(tab, "overview")).length, before + 1);
});

page("small cars in the log", "", async (tab) => {
  const colors = await Promise.all(["r0", "r1"].map((id) =>
    row(tab, id).locator(".car").evaluate((e) => e.style.getPropertyValue("--car"))));
  assert.notEqual(colors[0], colors[1]);
});

page("no history yet", "?log=empty", async (tab) => {
  assert.equal(await tab.locator(".powers").count(), 0);
  assert.match(await rating(tab), /Price not known/);
  assert.equal(await tab.locator(".hours").count(), 0);
  assert.match(await rating(tab), /If you plug in now, by the last 15 minutes\s*800 g CO2\/kWh/);
});

for (const query of ["", "?log=empty", "?log=forecast"]) {
  page(`phone width ${query}`, query, async (tab) => {
    const [content, width] = await tab.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
    assert.equal(content, width);
    if (!query) assert.equal(await row(tab, "r1").evaluate((e) => getComputedStyle(e).display), "grid");
  }, { width: 375, height: 800 });
}
