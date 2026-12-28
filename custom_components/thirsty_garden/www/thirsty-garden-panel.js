/* The Gardening page: the plant card, full size, with a header. */
const PAGE_STYLE = `
  :host { display:block; min-height:100vh; box-sizing:border-box;
    background:var(--primary-background-color); color:var(--primary-text-color); }
  header { position:sticky; top:0; z-index:1; display:flex; align-items:center; gap:8px;
    height:var(--header-height,56px); padding:0 12px; box-sizing:border-box;
    background:var(--app-header-background-color,var(--primary-color));
    color:var(--app-header-text-color,#fff); border-bottom:var(--app-header-border-bottom,none); }
  header h1 { flex:1; margin:0; font-size:20px; font-weight:400; }
  header button, header a { display:inline-flex; align-items:center; justify-content:center;
    min-width:44px; min-height:44px; padding:0; border:0; background:none;
    color:inherit; font:inherit; font-size:14px; cursor:pointer; text-decoration:none; }
  header a { padding:0 8px; }
  header button[hidden] { display:none; }
  main { max-width:720px; margin:0 auto; padding:16px 8px 32px; }
`;

class ThirstyGardenPanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    this._update();
  }

  connectedCallback() {
    this._update();
  }

  async _build() {
    this._building = true;
    // The card is loaded by Home Assistant on every page; it may arrive later.
    await customElements.whenDefined("thirsty-garden-card");
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${PAGE_STYLE}</style>
      <header>
        <button aria-label="Open sidebar"><svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M3 6h18v2H3zm0 5h18v2H3zm0 5h18v2H3z"/></svg></button>
        <h1>Gardening</h1>
        <a href="/config/integrations/integration/thirsty_garden">Edit plants</a>
      </header><main></main>`;
    this._menu = root.querySelector("button");
    this._edit = root.querySelector("a");
    this._menu.addEventListener("click", () =>
      this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true })));
    this._card = document.createElement("thirsty-garden-card");
    this._card.setConfig({ title: "Plants", weather: true });
    this._card.hass = this._hass;
    root.querySelector("main").append(this._card);
    this._update();
  }

  _update() {
    if (!this._hass) return;
    if (!this._card) {
      if (!this._building) this._build();
      return;
    }
    this._card.hass = this._hass;
    // Home Assistant shows its own menu button except on narrow screens or
    // when the sidebar is set to always hidden.
    this._menu.hidden = !(this._narrow || this._hass.dockedSidebar === "always_hidden");
    // Only administrators can open the settings.
    this._edit.hidden = !this._hass.user?.is_admin;
    this._edit.style.display = this._edit.hidden ? "none" : "";
  }
}

if (!customElements.get("thirsty-garden-panel"))
  customElements.define("thirsty-garden-panel", ThirstyGardenPanel);
