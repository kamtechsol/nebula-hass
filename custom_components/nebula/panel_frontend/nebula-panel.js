/**
 * "Nebula" sidebar panel — a stopgap Nebula Home UI inside the stock Home
 * Assistant frontend/app, for people without the native app yet, and the
 * landing page for a panel's on-screen QR once it has discovered this HA
 * instance (see QrGen.pairingUri / PairingActivity.kt on the panel side).
 *
 * Two modes, picked by the URL query string HA hands this panel:
 *   ?session=&pin=&name=   -> confirm + finish pairing a specific panel
 *   (nothing)              -> Now Playing + quick room controls dashboard
 *
 * Loaded by panel_custom as a plain ES module (no build step, no framework —
 * this is the whole app). HA instantiates <nebula-panel> and sets `.hass` /
 * `.narrow` / `.route` on it directly.
 */

const ACCENT = "#8b5cf6";

class NebulaPanel extends HTMLElement {
  constructor() {
    super();
    // HA sets .hass *before* this element is attached, so the shadow root must
    // exist from the start — creating it in connectedCallback (and painting
    // "Loading…" there) used to overwrite whatever _init() had drawn, leaving
    // the page stuck on "Loading…" forever.
    this.attachShadow({ mode: "open" });
  }

  setProperties(props) {
    const hadHass = !!this._hass;
    if (props.hass) this._hass = props.hass;
    if (!hadHass && this._hass) this._init();
  }

  set hass(hass) {
    this.setProperties({ hass });
  }

  connectedCallback() {
    if (!this._initialized) this._render(`<div class="wrap"><p class="muted">Loading…</p></div>`);
  }

  _init() {
    if (this._initialized) return;
    this._initialized = true;
    const params = new URLSearchParams(window.location.search);
    const session = params.get("session");
    const pin = params.get("pin");
    if (session && pin) {
      this._renderPairing(session, pin, params.get("name") || "Nebula panel");
    } else {
      this._renderDashboard();
    }
  }

  async _call(method, path) {
    return this._hass.callApi(method, path);
  }

  // ------------------------------------------------------------- pairing

  async _renderPairing(session, pin, name) {
    this._render(`
      <div class="wrap center">
        <div class="glyph">${GLYPH_SVG}</div>
        <h1>Pairing “${_esc(name)}”…</h1>
        <p class="muted" id="status">Setting this panel up on your account.</p>
      </div>
    `);
    const status = this.shadowRoot.getElementById("status");
    try {
      const qs = new URLSearchParams({ session, pin, name }).toString();
      await this._call("GET", `nebula/pair_confirm?${qs}`);
      status.textContent = "Done — check the panel, it should finish on its own in a few seconds.";
      status.classList.add("ok");
    } catch (err) {
      status.textContent =
        "Couldn't pair: " + (err?.body?.message || err?.message || "unknown error") +
        ". Open the QR again from the panel and retry.";
      status.classList.add("err");
    }
  }

  // ----------------------------------------------------------- dashboard

  async _renderDashboard() {
    let snap;
    try {
      snap = await this._call("GET", "nebula/snapshot");
    } catch (err) {
      this._render(`<div class="wrap"><p class="err">Couldn't reach Nebula: ${_esc(err?.message || "")}</p></div>`);
      return;
    }
    this._snap = snap;
    this._renderSnap();
  }

  _renderSnap() {
    const snap = this._snap;
    const media = snap.media || {};
    const track = media.track || {};
    const rooms = (snap.rooms || []).filter((r) => r.entities.length);

    this._render(`
      <div class="wrap">
        <header>
          <div class="glyph small">${GLYPH_SVG}</div>
          <div>
            <h1>Nebula</h1>
            <p class="muted">${_esc(snap.location_name || "Home")} · panel ${snap.panel_connected ? "online" : "offline"}</p>
          </div>
        </header>

        <section class="card">
          <p class="eyebrow">Pair a phone or panel</p>
          <div id="paircode">
            <p class="muted">Get a code for the Nebula app — scan the QR, or type the 6 digits.</p>
            <div class="row"><button id="getcode">Get a pairing code</button></div>
          </div>
        </section>

        <section class="card now-playing">
          <p class="eyebrow">Now playing</p>
          ${
            media.playing || track.title
              ? `<p class="title">${_esc(track.title || "Unknown track")}</p>
                 <p class="muted">${_esc(track.artist || "")}</p>
                 <div class="row">
                   <button data-act="prev">⏮</button>
                   <button data-act="playpause">${media.playing ? "⏸" : "▶"}</button>
                   <button data-act="next">⏭</button>
                 </div>`
              : `<p class="muted">Nothing playing</p>`
          }
        </section>

        ${rooms
          .map(
            (room) => `
          <section class="card">
            <p class="eyebrow">${_esc(room.name)}</p>
            <div class="chips">
              ${room.entities
                .filter((e) => ["light", "switch", "fan"].includes(e.entity_id.split(".")[0]))
                .map(
                  (e) => `
                <button class="chip ${e.state === "on" ? "on" : ""}" data-toggle="${e.entity_id}">
                  ${_esc(e.attributes.friendly_name || e.entity_id)}
                </button>`
                )
                .join("")}
            </div>
          </section>`
          )
          .join("")}

        ${
          (snap.scenes || []).length
            ? `<section class="card">
                 <p class="eyebrow">Scenes</p>
                 <div class="chips">
                   ${snap.scenes
                     .map(
                       (s) => `<button class="chip" data-scene="${s.entity_id}">${_esc(
                         s.attributes.friendly_name || s.entity_id
                       )}</button>`
                     )
                     .join("")}
                 </div>
               </section>`
            : ""
        }
      </div>
    `);

    this.shadowRoot.getElementById("getcode")?.addEventListener("click", () => this._getCode());
    this.shadowRoot.querySelectorAll("[data-toggle]").forEach((btn) => {
      btn.addEventListener("click", () => this._toggle(btn.dataset.toggle));
    });
    this.shadowRoot.querySelectorAll("[data-scene]").forEach((btn) => {
      btn.addEventListener("click", () => this._activateScene(btn.dataset.scene));
    });
    const transport = this.shadowRoot.querySelector("[data-act]");
    if (transport) {
      this.shadowRoot.querySelectorAll("[data-act]").forEach((btn) => {
        btn.addEventListener("click", () => this._transport(btn.dataset.act));
      });
    }
  }

  async _getCode() {
    const box = this.shadowRoot.getElementById("paircode");
    try {
      const res = await this._hass.callWS({
        type: "call_service", domain: "nebula", service: "pair_code",
        service_data: {}, return_response: true,
      });
      const pin = res?.response?.pin;
      if (!pin) throw new Error(res?.response?.error || "no code returned");
      const mins = Math.round((res.response.expires_in || 1800) / 60);
      box.innerHTML = `
        <img class="qr" alt="Pairing QR code" src="/api/nebula/pair_qr?t=${Date.now()}">
        <p class="code">${_esc(pin)}</p>
        <p class="muted">Scan with your phone's camera, or type this code in the Nebula app. Valid ~${mins} min, single use.</p>
        <div class="row"><button id="getcode">New code</button></div>`;
    } catch (err) {
      box.innerHTML = `<p class="err">Couldn't get a code: ${_esc(err?.message || "unknown error")}</p>
        <div class="row"><button id="getcode">Try again</button></div>`;
    }
    this.shadowRoot.getElementById("getcode")?.addEventListener("click", () => this._getCode());
  }

  _toggle(entityId) {
    const domain = entityId.split(".")[0];
    this._hass.callService(domain, "toggle", { entity_id: entityId });
    setTimeout(() => this._renderDashboard(), 400);
  }

  _activateScene(entityId) {
    this._hass.callService("scene", "turn_on", { entity_id: entityId });
  }

  _transport(act) {
    const service = { playpause: "media_play_pause", next: "media_next_track", prev: "media_previous_track" }[act];
    if (!service) return;
    this._hass.callService("media_player", service, { entity_id: "media_player.nebula" });
    setTimeout(() => this._renderDashboard(), 400);
  }

  _render(html) {
    this.shadowRoot.innerHTML = `<style>${CSS}</style>${html}`;
  }
}

function _esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const GLYPH_SVG = `<svg viewBox="0 0 108 120" width="1em" height="1em"><path fill="none" stroke="${ACCENT}" stroke-width="9" stroke-linecap="round" stroke-linejoin="round" d="M14 60 A40 40 0 0 1 94 60 A29 29 0 0 1 36 60 A20 20 0 0 1 76 60 A13 13 0 0 1 50 60 A8 8 0 0 1 66 60 A4.5 4.5 0 0 1 57 60"/><circle cx="14" cy="60" r="6" fill="#c4b5fd"/></svg>`;

const CSS = `
  :host { display: block; height: 100%; background: var(--primary-background-color, #111); color: var(--primary-text-color, #f2f1f7); font-family: var(--paper-font-body1_-_font-family, system-ui, sans-serif); }
  .wrap { max-width: 640px; margin: 0 auto; padding: 24px 20px 48px; }
  .wrap.center { text-align: center; padding-top: 20vh; }
  .muted { color: var(--secondary-text-color, #9a97a8); margin: 4px 0 0; }
  .ok { color: #22c55e; }
  .err { color: #ef4444; }
  header { display: flex; align-items: center; gap: 14px; margin-bottom: 20px; }
  .glyph { font-size: 48px; line-height: 0; }
  .glyph.small { font-size: 32px; }
  h1 { font-size: 22px; margin: 0; }
  .card { background: var(--card-background-color, #1b1a22); border-radius: 14px; padding: 16px 18px; margin-bottom: 14px; }
  .eyebrow { text-transform: uppercase; letter-spacing: 0.06em; font-size: 11px; color: ${ACCENT}; margin: 0 0 6px; font-weight: 600; }
  .title { font-size: 18px; font-weight: 600; margin: 0; }
  .row { display: flex; gap: 10px; margin-top: 10px; }
  .qr { display: block; width: 220px; height: 220px; margin: 8px auto; border-radius: 12px; image-rendering: pixelated; }
  .code { text-align: center; font-size: 40px; font-weight: 700; letter-spacing: .2em; margin: 4px 0; }
  .row button { font-size: 20px; background: ${ACCENT}; color: #fff; border: none; border-radius: 10px; padding: 8px 16px; cursor: pointer; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .chip { background: rgba(139,92,246,0.12); border: 1px solid rgba(139,92,246,0.35); color: inherit; border-radius: 999px; padding: 8px 14px; font-size: 13px; cursor: pointer; }
  .chip.on { background: ${ACCENT}; border-color: ${ACCENT}; color: #fff; }
`;

customElements.define("nebula-panel", NebulaPanel);
