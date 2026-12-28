/* Thirsty Garden card. Finds its plants by itself; no setup needed. */
const STATUS = {
  ok: "Fine for now",
  soon: "Getting dry",
  water: "Needs water",
  urgent: "Overdue",
  dormant: "Dormant, no water needed",
};
const SUN = { full: "full sun", part: "part shade", shade: "shade" };

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const link = (v) => (/^https:\/\//.test(v || "") ? v : null);

// "Now" in the form a datetime-local input wants.
const localNow = () => {
  const d = new Date();
  return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16);
};

const STYLE = `
  .head { display:flex; justify-content:space-between; align-items:baseline;
    gap:12px; padding:16px 16px 8px; }
  h2 { margin:0; font-size:20px; font-weight:500; }
  .count, .sub, .label, .note, .credit { color:var(--secondary-text-color); }
  .count { font-size:14px; }
  ul { list-style:none; margin:0; padding:0 0 8px; }
  li + li { border-top:1px solid var(--divider-color); }
  .row { all:unset; box-sizing:border-box; display:grid; width:100%;
    grid-template-columns:14px 1fr auto; gap:12px; align-items:center;
    padding:12px 16px; min-height:56px; cursor:pointer; }
  .row:focus-visible { outline:2px solid var(--primary-color); outline-offset:-2px; }
  .dot { width:14px; height:36px; border-radius:7px; background:var(--c); }
  .name { font-size:16px; overflow-wrap:anywhere; }
  .sub { font-size:13px; margin-top:2px; }
  .amount { text-align:right; font-size:14px; white-space:nowrap; }
  .detail { padding:0 16px 16px 42px; }
  .figures { display:flex; flex-wrap:wrap; gap:16px 28px; margin:0 0 12px; }
  .figures div { min-width:110px; }
  .label { font-size:13px; }
  .value { font-size:20px; margin-top:2px; }
  .extra { font-size:13px; color:var(--secondary-text-color); }
  .bar { height:8px; border-radius:4px; background:var(--divider-color); overflow:hidden; margin:4px 0 12px; }
  .bar i { display:block; height:100%; background:var(--c); }
  .note { font-size:14px; line-height:1.45; margin:0 0 8px; }
  .photo { float:right; width:84px; height:84px; object-fit:cover; border-radius:8px; margin:0 0 8px 12px; }
  .credit { font-size:11px; clear:both; }
  a { color:var(--primary-color); }
  .actions { display:flex; flex-wrap:wrap; gap:8px; margin-top:12px; }
  .actions button { font:inherit; font-size:14px; min-height:44px; padding:0 18px;
    border-radius:22px; cursor:pointer; border:1px solid var(--primary-color);
    color:var(--primary-color); background:none; }
  .actions .main { background:var(--primary-color); color:var(--text-primary-color,#fff); }
  form { display:flex; flex-wrap:wrap; gap:12px; margin-top:12px; align-items:end; }
  form label { font-size:13px; color:var(--secondary-text-color); display:grid; gap:4px; }
  form input, form select { font:inherit; font-size:16px; box-sizing:border-box; height:44px;
    padding:0 10px; border:1px solid var(--divider-color); border-radius:8px;
    color:var(--primary-text-color); background:var(--card-background-color); }
  form input[name=amount] { width:90px; }
  .weather { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:8px; }
  .tile { padding:10px 14px; }
  .source { margin:8px 8px 14px; }
  .tile .value { font-size:19px; overflow-wrap:anywhere; }
  .tile .extra { margin-top:2px; }
  form .actions { margin-top:0; }
  .empty { padding:8px 16px 20px; }
`;

class ThirstyGardenCard extends HTMLElement {
  setConfig(config) {
    this._config = { title: "Thirsty Garden", sort: "dry_first", ...config };
    this._open ??= null;
    this._key = null;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    // Redraw only when a plant changed, so taps are never interrupted.
    const key = this._plants()
      .map((p) => `${p.id}|${p.name}|${p.state.last_updated}`)
      .concat(this._garden()?.last_updated)
      .join();
    const typing = this.shadowRoot?.activeElement?.closest("form");
    if (key !== this._key && !typing) {
      this._key = key;
      this._render();
    }
  }

  getCardSize() {
    return 1 + this._plants().length;
  }

  static getStubConfig() {
    return {};
  }

  _plants() {
    const { states, entities, devices } = this._hass;
    const list = Object.values(entities)
      .filter((e) => e.platform === "thirsty_garden" && e.translation_key === "dryness")
      .map((e) => ({ id: e.entity_id, device: e.device_id, state: states[e.entity_id] }))
      .filter((p) => p.state && p.state.attributes.status)
      .map((p) => {
        const d = devices[p.device] || {};
        return { ...p, name: d.name_by_user || d.name || p.id, a: p.state.attributes };
      });
    const dir = this._config?.sort === "green_first" ? 1 : -1;
    return list.sort(
      (x, y) => (x.a.status === "dormant") - (y.a.status === "dormant") || dir * (Number(x.state.state) - Number(y.state.state)) || x.name.localeCompare(y.name)
    );
  }

  _garden() {
    const { states, entities } = this._hass;
    const found = Object.values(entities)
      .find((e) => e.platform === "thirsty_garden" && e.translation_key === "plants_needing_water");
    return found && states[found.entity_id];
  }

  _temp(c) {
    const f = this._hass.config.unit_system.temperature === "°F";
    return `${Math.round(f ? c * 1.8 + 32 : c)}°`;
  }

  // The measurements behind the advice. Shown on the Gardening page.
  _weather() {
    const w = this._garden()?.attributes.weather_24h;
    if (!this._config.weather || !w || w.high_c == null || w.evaporation_mm == null) return "";
    const names = { rain: "rain", temperature: "temperature", humidity: "humidity", wind: "wind", uv: "UV", solar: "sunlight" };
    const measured = Object.keys(names).filter((k) => (w.measured || []).includes(k)).map((k) => names[k]);
    const source = !measured.length ? "Measurements from Open-Meteo."
      : measured.length >= 5 ? "Measured by your sensors. Forecast and soil from Open-Meteo."
        : `From your sensors: ${measured.join(", ")}. The rest from Open-Meteo.`;
    const wind = this._us() ? `${Math.round(w.wind_ms * 2.237)} mph` : `${Math.round(w.wind_ms * 3.6)} km/h`;
    const ground = [];
    if (w.soil_c != null) ground.push(`soil ${this._temp(w.soil_c)}`);
    if (w.snow_cm >= 1) ground.push(`${this._us() ? `${(w.snow_cm / 2.54).toFixed(1)} in` : `${Math.round(w.snow_cm)} cm`} of snow`);
    const tiles = [
      ["Rain, last 7 days", this._rain(w.rain_7d_mm), `Next 2 days: ${this._rain(w.rain_next_48h_mm)}`],
      ["Evaporation, last 24 h", this._rain(w.evaporation_mm), "What a lawn would use"],
      ["Temperature, last 24 h", `${this._temp(w.low_c)} to ${this._temp(w.high_c)}`, `3-week average ${this._temp(w.mean_3_weeks_c)}`],
      ["Sun, last 24 h", `UV ${Math.round(w.uv_max)} at peak`, `${w.day_hours} hours of daylight`],
      ["Air, last 24 h", `${Math.round(w.humidity)}% humidity`, `Wind ${wind}`],
      ["Season", w.dormant ? "Dormant" : "Growing", ground.length ? ground.join(", ").replace(/^s/, "S") : ""],
    ];
    return `<div class="weather">${tiles
      .map(([label, value, extra]) => `<ha-card class="tile"><div class="label">${esc(label)}</div>
        <div class="value">${esc(value)}</div><div class="extra">${esc(extra)}</div></ha-card>`)
      .join("")}</div><div class="extra source">${esc(source)}</div>`;
  }

  _us() {
    return this._hass.config.unit_system.volume === "gal";
  }

  _volume(a, share = 1) {
    const us = this._us();
    const [lo, hi] = (us ? a.drip_gallons : a.drip_liters).map((n) => n / share);
    const f = (n) => (n < 10 ? n.toFixed(1) : String(Math.round(n)));
    const unit = us ? "gal" : "L";
    if (hi < 0.1) return `Under 0.1 ${unit}`;
    return f(lo) === f(hi) ? `${f(hi)} ${unit}` : `${f(lo)}–${f(hi)} ${unit}`;
  }

  _time([lo, hi]) {
    // One unit for both ends, chosen by the longer one.
    let unit = "min";
    let f = (m) => String(Math.round(m));
    if (hi >= 90) {
      unit = "hr";
      f = (m) => (m / 60).toFixed(1);
    } else if (hi < 1) {
      unit = "sec";
      f = (m) => String(Math.max(5, Math.round((m * 60) / 5) * 5));
    } else if (hi < 10) {
      f = (m) => {
        const s = Math.round((m * 60) / 5) * 5;
        return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
      };
    }
    return f(lo) === f(hi) ? `${f(hi)} ${unit}` : `${f(lo)}–${f(hi)} ${unit}`;
  }

  _day(iso) {
    const lang = this._hass.locale?.language || undefined;
    const tz = this._hass.config.time_zone;
    const key = (d) => d.toLocaleDateString("en-CA", { timeZone: tz });
    const date = new Date(iso);
    const days = Math.round((Date.parse(key(date)) - Date.parse(key(new Date()))) / 864e5);
    if (days === 0) return "today";
    if (days === 1) return "tomorrow";
    if (days === -1) return "yesterday";
    if (days > 1 && days < 7) return date.toLocaleDateString(lang, { weekday: "long", timeZone: tz });
    return date.toLocaleDateString(lang, { month: "short", day: "numeric", timeZone: tz });
  }

  _summary(a) {
    if (a.hold === "cold") return "Wait: too cold to water";
    if (a.hold === "snow") return "Wait: snow on the ground";
    if (a.hold === "rain") return "Wait: rain expected";
    if (a.dormant && a.status !== "dormant")
      return a.needs_water ? "Dormant, but needs a winter watering"
        : `Dormant${a.next_watering ? `, check ${this._day(a.next_watering)}` : ""}`;
    if (a.status === "ok" || a.status === "soon") {
      const when = a.next_watering ? `water ${this._day(a.next_watering)}` : "nothing due this week";
      return `${STATUS[a.status]}, ${when}`;
    }
    return STATUS[a.status];
  }

  _rain(mm) {
    return this._us() ? `${(mm / 25.4).toFixed(2)} in` : `${Number(mm)} mm`;
  }

  _detail(p) {
    const { a } = p;
    const notes = [];
    const asleep = a.status === "dormant";
    if (a.hold === "rain")
      notes.push(`About ${this._rain(a.rain_expected_48h_mm)} of useful rain is expected in the next two days.`);
    if (a.hold === "snow")
      notes.push("Snow is covering the ground and will water it as it melts.");
    if (a.dormant && !asleep)
      notes.push("It is dormant, but its roots still need an occasional drink in a dry winter. Water around midday.");
    if (asleep) notes.push("It is dormant for the winter, or finished for the year.");
    if (a.hold === "cold")
      notes.push("Hold off until a day above about 40 °F (4 °C), when the ground is not frozen.");
    const full = a.soil_water_percent >= 98;
    if (asleep) { /* said above */ } else if (full && !a.dormant) notes.push("The soil is full, so it needs no water now.");
    else if (!a.needs_water && !a.hold) notes.push("No need to water yet. The amounts below would top it up today.");
    if (a.prefers_sun === "full" && a.sun_hours < 6)
      notes.push(`Prefers full sun but gets about ${a.sun_hours} hours.`);
    const photo = link(a.photo);
    const info = link(a.info_url);
    const drip = a.drip_minutes
      ? `<div class="extra">${this._time(a.drip_minutes)} on your emitters</div>` : "";
    const count = Number(a.count) || 1;
    const each = count > 1 ? `<div class="extra">${this._volume(a, count)} per plant</div>` : "";
    if (a.trunk_guide_liters && !asleep && !a.dormant)
      notes.push(`Rule of thumb for ${count > 1 ? "these trunks" : "this trunk"}:${this._amount(a.trunk_guide_liters).replace(/[()]/g, "")} per deep watering.`);
    return `<div class="detail">
      ${photo ? `<img class="photo" src="${esc(photo)}" alt="${esc(a.species)}" loading="lazy" referrerpolicy="no-referrer">` : ""}
      ${notes.map((n) => `<p class="note">${esc(n)}</p>`).join("")}
      ${asleep || (full && !a.dormant) ? "" : `<div class="figures">
        <div><div class="label">Drip at the base${count > 1 ? `, all ${count}` : ""}</div><div class="value">${this._volume(a)}</div>${each}${drip}</div>
        <div><div class="label">With a hose${count > 1 ? `, all ${count}` : ""}</div><div class="value">${this._time(a.hose_minutes)}</div></div>
      </div>`}
      ${a.dormant ? "" : `<div class="label">Soil water left: ${Number(a.soil_water_percent)}%</div>
      <div class="bar"><i style="width:${Number(a.soil_water_percent)}%"></i></div>`}
      <p class="note">${esc(a.species)}${a.scientific_name ? ` <i>(${esc(a.scientific_name)})</i>` : ""}.
        Prefers ${SUN[a.prefers_sun] || "sun"}; sun ${esc(a.sun_window.replace("-", "–"))} in midsummer.
        Last watered ${this._day(a.last_watered)}${this._amount(a.last_amount_liters)}.
        Rain in the last 24 hours: ${this._rain(a.rain_24h_mm)}.
        ${info ? `<a href="${esc(info)}" target="_blank" rel="noreferrer">Plant info</a>` : ""}</p>
      ${photo ? `<div class="credit">Photo: ${esc(a.photo_credit)}</div>` : ""}
      <div class="actions">
        <button class="main" data-act="log_watering" data-device="${esc(p.device)}">Watered fully</button>
        ${this._draft ? "" : `<button data-act="amount">Enter amount</button>`}
        ${this._undo === p.device
          ? `<button data-act="undo_watering" data-device="${esc(p.device)}">Undo</button>` : ""}
      </div>${this._draft ? this._form(p) : ""}</div>`;
  }

  _amount(liters) {
    if (!liters) return "";
    const n = this._us() ? liters / 3.785411784 : liters;
    return ` (${n < 10 ? n.toFixed(1) : Math.round(n)} ${this._us() ? "gal" : "L"})`;
  }

  _form(p) {
    const d = this._draft;
    const units = [
      this._us() ? ["gallons", "gallons"] : ["liters", "liters"],
      ["hose_minutes", "minutes by hose"],
      ...(p.a.has_emitters ? [["drip_minutes", "minutes on drip"]] : []),
    ];
    return `<form data-device="${esc(p.device)}">
      <label>Amount${p.a.count > 1 ? ` for all ${Number(p.a.count)}` : ""}<input name="amount" type="number" inputmode="decimal" min="0.1" step="any" required value="${esc(d.amount)}"></label>
      <label>Measured in<select name="unit">${units
        .map(([v, t]) => `<option value="${v}"${v === d.unit ? " selected" : ""}>${t}</option>`)
        .join("")}</select></label>
      <label>When<input name="when" type="datetime-local" required value="${esc(d.when)}"></label>
      <div class="actions"><button class="main" type="submit">Save</button>
        <button type="button" data-act="cancel">Cancel</button></div></form>`;
  }

  _render() {
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (ev) => this._click(ev));
      // Kept outside the page so a redraw never loses what was typed.
      this.shadowRoot.addEventListener("input", (ev) => {
        if (this._draft && ev.target.name) this._draft[ev.target.name] = ev.target.value;
      });
      this.shadowRoot.addEventListener("submit", (ev) => this._submit(ev));
    }
    const focused = this.shadowRoot.activeElement?.dataset?.row;
    const plants = this._plants();
    const need = plants.filter((p) => p.a.needs_water).length;
    const rows = plants
      .map((p) => {
        const open = this._open === p.id;
        return `<li style="--c:${p.a.status === "dormant" ? "hsl(210 8% 60%)" : `hsl(${Number(p.a.hue)} 65% 45%)`}">
          <button class="row" data-row="${esc(p.id)}" aria-expanded="${open}">
            <span class="dot"></span>
            <span><div class="name">${esc(p.name)}${p.a.count > 1 ? ` <span class="count">× ${Number(p.a.count)}</span>` : ""}</div><div class="sub">${esc(this._summary(p.a))}</div></span>
            <span class="amount">${p.a.needs_water ? this._volume(p.a) : ""}</span>
          </button>${open ? this._detail(p) : ""}</li>`;
      })
      .join("");
    const count = need ? `${need} to water` : "Nothing to water";
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>${this._weather()}<ha-card>
      <div class="head"><h2>${esc(this._config.title)}</h2>
        ${plants.length ? `<span class="count">${count}</span>` : ""}</div>
      ${plants.length ? `<ul>${rows}</ul>`
        : `<div class="empty note">No plants yet. Open Settings, Devices &amp; services, Thirsty Garden, then choose Add plant.</div>`}
    </ha-card>`;
    if (focused)
      this.shadowRoot.querySelector(`[data-row="${CSS.escape(focused)}"]`)?.focus();
  }

  async _click(ev) {
    const row = ev.target.closest("[data-row]");
    if (row) {
      this._open = this._open === row.dataset.row ? null : row.dataset.row;
      this._draft = null;
      this._render();
      return;
    }
    const button = ev.target.closest("[data-act]");
    if (!button) return;
    const { act, device } = button.dataset;
    if (act === "amount" || act === "cancel") {
      this._draft = act === "amount"
        ? { amount: "", unit: this._us() ? "gallons" : "liters", when: localNow() } : null;
      this._render();
      this.shadowRoot.querySelector("[name=amount]")?.focus();
      return;
    }
    button.disabled = true;
    await this._save(act, device, {});
  }

  async _submit(ev) {
    ev.preventDefault();
    const { amount, unit, when } = this._draft;
    ev.target.querySelector("[type=submit]").disabled = true;
    await this._save("log_watering", ev.target.dataset.device, {
      [unit]: Number(amount),
      watered_at: new Date(when).toISOString(),
    });
  }

  async _save(act, device, extra) {
    try {
      await this._hass.callService("thirsty_garden", act, { device_id: [device], ...extra });
      this._draft = null;
      this._undo = act === "log_watering" ? device : null;
    } catch (err) {
      this.dispatchEvent(new CustomEvent("hass-notification", {
        bubbles: true, composed: true,
        detail: { message: `Could not save that: ${err.message || err}` },
      }));
    }
    this._render();
  }
}

if (!customElements.get("thirsty-garden-card")) {
  customElements.define("thirsty-garden-card", ThirstyGardenCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "thirsty-garden-card",
    name: "Thirsty Garden",
    description: "Your plants from red (dry) to green (fine), with how much to water.",
  });
}
