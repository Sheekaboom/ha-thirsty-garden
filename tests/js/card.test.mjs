// The dashboard card, run without a browser. Uses only Node's own test tools.
import assert from "node:assert/strict";
import { test } from "node:test";

let Card, Panel;
globalThis.HTMLElement = class {
  attachShadow() {
    this.shadowRoot = { innerHTML: "", activeElement: null, addEventListener() {}, querySelector: () => null };
  }
};
globalThis.window = {};
globalThis.CSS = { escape: String };
globalThis.customElements = { get: () => undefined, define: (n, c) => n.endsWith("card") ? (Card = c) : (Panel = c),
  whenDefined: async () => {} };
await import("../../custom_components/thirsty_garden/www/thirsty-garden-card.js");

await import("../../custom_components/thirsty_garden/www/thirsty-garden-panel.js");

const attributes = (extra = {}) => ({
  status: "water", hold: null, dormant: false, needs_water: true, hue: 10, soil_water_percent: 40,
  drip_gallons: [1.5, 2.25], drip_liters: [5.7, 8.5], drip_minutes: null, hose_minutes: [0.4, 0.6],
  next_watering: null, last_watered: new Date().toISOString(), last_amount_liters: null,
  has_emitters: false, rain_24h_mm: 0, rain_expected_48h_mm: 0, species: "Tomato",
  scientific_name: "Solanum lycopersicum", prefers_sun: "full", sun_hours: 10,
  sun_window: "08:00-18:00", photo: null, photo_credit: null, info_url: null, ...extra,
});

function make(plants, volume = "gal") {
  const states = {}, entities = {}, devices = {};
  plants.forEach(([name, state, extra], i) => {
    const id = `sensor.p${i}`;
    states[id] = { state: String(state), last_updated: "1", attributes: attributes(extra) };
    entities[id] = { entity_id: id, platform: "thirsty_garden", translation_key: "dryness", device_id: `d${i}` };
    devices[`d${i}`] = { name };
  });
  const card = new Card();
  card.setConfig({});
  card.hass = { states, entities, devices, locale: { language: "en" },
    config: { unit_system: { volume }, time_zone: "UTC" } };
  return card;
}
const html = (card) => card.shadowRoot.innerHTML;

test("lists the driest plant first, or last if asked", () => {
  const card = make([["Fine", 5, { needs_water: false, status: "ok" }], ["Dry", 120]]);
  assert.ok(html(card).indexOf("Dry") < html(card).indexOf("Fine"));
  card.setConfig({ sort: "green_first" });
  assert.ok(html(card).indexOf("Fine") < html(card).indexOf("Dry</div>"));
  assert.match(html(card), /1 to water/);
});

test("shows gallons or liters to match Home Assistant", () => {
  assert.match(html(make([["A", 100]])), /1\.5–2\.3 gal/);
  assert.match(html(make([["A", 100]], "L")), /5\.7–8\.5 L/);
});

test("hose times read naturally", () => {
  const card = make([["A", 100]]);
  assert.equal(card._time([0.4, 0.6]), "25–35 sec");
  assert.equal(card._time([1, 2.5]), "1:00–2:30 min");
  assert.equal(card._time([20, 30]), "20–30 min");
  assert.equal(card._time([120, 180]), "2.0–3.0 hr");
});

test("text from outside can never become markup", () => {
  const evil = `"><img src=x onerror=alert(1)>`;
  const card = make([[evil, 100, {
    species: evil, scientific_name: evil, photo_credit: evil, sun_window: evil,
    soil_water_percent: evil, hue: evil, photo: `https://x/${evil}`, info_url: "javascript:alert(1)",
  }]]);
  card.setConfig({ title: evil });
  card._open = "sensor.p0";
  card._draft = { amount: evil, unit: "gallons", when: evil };
  card._render();
  assert.ok(!html(card).includes("<img src=x"));
  assert.ok(!html(card).includes("javascript:"));
  assert.match(html(card), /&#60;img/);
});

test("photos do not reveal the Home Assistant address", () => {
  const card = make([["A", 100, { photo: "https://x/y.jpg", photo_credit: "me" }]]);
  card._open = "sensor.p0";
  card._render();
  assert.match(html(card), /referrerpolicy="no-referrer"/);
});

test("entered amounts reach the action with a time", async () => {
  const card = make([["A", 100]]);
  const calls = [];
  card._hass.callService = async (...args) => calls.push(args);
  card._draft = { amount: "2.5", unit: "hose_minutes", when: "2026-07-01T08:30" };
  await card._submit({ preventDefault() {}, target: { dataset: { device: "d0" }, querySelector: () => ({}) } });
  assert.deepEqual(calls[0].slice(0, 2), ["thirsty_garden", "log_watering"]);
  assert.equal(calls[0][2].hose_minutes, 2.5);
  assert.equal(calls[0][2].watered_at, new Date("2026-07-01T08:30").toISOString());
  assert.equal(card._draft, null);
});

test("a redraw keeps a half-typed amount", () => {
  const card = make([["A", 100]]);
  card._open = "sensor.p0";
  card._draft = { amount: "7", unit: "gallons", when: "2026-07-01T08:30" };
  card._render();
  assert.match(html(card), /value="7"/);
});

test("the page shows settings only to administrators, and the menu only when needed", () => {
  const panel = new Panel();
  const fake = () => ({ style: {}, hidden: false });
  Object.assign(panel, { _card: {}, _menu: fake(), _edit: fake() });
  panel.narrow = false;
  panel.hass = { user: { is_admin: false }, dockedSidebar: "docked" };
  assert.equal(panel._menu.hidden, true);
  assert.equal(panel._edit.style.display, "none");
  panel.hass = { user: { is_admin: true }, dockedSidebar: "docked" };
  panel.narrow = true;
  assert.equal(panel._menu.hidden, false);
  assert.equal(panel._edit.style.display, "");
});

test("dormant plants are grey, last, and ask for nothing", () => {
  const resting = { status: "dormant", dormant: true, needs_water: false, hue: 120 };
  for (const sort of ["dry_first", "green_first"]) {
    const card = make([["Resting", 0, resting], ["Awake", 20, { status: "ok", needs_water: false }]]);
    card.setConfig({ sort });
    assert.ok(html(card).indexOf("Awake") < html(card).indexOf("Resting"));
    card._open = "sensor.p0";
    card._render();
    assert.match(html(card), /Dormant, no water needed/);
    assert.match(html(card), /hsl\(210 8% 60%\)/);
    assert.ok(!html(card).includes("Drip at the base"));
  }
});

test("a winter drink is explained", () => {
  const card = make([["Tree", 105, { dormant: true, soil_water_percent: 99 }]]);
  card._open = "sensor.p0";
  card._render();
  assert.match(html(card), /needs a winter watering/);
  assert.match(html(card), /Drip at the base/);
});

const weather = {
  high_c: 30, low_c: 15, humidity: 41.6, wind_ms: 3, uv_max: 8.4, evaporation_mm: 6.1, rain_mm: 0,
  rain_7d_mm: 12.7, rain_next_48h_mm: 2.5, soil_c: 20, snow_cm: 0, day_hours: 14.8,
  mean_3_weeks_c: 21, dormant: false, measured: ["rain", "temperature"],
};
function withWeather(values, units = { volume: "gal", temperature: "°F" }) {
  const card = make([["A", 10]]);
  const { _hass: hass } = card;
  hass.config.unit_system = units;
  hass.entities["sensor.g"] = { entity_id: "sensor.g", platform: "thirsty_garden", translation_key: "plants_needing_water" };
  hass.states["sensor.g"] = { state: "0", last_updated: "1", attributes: { weather_24h: values } };
  card.setConfig({ weather: true });
  return card;
}

test("measurements use the home's units and name their source", () => {
  const us = html(withWeather(weather));
  assert.match(us, /0\.50 in/);
  assert.match(us, /59° to 86°/);
  assert.match(us, /7 mph/);
  assert.match(us, /From your sensors: rain, temperature\. The rest from Open-Meteo/);
  assert.match(html(withWeather({ ...weather, measured: [] })), /Measurements from Open-Meteo/);
  const metric = html(withWeather(weather, { volume: "L", temperature: "°C" }));
  assert.match(metric, /12\.7 mm/);
  assert.match(metric, /15° to 30°/);
  assert.match(metric, /11 km\/h/);
});

test("measurements stay out of the plain card, and missing data is no problem", () => {
  const card = withWeather(weather);
  card.setConfig({});
  assert.ok(!html(card).includes("Evaporation"));
  for (const values of [undefined, {}, { measured: [] }]) assert.match(html(withWeather(values)), /A<\/div>/);
});

test("a group shows totals and the share of each plant", () => {
  const card = make([["Hedge", 110, { count: 9, drip_gallons: [90, 135], trunk_guide_liters: 340.7 }]]);
  card._open = "sensor.p0";
  card._draft = { amount: "", unit: "gallons", when: "2026-07-01T08:30" };
  card._render();
  assert.match(html(card), /× 9/);
  assert.match(html(card), /all 9<\/div><div class="value">90–135 gal/);
  assert.match(html(card), /10–15 gal per plant/);
  assert.match(html(card), /Amount for all 9/);
  assert.match(html(card), /these trunks: 90 gal per deep watering/);
});
