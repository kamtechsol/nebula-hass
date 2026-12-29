/**
 * "Nebula" sidebar panel: the Nebula app (Home, Music, Sessions, Settings)
 * running inside Home Assistant's own frontend and companion apps, matching
 * the native iOS app's design, for people who don't have the native app yet.
 *
 * Also the landing page for a panel's setup QR: the panel's /pair page links
 * here as ?session=&pin=&name=, and this asks before linking the panel
 * through NebulaPairConfirmView (api.py) and HA's relay mailbox.
 *
 * Data: Home Assistant states/areas straight from `hass`; panel playback over
 * the same `nebula/subscribe` stream the apps use; commands via `nebula/call`.
 * Plain ES module, no build step. HA sets `.hass` / `.narrow` on it.
 */

const ICONS = {
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  sliders: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  home: '<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  music: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
  tv: '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
  bulb: '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>',
  power: '<path d="M12 3v9"/><path d="M6.3 7a8 8 0 1 0 11.4 0"/>',
  play: '<path d="M7 4l13 8-13 8z" fill="currentColor"/>',
  pause: '<rect x="6" y="4" width="4" height="16" rx="1" fill="currentColor"/><rect x="14" y="4" width="4" height="16" rx="1" fill="currentColor"/>',
  next: '<path d="M5 5l10 7-10 7z" fill="currentColor"/><path d="M19 5v14"/>',
  prev: '<path d="M19 5L9 12l10 7z" fill="currentColor"/><path d="M5 5v14"/>',
  chev: '<path d="M9 6l6 6-6 6"/>',
  back: '<path d="M15 6l-6 6 6 6"/>',
  speaker: '<rect x="6" y="3" width="12" height="18" rx="2"/><circle cx="12" cy="14" r="3"/><circle cx="12" cy="7.5" r="1"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  moon: '<path d="M20 14A8 8 0 1 1 10 4a6 6 0 0 0 10 10z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"/>',
  fork: '<path d="M7 3v8M5 3v5a2 2 0 0 0 4 0V3M7 11v10M17 3c-2 0-3 2-3 5s1 4 3 4v9"/>',
  off: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
  server: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  hub: '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="8"/>',
  bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  cart: '<circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M3 4h2l2.5 11h11L21 7H6.5"/>',
  alarm: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M4 4l3 2M20 4l-3 2"/>',
  eq: '<path d="M6 4v16M12 4v16M18 4v16"/><circle cx="6" cy="14" r="2" fill="currentColor"/><circle cx="12" cy="8" r="2" fill="currentColor"/><circle cx="18" cy="16" r="2" fill="currentColor"/>',
  cast: '<path d="M3 17a4 4 0 0 1 4 4M3 13a8 8 0 0 1 8 8"/><path d="M3 9V6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-5"/>',
  vol: '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M17 9a4 4 0 0 1 0 6"/>',
  shuffle: '<path d="M3 7h3a5 5 0 0 1 4 2l4 6a5 5 0 0 0 4 2h3M17 4l3 3-3 3M3 17h3a5 5 0 0 0 4-2M14 9a5 5 0 0 1 4-2h3M17 14l3 3-3 3"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="4" cy="6" r="1" fill="currentColor"/><circle cx="4" cy="12" r="1" fill="currentColor"/><circle cx="4" cy="18" r="1" fill="currentColor"/>',
  mute: '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M17 9l4 6M21 9l-4 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  down: '<path d="M6 9l6 6 6-6"/>',
  radio: '<rect x="3" y="8" width="18" height="12" rx="2"/><path d="M7 8l10-5"/><circle cx="15" cy="14" r="2.5"/><path d="M6 13h4M6 16h4"/>',
  bt: '<path d="M7 7l10 10-5 4V3l5 4L7 17"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  cam: '<rect x="3" y="7" width="12" height="10" rx="2"/><path d="M15 11l6-3v8l-6-3"/>',
  star: '<path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9-5.2-2.8-5.2 2.8 1-5.9L3.5 9.7l5.9-.8z" fill="currentColor"/>',
  warn: '<path d="M12 7v6M12 17h0"/>',
  alert: '<path d="M12 4 2.8 19.5h18.4zM12 10v4.5M12 17h0"/>',
};

const ic = (n, s = 20, w = 1.8) =>
  `<svg aria-hidden="true" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round">${ICONS[n] || ""}</svg>`;

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const SPIRAL = `<svg class="spiral" aria-hidden="true" viewBox="0 0 100 100"><path d="M14,60 A40,40 0 0,1 94,60 A29,29 0 0,1 36,60 A20,20 0 0,1 76,60 A13,13 0 0,1 50,60 A8,8 0 0,1 66,60 A4.5,4.5 0 0,1 57,60" fill="none" stroke="#8B5CF6" stroke-width="1.6" stroke-linecap="round"/><circle cx="14" cy="60" r="2.2" fill="#C4B5FD"/></svg>`;
const MARK = `<svg aria-hidden="true" width="64" height="64" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="230" fill="#4C1D95"/><g transform="translate(512 512) scale(7) translate(-54 -54.5)"><path fill="none" stroke="#C4B5FD" stroke-width="9" stroke-linecap="round" d="M14 60 A40 40 0 0 1 94 60 A29 29 0 0 1 36 60 A20 20 0 0 1 76 60 A13 13 0 0 1 50 60 A8 8 0 0 1 66 60 A4.5 4.5 0 0 1 57 60"/><circle cx="14" cy="60" r="6" fill="#FFFFFF"/></g></svg>`;
const GLYPH = `<svg aria-hidden="true" width="26" height="26" viewBox="0 0 100 100"><path d="M14,60 A40,40 0 0,1 94,60 A29,29 0 0,1 36,60 A20,20 0 0,1 76,60 A13,13 0 0,1 50,60 A8,8 0 0,1 66,60" fill="none" stroke="#A78BFA" stroke-width="10" stroke-linecap="round"/></svg>`;
const SPOT = `<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#1DB954"/><path d="M6.5 9.5c3.7-1.1 7.6-.8 11 1M7 12.6c3-.9 6.2-.6 9 .9M7.6 15.5c2.4-.6 4.8-.4 7 .7" stroke="#0B0A10" stroke-width="1.6" fill="none" stroke-linecap="round"/></svg>`;

const TABS = [["home", "Home", "home"], ["music", "Music", "music"], ["sessions", "Sessions", "tv"], ["settings", "Settings", "gear"]];
const SOURCE_NAME = { spotify: "Spotify", bluetooth: "Bluetooth", radio: "Radio" };
const SOURCE_SUB = { spotify: "Spotify Connect", bluetooth: "Bluetooth", radio: "Radio" };
const CONTROLLABLE = ["light", "switch", "fan", "input_boolean"];
const fmt = (ms) => {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

class NebulaPanel extends HTMLElement {
  constructor() {
    super();
    // HA sets .hass *before* this element is attached, so the shadow root must
    // exist from the start (creating it in connectedCallback used to wipe what
    // _init() had drawn and leave the page stuck on "Loading…").
    this.attachShadow({ mode: "open" });
    this._tab = "home";
    this._room = null;
    this._media = {};
    this._panelOnline = false;
    this._drag = null;
    this._sig = "";
    this.shadowRoot.addEventListener("click", (e) => this._onClick(e));
    this.shadowRoot.addEventListener("pointerdown", (e) => this._onPointerDown(e));
    this.shadowRoot.addEventListener("input", (e) => this._onInput(e));
    this.shadowRoot.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this._picking) { this._picking = false; this._schedule(true); }
    });
  }

  // ------------------------------------------------------------ HA plumbing

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._init();
    else this._schedule();
  }
  set narrow(v) {
    if (this._narrow === v) return;
    this._narrow = v;
    this._schedule(true);
  }

  connectedCallback() {
    if (!this._hass) this.shadowRoot.innerHTML = `<style>${CSS}</style><div class="loading">Loading…</div>`;
    this._tick = setInterval(() => this._advanceProgress(), 1000);
    if (this._setup !== undefined) this._loadSetup(); // back from another page: a step may be done now
    if (this._cam) this._camLoad();
  }
  disconnectedCallback() {
    clearInterval(this._tick);
    this._unsub?.then((u) => u()).catch(() => {});
    this._unsub = null;
    this._camStop();
  }

  _init() {
    this._loadSetup();
    const q = new URLSearchParams(location.search);
    if (q.get("session") && q.get("pin")) {
      this._pair = { session: q.get("session"), pin: q.get("pin"), name: q.get("name") || "Nebula panel", state: "ask" };
    }
    if (q.has("cameras")) { this._tab = "settings"; this._camOpen(); } // the panel's "Add cameras" QR
    this._unsub = this._hass.connection
      .subscribeMessage((ev) => this._onEvent(ev), {
        type: "nebula/subscribe", client: "app", name: `${this._hass.user?.name || "Someone"} · Home Assistant`,
      })
      .catch((err) => { this._subError = err?.message || "Nebula isn't set up"; this._schedule(true); });
    this._schedule(true);
  }

  _onEvent(ev) {
    if (ev.type === "snapshot") {
      if (ev.media && Object.keys(ev.media).length) this._setMedia(ev.media);
      this._panelOnline = !!ev.panel_connected;
      this._spotify = ev.spotify;
    } else if (ev.type === "media") {
      this._setMedia(ev.media || {});
    } else if (ev.type === "panel_status") {
      this._panelOnline = !!ev.connected;
    } else return;
    this._schedule(true);
  }
  _setMedia(m) {
    this._media = m;
    this._mediaAt = Date.now();
  }

  // Only re-render when something on screen changed: HA pushes .hass on every
  // state change in the house, and a full redraw would also cancel slider drags.
  _schedule(force = false) {
    if (this._raf) return;
    this._raf = requestAnimationFrame(() => {
      this._raf = null;
      if (this._drag || (this._picking && !force)) return;
      const sig = this._signature();
      if (!force && sig === this._sig) return;
      this._sig = sig;
      this._render();
    });
  }
  _signature() {
    const st = this._hass.states;
    let s = `${this._narrow}|${this._hass.themes?.darkMode}|`;
    for (const id in st) {
      const d = id.split(".")[0];
      if (CONTROLLABLE.includes(d) || d === "scene" || d === "media_player") {
        const a = st[id].attributes;
        s += `${id}=${st[id].state}/${a.brightness ?? ""}/${a.volume_level ?? ""}/${a.source ?? ""}/${a.media_title ?? ""};`;
      }
    }
    return s;
  }

  _call(domain, service, entity_id, data = {}) {
    return this._hass.callWS({ type: "nebula/call", domain, service, target: entity_id ? { entity_id } : undefined, data });
  }
  _panel(action, data = {}) {
    return this._hass.callWS({ type: "nebula/call", domain: "panel", service: action, data });
  }

  // --------------------------------------------------------------- data

  get _dark() { return this._hass.themes?.darkMode ?? true; }

  _areas() {
    const st = this._hass.states;
    const ents = this._hass.entities || {};
    const devs = this._hass.devices || {};
    const areas = Object.values(this._hass.areas || {}).map((a) => ({ id: a.area_id, name: a.name, ents: [] }));
    const byId = Object.fromEntries(areas.map((a) => [a.id, a]));
    for (const id in st) {
      const reg = ents[id];
      if (!reg || reg.hidden || reg.entity_category) continue;
      const area = reg.area_id || devs[reg.device_id]?.area_id;
      if (area && byId[area]) byId[area].ents.push(st[id]);
    }
    return areas
      .filter((a) => a.ents.some((e) => CONTROLLABLE.includes(e.entity_id.split(".")[0])))
      .sort((a, b) => a.name.localeCompare(b.name));
  }
  _lights(ents) { return ents.filter((e) => e.entity_id.startsWith("light.")); }
  _name(e) { return e.attributes.friendly_name || e.entity_id; }
  _shortName(e, area) {
    const n = this._name(e);
    return area && n.toLowerCase().startsWith(area.toLowerCase() + " ") ? n.slice(area.length + 1) : n;
  }
  _scenes() {
    return Object.values(this._hass.states).filter((e) => e.entity_id.startsWith("scene.")).slice(0, 8);
  }
  _voidId() {
    const saved = localStorage.getItem("nebula.voidEntity");
    if (saved && this._hass.states[saved]) return saved;
    return this._hass.states["media_player.the_void"] ? "media_player.the_void" : null;
  }
  // Nebula's own player. Its name differs between installs, so it's looked up.
  _ownPlayer() {
    return Object.keys(this._hass.entities || {}).find((id) => id.startsWith("media_player.") && this._hass.entities[id].platform === "nebula") || "media_player.nebula";
  }
  _players() {
    const own = this._ownPlayer();
    return Object.values(this._hass.states)
      .filter((e) => e.entity_id.startsWith("media_player.") && e.entity_id !== own && e.state !== "unavailable")
      .sort((a, b) => this._name(a).localeCompare(this._name(b)));
  }
  _pos() {
    const t = this._media.track || {};
    const p = (t.positionMs || 0) + (this._media.playing && !t.live ? Date.now() - (this._mediaAt || Date.now()) : 0);
    return Math.min(p, t.durationMs || p);
  }

  // --------------------------------------------------------------- render

  _render() {
    const root = this.shadowRoot;
    const scroll = root.querySelector(".main")?.scrollTop || 0;
    let body;
    if (this._pair) body = this._pairView();
    else if (this._subError && !this._hass.states[this._ownPlayer()]) body = `<div class="pad">${this._title("Nebula isn't ready", esc(this._subError))}</div>`;
    else body = this._narrow ? this._phone() : this._desktop();
    root.innerHTML = `<style>${CSS}</style><div class="app ${this._dark ? "dark" : "light"} ${this._narrow ? "narrow" : "wide"}">${SPIRAL}${body}</div>`;
    const main = root.querySelector(".main");
    if (main) main.scrollTop = scroll;
  }

  _menuBtn() {
    return `<button class="round menu" data-act="menu" aria-label="Home Assistant menu">${ic("menu", 20)}</button>`;
  }

  _desktop() {
    const tabs = TABS.map(([id, t, i]) => `<button class="chip ${this._tab === id ? "sel" : ""}" data-tab="${id}">${ic(i, 17)}${t}</button>`).join("");
    const home = esc(this._hass.config?.location_name || "Home");
    return `<div class="main pad-wide">
      <div class="topnav">
        <div class="brand">${GLYPH}<div><b>${home}</b><small>Nebula · panel ${this._panelOnline ? "online" : "offline"}</small></div></div>
        <div class="tabs">${tabs}</div><span class="grow"></span>
        ${this._stepsLeft() ? `<button class="ghost finish" data-act="setup" aria-label="Finish setup, ${this._leftText()}">${ic("list", 16)}<span>Finish setup</span><i class="count">${this._stepsLeft()}</i></button>` : ""}
        <button class="ghost" data-act="voice">${ic("mic", 16)}Ask Nebula</button>
      </div>
      ${this._tabBody(true)}</div>`;
  }

  _phone() {
    const dock = TABS.map(([id, t, i]) => `<button class="${this._tab === id ? "sel" : ""}" data-tab="${id}">${ic(i, 20)}<span>${t}</span>${id === "settings" && this._stepsLeft() ? `<i class="count" aria-label="${this._leftText()}">${this._stepsLeft()}</i>` : ""}</button>`).join("");
    const t = this._media.track || {};
    const mini = this._tab !== "music" && (this._media.playing || t.title)
      ? `<div class="mini" data-tab="music">${this._art(44, 10)}<div class="grow col"><b>${esc(t.title || "Nothing playing")}</b><small>${esc(t.artist || "")}${t.artist ? " · " : ""}${esc(this._media.name || "Nebula")}</small></div>
         <button class="playbtn sm" data-act="playpause" aria-label="${this._media.playing ? "Pause" : "Play"}">${ic(this._media.playing ? "pause" : "play", 16)}</button></div>`
      : "";
    return `${this._menuBtn()}<div class="main pad-phone">${this._tabBody(false)}</div>${mini}<nav class="dock">${dock}</nav>`;
  }

  _tabBody(wide) {
    switch (this._tab) {
      case "music": return this._music(wide);
      case "sessions": return this._sessions(wide);
      case "settings": return this._settings(wide);
      default: return this._room ? this._roomView() : this._home(wide);
    }
  }

  _title(t, sub = "", size = 32) {
    return `<div class="title"><h1 style="font-size:${size}px">${t}</h1>${sub ? `<p>${sub}</p>` : ""}</div>`;
  }
  _greeting() {
    const h = new Date().getHours();
    const part = h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
    const name = this._hass.user?.name || "";
    return name ? `${part}, ${esc(name)}` : part;
  }

  // ---- Home

  _home(wide) {
    const areas = this._areas();
    const lightsOn = Object.values(this._hass.states).filter((e) => e.entity_id.startsWith("light.") && e.state === "on").length;
    const scenes = this._scenes();
    const tiles = areas.map((a) => {
      const ls = this._lights(a.ents);
      const on = ls.filter((l) => l.state === "on").length;
      const anyOn = on > 0 || a.ents.some((e) => CONTROLLABLE.includes(e.entity_id.split(".")[0]) && e.state === "on");
      const sub = ls.length ? (on ? `${on} light${on > 1 ? "s" : ""} on` : "Off") : anyOn ? "On" : "Off";
      return `<div class="tile ${anyOn ? "on" : ""}" data-room="${a.id}" role="button" tabindex="0">
        <div class="row between"><span class="tico">${ic("bulb", 24)}</span>
        <button class="pwr" data-area-power="${a.id}" aria-label="Turn ${esc(a.name)} ${anyOn ? "off" : "on"}">${ic("power", 18, 2)}</button></div>
        <div class="col"><b>${esc(a.name)}</b><small>${sub}</small></div></div>`;
    }).join("");
    const left = `${this._title(this._greeting(), `${lightsOn} light${lightsOn === 1 ? "" : "s"} on`)}
      ${scenes.length ? `<section><span class="lab">Scenes</span><div class="chips">${scenes.map((s) => `<button class="chip" data-scene="${s.entity_id}">${esc(this._name(s))}</button>`).join("")}</div></section>` : ""}
      <section><span class="lab">Rooms</span><div class="tiles">${tiles || `<p class="sec">No rooms with lights yet. Assign lights to areas in Home Assistant.</p>`}</div></section>`;
    if (!wide) return `<div class="col gap24">${this._welcome()}${left}</div>`;
    return `${this._welcome()}<div class="split"><div class="col gap24 grow">${left}</div><aside class="side col gap10">${this._sidePlayer()}</aside></div>`;
  }

  _art(size, r = 12) {
    const url = this._media.track?.artUrl;
    return url
      ? `<img class="art" alt="" src="${esc(url)}" style="width:${size}px;height:${size}px;border-radius:${r}px">`
      : `<div class="art ph" style="width:${size}px;height:${size}px;border-radius:${r}px">${ic("music", size / 2.6)}</div>`;
  }

  _sidePlayer() {
    const m = this._media, t = m.track || {};
    const vol = m.volume ?? 0;
    return `<span class="lab">Playing now</span>
      <div class="card col gap12 pad14">
        <div class="row gap12">${this._art(72, 10)}<div class="col grow"><span class="src">${m.source === "spotify" ? SPOT : ""}${esc(SOURCE_NAME[m.source] || m.source || "Nebula")}</span><b class="t17">${esc(t.title || "Nothing playing")}</b><small>${esc(t.artist || "")}</small></div></div>
        ${m.track?.durationMs ? this._progressBar() : ""}
        <div class="row around">
          <button class="icon" data-act="prev" aria-label="Previous">${ic("prev", 24)}</button>
          <button class="playbtn" style="--s:56px" data-act="playpause" aria-label="${m.playing ? "Pause" : "Play"}">${ic(m.playing ? "pause" : "play", 22)}</button>
          <button class="icon" data-act="next" aria-label="Next">${ic("next", 24)}</button>
        </div>
        <div class="row gap10 sec">${ic("vol", 16)}${this._slider("vol", vol, "var(--tx)", 5)}<span class="num">${vol}</span></div>
      </div>
      ${this._zonesBlock(false)}`;
  }

  _progressBar() {
    const t = this._media.track || {};
    const pct = t.durationMs ? (this._pos() / t.durationMs) * 100 : 0;
    return `<div class="col gap2"><div class="bar prog"><i style="width:${pct}%"></i><em style="left:${pct}%"></em></div>
      <div class="row between times"><span data-pos>${fmt(this._pos())}</span><span data-rem>${t.durationMs ? "−" + fmt(t.durationMs - this._pos()) : ""}</span></div></div>`;
  }
  _advanceProgress() {
    const t = this._media.track || {};
    if (!this._media.playing || !t.durationMs || this._drag) return;
    const pct = (this._pos() / t.durationMs) * 100;
    this.shadowRoot.querySelectorAll(".prog").forEach((b) => {
      b.querySelector("i").style.width = pct + "%";
      b.querySelector("em").style.left = pct + "%";
    });
    this.shadowRoot.querySelectorAll("[data-pos]").forEach((e) => (e.textContent = fmt(this._pos())));
    this.shadowRoot.querySelectorAll("[data-rem]").forEach((e) => (e.textContent = "−" + fmt(t.durationMs - this._pos())));
  }

  _slider(key, pct, fill = "var(--icon)", h = 4) {
    return `<div class="bar slider" data-slider="${esc(key)}" role="slider" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(pct)}" tabindex="0" style="--h:${h}px"><i style="width:${pct}%;background:${fill}"></i></div>`;
  }

  // ---- Room detail

  _roomView() {
    const a = this._areas().find((x) => x.id === this._room);
    if (!a) { this._room = null; return this._home(!this._narrow); }
    const lights = this._lights(a.ents);
    const rows = lights.map((l) => {
      const on = l.state === "on";
      const pct = on ? Math.round(((l.attributes.brightness ?? 255) / 255) * 100) : 0;
      const rgb = l.attributes.rgb_color;
      const fill = on ? (rgb ? `rgb(${rgb.join(",")})` : "var(--acc)") : "transparent";
      return `<div class="lightrow ${on ? "on" : ""}" style="--fill:${fill}" data-light="${l.entity_id}" role="slider" tabindex="0" aria-label="${esc(this._name(l))}" aria-valuenow="${pct}">
        <i class="band" style="width:${pct}%"></i>
        <span class="lico">${ic("bulb", 22)}</span>
        <div class="col grow"><b>${esc(this._shortName(l, a.name))}</b><small>${on ? pct + "%" : "Off"}</small></div>
        <button class="pwr" data-toggle="${l.entity_id}" aria-label="Turn ${on ? "off" : "on"}">${ic("power", 18, 2)}</button></div>`;
    }).join("");
    const others = a.ents.filter((e) => !e.entity_id.startsWith("light.") && !e.entity_id.startsWith("sensor.") && !e.entity_id.startsWith("binary_sensor.")).slice(0, 12);
    const also = others.map((e) => {
      const d = e.entity_id.split(".")[0];
      const can = CONTROLLABLE.includes(d);
      return `<div class="nrow"><div class="col grow"><b>${esc(this._shortName(e, a.name))}</b><small>${esc(e.state)}</small></div>
        ${can ? `<button class="toggle ${e.state === "on" ? "on" : ""}" data-toggle="${e.entity_id}" aria-label="Toggle ${esc(this._name(e))}"><i></i></button>` : ""}</div>`;
    }).join("");
    return `<div class="col gap24 roomview">
      <button class="back" data-act="back">${ic("back", 22, 2.2)}Home</button>
      ${this._title(esc(a.name))}
      ${rows ? `<section><span class="lab">Lights · drag a row to dim</span><div class="col gap10">${rows}</div></section>` : ""}
      ${also ? `<section><span class="lab">Also here</span><div class="col gap8">${also}</div></section>` : ""}</div>`;
  }

  // ---- Music (Control4-style)

  _music(wide) {
    const m = this._media, t = m.track || {};
    const vol = m.volume ?? 0;
    const sub = [t.deviceName, SOURCE_SUB[m.source] || m.source].filter(Boolean).join(" · ") || "Nebula";
    const header = `<div class="row gap10"><div class="card speaker grow"><span class="ico">${ic("speaker", 20)}</span><div class="col grow"><b>${esc(m.name || "Nebula")}</b><small>${esc(sub)}</small></div></div>
      <button class="roomoff" data-act="roomoff" aria-label="Room off">${ic("power", 16, 2)}${wide ? "Room off" : ""}</button></div>`;
    const art = wide ? 150 : 104;
    const now = `<div class="card col gap12 pad14"><div class="row gap14">${this._art(art)}<div class="col grow gap4">
        <span class="src">${m.source === "spotify" ? SPOT : ""}${esc(SOURCE_NAME[m.source] || m.source || "")}</span>
        <b class="t22">${esc(t.title || "Nothing playing")}</b><span class="sec t14">${esc(t.artist || "")}</span><span class="lab2">${esc(t.album || "")}</span></div></div>
        ${t.durationMs ? this._progressBar() : ""}</div>`;
    const big = wide ? 72 : 64;
    const transport = `<div class="row between transport">
      <button class="icon ${m.shuffle ? "acc" : "mut"}" data-act="shuffle" aria-label="Shuffle" aria-pressed="${!!m.shuffle}">${ic("shuffle", 20)}</button>
      <button class="icon" data-act="prev" aria-label="Previous">${ic("prev", 28)}</button>
      <button class="playbtn" style="--s:${big}px" data-act="playpause" aria-label="${m.playing ? "Pause" : "Play"}">${ic(m.playing ? "pause" : "play", 28)}</button>
      <button class="icon" data-act="next" aria-label="Next">${ic("next", 28)}</button>
      <button class="icon mut" data-act="queue" aria-label="Up next">${ic("list", 20)}</button></div>`;
    const volume = `<div class="card row gap10 volcard">
      <button class="round" data-act="mute" aria-label="${vol ? "Mute" : "Unmute"}">${ic(vol ? "mute" : "vol", 18)}</button>
      <button class="round" data-act="voldown" aria-label="Volume down">${ic("minus", 18)}</button>
      ${this._slider("vol", vol, "var(--tx)", 6)}<span class="num t15">${vol}</span>
      <button class="round" data-act="volup" aria-label="Volume up">${ic("plus", 18)}</button></div>`;
    const left = `${header}${now}${transport}${volume}`;
    const right = `${this._zonesBlock(true)}${this._upNext(wide ? 4 : 3)}${this._listenTo()}`;
    if (!wide) return `<div class="col gap14">${left}<div class="col gap22">${right}</div></div>`;
    return `<div class="split music"><div class="col gap16 left">${left}</div><div class="col gap22 grow">${right}</div></div>`;
  }

  _zonesBlock(full) {
    const m = this._media;
    const vid = this._voidId();
    const v = vid && this._hass.states[vid];
    const voidOn = v && !["off", "standby", "unavailable"].includes(v.state);
    const n = 1 + (voidOn ? 1 : 0);
    const zone = (name, sub, pct, key, thisOne, removeKey) => `<div class="card zone ${thisOne ? "this" : ""}">
      <div class="row gap12"><span class="zi">${ic("speaker", 19)}</span><div class="col grow"><b>${esc(name)}</b><small>${esc(sub)}</small></div>
      ${thisOne ? `<small class="tag">This speaker</small>` : `<button class="icon mut sm" data-void-off="${removeKey}" aria-label="Turn ${esc(name)} off">${ic("x", 16)}</button>`}</div>
      <div class="row gap10 zv">${ic("vol", 16)}${this._slider(key, pct, thisOne ? "#FFFFFF" : "var(--icon)")}<span class="num">${Math.round(pct)}</span></div></div>`;
    return `<div class="col gap8"><div class="row between"><span class="lab">Playing in · ${n} room${n > 1 ? "s" : ""}</span>${n > 1 && full ? `<span class="link">Group volume</span>` : ""}</div>
      ${zone(m.name || "Nebula", this._media.track?.deviceName || "Nebula", m.volume ?? 0, "vol", true)}
      ${voidOn ? zone(this._name(v), [v.attributes.source, "The Void"].filter(Boolean).join(" · "), (v.attributes.volume_level ?? 0) * 100, "room:" + vid, false, vid) : ""}
      ${full && vid && !voidOn ? `<button class="dashed" data-void-on="${vid}">${ic("plus", 16, 2)}Add ${esc(this._name(v))}</button>` : ""}</div>`;
  }

  _upNext(n) {
    const q = (this._media.queue || []).slice(0, n);
    if (!q.length) return "";
    return `<section id="upnext" class="col gap4"><span class="lab">Up next</span>${q.map((t) => `<button class="qrow" data-jump="${esc(t.uri)}">
      ${t.artUrl ? `<img class="art" alt="" src="${esc(t.artUrl)}" style="width:44px;height:44px;border-radius:8px">` : `<div class="art ph" style="width:44px;height:44px;border-radius:8px">${ic("music", 16)}</div>`}
      <div class="col grow"><b>${esc(t.title)}</b><small>${esc(t.artist)}</small></div><span class="mut">${ic("play", 14)}</span></button>`).join("")}</section>`;
  }

  _listenTo() {
    const m = this._media;
    const vid = this._voidId();
    const chip = (id, label, icon, sel) => `<button class="chip ${sel ? "sel" : ""}" data-source="${id}">${icon}${label}</button>`;
    return `<section><span class="lab">Listen to</span><div class="chips wrap">
      ${chip("spotify", "Spotify", SPOT, m.source === "spotify")}
      ${chip("bluetooth", "Bluetooth", ic("bt", 16), m.source === "bluetooth")}
      ${chip("radio", "Radio", ic("radio", 16), m.source === "radio")}
      ${vid ? chip("void", "The Void", ic("tv", 16), false) : ""}</div></section>`;
  }

  // ---- Sessions

  // Same rule as the iOS app (SessionsStore): the players you chose while
  // they're on, plus anything playing. Chosen per browser/device.
  _isOn(p) { return !["off", "standby", "idle", "unavailable", "unknown"].includes(p.state); }
  get _chosen() {
    if (!this._chosenSet) {
      const raw = localStorage.getItem("nebula.sessions");
      const vid = this._voidId();
      this._chosenSet = new Set(raw != null ? raw.split(",").filter(Boolean) : vid ? [vid] : []);
    }
    return this._chosenSet;
  }
  _saveChosen() { localStorage.setItem("nebula.sessions", [...this._chosen].sort().join(",")); }
  _visibleSessions() {
    return this._players()
      .filter((p) => (this._chosen.has(p.entity_id) && this._isOn(p)) || p.state === "playing")
      .sort((a, b) => (b.state === "playing") - (a.state === "playing") || this._name(a).localeCompare(this._name(b)));
  }
  _origin(p) {
    const plat = this._hass.entities?.[p.entity_id]?.platform || "";
    const nice = { music_assistant: "Music Assistant queue", control4: "Control4", roku: "Roku", apple_tv: "Apple TV",
      spotify: "Spotify", cast: "Google Cast", sonos: "Sonos", denonavr: "Denon", nebula: "Nebula" }[plat];
    return nice || (plat ? plat.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : p.attributes.app_name || "");
  }

  _sessions(wide) {
    const ps = this._visibleSessions();
    const rows = ps.map((p) => {
      const on = this._isOn(p);
      const a = p.attributes;
      const sub = [a.media_title, a.source, p.state].filter(Boolean)[0];
      const vol = a.volume_level != null ? a.volume_level * 100 : null;
      return `<div class="card session ${on ? "on" : ""}"><div class="row gap12"><span class="zi">${ic("tv", 20)}</span>
        <div class="col grow"><b>${esc(this._name(p))}</b><small>${esc(sub)}</small></div>
        <button class="pwr" data-power="${p.entity_id}" data-on="${on}" aria-label="Turn ${esc(this._name(p))} ${on ? "off" : "on"}">${ic("power", 18, 2)}</button></div>
        ${on && vol != null ? `<div class="row gap10 zv">${ic("vol", 16)}${this._slider("room:" + p.entity_id, vol, "#FFFFFF")}<span class="num">${Math.round(vol)}</span></div>` : ""}</div>`;
    }).join("");
    const playing = ps.filter((p) => p.state === "playing").length;
    const n = this._chosen.size;
    const empty = n
      ? `<p class="sec">Nothing on right now.</p>`
      : `<p class="sec">No players chosen yet. Choose the TVs, receivers and rooms you want here.</p>`;
    return `<div class="col gap22">${this._title("Sessions", `${playing} playing · ${n} player${n === 1 ? "" : "s"} chosen`)}
      <div class="row gap10">${ps.length ? `<button class="pill red" data-act="alloff">${ic("power", 16, 2)}Power off all</button>` : ""}
      <button class="ghost tall" data-act="pick">${ic("sliders", 16, 2)}Choose players</button></div>
      <div class="${wide ? "grid3" : "col"} gap10">${rows || empty}</div>
      ${rows ? `<small>Shows the players you chose while they're on, plus anything that starts playing.</small>` : ""}</div>
      ${this._picking ? this._picker() : ""}`;
  }

  _picker() {
    const q = (this._pickQuery || "").toLowerCase();
    const rows = this._players().map((p) => {
      const on = this._chosen.has(p.entity_id);
      const origin = this._origin(p);
      const hay = `${this._name(p)} ${origin} ${p.entity_id}`.toLowerCase();
      return `<button class="pick" role="checkbox" aria-checked="${on}" data-pick="${p.entity_id}" data-hay="${esc(hay)}" ${q && !hay.includes(q) ? "hidden" : ""}>
        <span class="box ${on ? "on" : ""}">${on ? ic("check", 16, 2.6) : ""}</span>
        <span class="col grow"><b>${esc(this._name(p))}</b><small>${esc([origin, p.entity_id].filter(Boolean).join(" · "))}</small></span>
        ${p.state === "playing" ? `<span class="playing">Playing</span>` : ""}</button>`;
    }).join("");
    return `<div class="scrim" data-act="pickdone"></div>
      <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="pick-title">
        <div class="col gap6 sheethead">
          <div class="row"><h2 id="pick-title" class="grow">Choose players</h2><button class="icon mut sm" data-act="pickdone" aria-label="Close">${ic("x", 20)}</button></div>
          <small>Sessions shows these while they're on. Anything playing shows up either way.</small>
          <input class="search" type="search" placeholder="Search players" aria-label="Search players" value="${esc(this._pickQuery || "")}">
        </div>
        <div class="picklist">${rows}</div>
        <div class="row sheetfoot"><small class="grow">${this._chosen.size} chosen</small><button class="pill" data-act="pickdone">Done</button></div>
      </div>`;
  }

  _onInput(e) {
    if (!e.target.classList.contains("search")) return;
    this._pickQuery = e.target.value;
    const q = this._pickQuery.toLowerCase();
    this.shadowRoot.querySelectorAll("[data-pick]").forEach((r) => (r.hidden = !!q && !r.dataset.hay.includes(q)));
  }

  // ---- Settings

  _settings() {
    if (this._cam) return this._camerasView();
    if (this._rep) return this._reportsView();
    const sp = this._spotify || {};
    const nrow = (icon, t, s, attrs) => `<a class="nrow" ${attrs}><span class="ico">${ic(icon, 22)}</span><div class="col grow"><b>${t}</b>${s ? `<small>${s}</small>` : ""}</div><span class="mut">${ic("chev", 16)}</span></a>`;
    const code = this._code;
    const pairCard = `<div class="card col gap12 pad16" id="paircode">
      <div class="row gap12"><span class="ico">${ic("cast", 22)}</span><div class="col grow"><b>Pair a phone or panel</b><small>Scan with the phone's camera, or type the 6 digits in the Nebula app</small></div></div>
      ${code?.pin ? `<img class="qr" alt="Pairing QR code" src="${esc(code.qr)}"><p class="code">${esc(code.pin)}</p><small class="sec center">Valid about ${code.mins} min, single use.</small>` : ""}
      ${code?.error ? `<p class="err">Couldn't get a code: ${esc(code.error)}</p>` : ""}
      <div><button class="pill" data-act="code">${code?.pin ? "New code" : "Get a pairing code"}</button></div></div>`;
    return `<div class="col gap24 settings">${this._title("Settings")}${this._setupCard()}
      <section class="col gap10"><span class="lab">Pairing</span>${pairCard}</section>
      <section class="col gap10"><span class="lab">Nebula</span>
        ${nrow("speaker", "Panel", this._panelOnline ? "Online" : "Offline", 'href="/config/integrations/integration/nebula"')}
        ${nrow("music", "Spotify", sp.linked ? "Linked" : sp.configured ? "Not linked" : "Not set up", 'href="/config/integrations/integration/nebula"')}
        ${this._setup && !this._stepsLeft() ? `<button class="nrow" data-act="checklist" aria-expanded="${!!this._showSetup}"><span class="ico">${ic("list", 22)}</span><div class="col grow"><b>Setup checklist</b><small>${this._setup.total} of ${this._setup.total} done</small></div><span class="mut">${ic(this._showSetup ? "down" : "chev", 16)}</span></button>` : ""}
        ${this._hass.user?.is_admin ? `<button class="nrow" data-act="cameras"><span class="ico">${ic("cam", 22)}</span><div class="col grow"><b>Cameras</b><small>${esc(this._setup?.items.find((i) => i.id === "cameras")?.detail || "Connect cameras and choose what panels show")}</small></div><span class="mut">${ic("chev", 16)}</span></button>` : ""}
        ${this._hass.user?.is_admin && this._reports ? `<button class="nrow" data-rep="open"><span class="ico">${ic("alert", 22)}</span><div class="col grow"><b>Reports</b><small>${this._reports.length ? `${this._reports.length} from your panels` : "Crash and problem reports from your panels"}</small></div><span class="mut">${ic("chev", 16)}</span></button>` : ""}
        ${nrow("server", "Integration settings", "Devices, options and updates", 'href="/config/integrations/integration/nebula"')}</section>
      <section class="col gap10"><span class="lab">About</span>
        <div class="nrow"><div class="col grow"><b>Home Assistant</b><small>${esc(this._hass.config?.version || "")}</small></div></div>
        <div class="nrow"><div class="col grow"><b>Signed in as</b><small>${esc(this._hass.user?.name || "")}</small></div></div></section></div>`;
  }

  // ---- Reports people sent from their panel (nebula/reports): read, download, delete. They go nowhere from here.

  async _repLoad(req = {}) {
    try { this._reports = (await this._hass.callWS({ type: "nebula/reports", ...req })).reports || []; if (this._rep) this._rep.err = null; } catch (err) {
      if (this._rep) this._rep.err = err?.message || "Couldn't read the reports"; else this._reports = null; // Nebula itself hasn't restarted yet
    }
    this._schedule(true);
  }
  _repClose() { if (this._rep?.pic) URL.revokeObjectURL(this._rep.pic); this._rep = null; }
  async _repClick(what, id) {
    if (what === "open") { this._rep = {}; this._repLoad(); }
    if (what === "close") this._repClose();
    if (what === "back") { this._repClose(); this._rep = {}; }
    if (what === "show") {
      const rep = (this._rep = { id });
      if (this._reports.find((r) => r.id === id)?.picture) this._hass.fetchWithAuth(`/api/nebula/report_picture/${id}`)
        .then(async (res) => { if (!res.ok) throw 0; const url = URL.createObjectURL(await res.blob()); if (this._rep === rep) rep.pic = url; else URL.revokeObjectURL(url); })
        .catch(() => { rep.nopic = true; }).then(() => this._schedule(true));
    }
    if (what === "sure") this._rep.sure = true;
    if (what === "delete") { this._repClose(); this._rep = {}; await this._repLoad({ type: "nebula/reports/delete", report: id }); }
    if (what === "text") {
      const r = this._reports.find((x) => x.id === id), a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([this._repLines(r).map(([k, v]) => `${k}: ${v.includes("\n") ? `\n${v}` : v}`).join("\n") + "\n"], { type: "text/plain" }));
      a.download = `nebula-report-${new Date(r.at).toISOString().slice(0, 16).replace(/[:T]/g, "-")}.txt`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    }
    this._schedule(true);
  }
  _repTitle(r) {
    const kind = { closed: "Nebula closed by itself", froze: "Nebula stopped responding", part: "The Spotify speaker restarted" }[r.kind];
    return kind || (r.kind === "rating" ? `${r.stars} star${r.stars === "1" ? "" : "s"}` : [r.area, r.text].filter(Boolean).join(": ") || "Problem");
  }
  _repWhen(ms) { return new Date(ms).toLocaleString(this._hass.locale?.language, { dateStyle: "medium", timeStyle: "short" }); }
  _repLines(r) {
    const names = { did: "They were", area: "About", text: "Their words", stars: "Stars", doing: "On the display", steps: "Last steps", error: "Error", where: "Where in the app", app: "App", assist: "Nebula Assist build", os: "System", model: "Model", serial: "Serial number", up: "Running for", memory: "Memory", free: "Free storage" };
    return [["What happened", this._repTitle(r)], ["When", this._repWhen(r.at)], ...Object.keys(names).filter((k) => r[k]).map((k) => [names[k], String(r[k])])];
  }
  _reportsView() {
    const rep = this._rep, r = rep.id && this._reports?.find((x) => x.id === rep.id);
    const err = rep.err ? `<p class="err">${esc(rep.err)}</p>` : "";
    if (!r) {
      const icon = { rating: "star", bug: "alert" };
      const rows = (this._reports || []).map((x) => `<button class="nrow" data-rep="show" data-value="${x.id}"><span class="ico">${ic(icon[x.kind] || "power", 22)}</span><div class="col grow"><b class="cut">${esc(this._repTitle(x))}</b><small>${[this._repWhen(x.at), esc(x.app || ""), x.picture ? "with a picture" : ""].filter(Boolean).join(" · ")}</small></div><span class="mut">${ic("chev", 16)}</span></button>`).join("");
      return `<div class="col gap18 settings"><button class="back" data-rep="close">${ic("back", 22, 2.2)}Settings</button>${this._title("Reports", "What people sent from your panels. It stays in this Home Assistant.")}${err}
        <div class="col gap10">${rows || `<p class="sec">Nothing yet. Reports sent from a panel show up here.</p>`}</div></div>`;
    }
    const pic = r.picture ? (rep.pic ? `<img class="reppic" alt="Picture of the panel's screen" src="${rep.pic}">` : `<p class="sec">${rep.nopic ? "The picture couldn't be loaded." : "Loading the picture…"}</p>`) : "";
    const del = rep.sure ? `<button class="pill red" data-rep="delete" data-value="${r.id}">Yes, delete it</button>` : `<button class="pill neu" data-rep="sure">Delete</button>`;
    return `<div class="col gap18 settings"><button class="back" data-rep="back">${ic("back", 22, 2.2)}Reports</button><h2>${esc(this._repTitle(r))}</h2>${err}
      <div class="row gap10"><button class="pill" data-rep="text" data-value="${r.id}">Download</button>${del}</div>${pic}
      <div class="card replines">${this._repLines(r).slice(1).map(([k, v]) => `<div><small>${k}</small><span>${esc(v)}</span></div>`).join("")}</div></div>`;
  }

  // ---- Setup checklist (nebula/setup_status) — shown until everything required is done

  async _loadSetup() {
    if (!this._hass.user?.is_admin) return;
    this._repLoad();
    try { this._setup = await this._hass.callWS({ type: "nebula/setup_status" }); } catch (_) { this._setup = null; }
    this._schedule(true);
  }

  async _setupAction(action) {
    this._setupBusy = action; this._setupErr = null; this._schedule(true);
    try {
      const res = await this._hass.callWS({ type: "nebula/setup_action", action });
      this._setup = res;
      if (!res.ok) this._setupErr = res.problem || "Couldn't do that here. Open the integration to finish it.";
    } catch (err) { this._setupErr = err?.message || "Something went wrong"; }
    this._setupBusy = null; this._schedule(true);
  }

  _stepsLeft() { return this._setup ? this._setup.total - this._setup.done : 0; }
  _leftText() { return `${this._stepsLeft()} step${this._stepsLeft() === 1 ? "" : "s"} left`; }
  _nextStep() { return this._setup?.items.find((i) => i.required && i.state !== "ok"); }

  // Home's banner. "nebula.welcome" in this browser: "open" (setup seen unfinished),
  // "later" (Not now), "done" (saw it become ready). Never set = nothing to say.
  _welcome() {
    const st = this._setup;
    if (!st) return "";
    const seen = localStorage.getItem("nebula.welcome");
    const card = (title, text, buttons, bar = "") => `<section class="card welcome" aria-label="${title}">${MARK}
      <div class="col grow gap8"><h2>${title}</h2><p>${text}</p>${bar}</div><div class="wbtns">${buttons}</div></section>`;
    if (!this._stepsLeft()) {
      if (seen !== "open" && seen !== "later") return "";
      return card("Nebula is ready", "Try asking: “What time is it?”",
        `<button class="pill" data-act="welcomepair">Pair a phone or panel</button><button class="link" data-act="welcomedone">Close</button>`);
    }
    if (!seen) localStorage.setItem("nebula.welcome", "open");
    else if (seen !== "open") return "";
    const next = this._nextStep();
    return card("Welcome to Nebula", `${st.done} of ${st.total} steps done.${next ? ` Next: <b>${esc(next.title)}</b>` : ""}`,
      `<button class="pill" data-act="setup">Continue setup</button><button class="link" data-act="welcomelater">Not now</button>`,
      `<div class="sbar"><div style="width:${Math.round((100 * st.done) / st.total)}%"></div></div>`);
  }

  _welcomeSet(value) {
    localStorage.setItem("nebula.welcome", value);
    this._schedule(true);
  }

  // Open Settings with this part of it on screen and focused.
  _openSettings(selector) {
    this._tab = "settings"; this._room = null;
    this._schedule(true);
    requestAnimationFrame(() => {
      const el = this.shadowRoot.querySelector(selector);
      const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
      el?.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "center" });
      (el?.querySelector("a, button") || el)?.focus({ preventScroll: true });
    });
  }

  _setupCard() {
    const st = this._setup;
    if (!st || (!this._stepsLeft() && !this._showSetup)) return "";
    const next = this._nextStep();
    const glyph = { ok: "check", missing: "x", attention: "warn", todo: "" };
    const label = { voice: "Create", speech: "Set up", assist: "Set up", ota: "Install", spotify: "Link", cameras: "Set up" };
    const opts = "/config/integrations/integration/nebula";
    const rows = st.items.map((i) => {
      let act = `<small class="sec">Done</small>`;
      if (i.state !== "ok") {
        const t = this._setupBusy === i.id ? "Working…" : label[i.id] || "Open";
        act = i.action === "page" ? `<button class="pill sm" data-act="${i.id}">${t}</button>` : i.action === "run" ? `<button class="pill sm" data-setup="${i.id}" ${this._setupBusy ? "disabled" : ""}>${t}</button>`
          : `<a class="pill sm" href="${esc(i.url || opts)}">${t}</a>`;
      }
      if (i.test) {
        const busy = this._setupBusy === "test_voice";
        act = `<button class="pill sm ${i.state === "ok" ? "neu" : ""}" data-setup="test_voice" ${this._setupBusy ? "disabled" : ""}>${busy ? "Testing…" : i.tested ? "Test again" : "Test voice"}</button>`;
      }
      // Browsers only allow the microphone on a secure (https) page.
      const note = i.id === "speech" && !window.isSecureContext
        ? `<small>The microphone doesn't work in a browser over http. Use a panel or the phone app.</small>` : "";
      const mark = i.slow ? "attention" : i.state;
      return `<div class="srow ${i === next ? "nextstep" : ""} ${i.test ? "tall" : ""}"><span class="sg ${mark}">${glyph[mark] ? ic(glyph[mark], 14, 3) : ""}</span>
        <div class="col grow"><b>${esc(i.title)}${i.required ? "" : " · optional"}</b><small>${esc(i.detail)}</small>${note}</div>${act}</div>`;
    }).join("");
    return `<section class="card setup"><div class="col gap10 pad16"><div class="row"><b class="grow big">${next ? "Finish setting up Nebula" : "Setup checklist"}</b><small class="sec">${st.done} of ${st.total} done</small></div>
      <div class="sbar"><div style="width:${Math.round((100 * st.done) / st.total)}%"></div></div>
      ${this._setupErr ? `<p class="err">${esc(this._setupErr)}</p>` : ""}</div>${rows}</section>`;
  }

  // ---- Cameras: pick a brand, connect it, choose cameras, test (nebula/camera_setup)

  _camOpen() {
    this._cam = { step: null, brand: null };
    this._tab = "settings"; this._room = null;
    this._camLoad(); this._schedule(true);
  }
  // Leaves nothing running: the connection check, a test in progress, and the pictures.
  _camStop() {
    const c = this._cam;
    if (!c) return;
    clearInterval(c.poll); clearInterval(c.clock); c.poll = c.clock = null;
    c.unsub?.then((u) => u()).catch(() => {}); c.unsub = null; c.wait = null;
    Object.values(c.pics || {}).forEach((p) => p.url && URL.revokeObjectURL(p.url)); c.pics = {};
  }
  async _camLoad(save) {
    const c = this._cam;
    try {
      const data = await this._hass.callWS({ type: "nebula/camera_setup", ...save });
      if (this._cam !== c) return false;
      const was = JSON.stringify(c.data);
      c.data = data; c.err = null;
      // Start where this home already is.
      if (!c.step) {
        if (data.cameras.some((x) => x.chosen)) c.step = "test";
        else if (data.cameras.length) c.step = "choose";
        else { c.brand = data.brands.find((b) => ["signin", "failed"].includes(b.state))?.id || null; c.step = c.brand ? "connect" : "brand"; }
      }
      if (c.step === "choose" && !c.ticked) c.ticked = new Set(data.cameras.filter((x) => x.chosen).map((x) => x.id));
      if (was === JSON.stringify(data) && !save) return true;
    } catch (err) { c.err = err?.message || "Couldn't read the camera setup"; this._schedule(true); return false; }
    this._schedule(true);
    return true;
  }
  _camGo(step, brand = this._cam.brand) {
    const c = this._cam;
    this._camStop();
    c.step = step; c.brand = brand; c.ticked = null; c.heard = null; c.confirmNone = false;
    // Connecting happens on Home Assistant's own pages, maybe in another tab: keep looking.
    if (step === "connect") c.poll = setInterval(() => this._camLoad(), 4000);
    this._camLoad(); this._schedule(true);
    requestAnimationFrame(() => { const m = this.shadowRoot.querySelector(".main"); if (m) m.scrollTop = 0; });
  }
  async _camClick(what, value) {
    const c = this._cam;
    switch (what) {
      case "close": this._camStop(); this._cam = null; if (location.search) history.replaceState(null, "", location.pathname); this._loadSetup(); return this._schedule(true);
      case "step": return this._camGo(value, null);
      case "brand": return this._camGo("connect", value);
      case "choose": return this._camGo("choose");
      case "tick": c.ticked.has(value) ? c.ticked.delete(value) : c.ticked.add(value); return this._schedule(true);
      case "save": { const n = c.ticked.size; if (await this._camLoad({ cameras: [...c.ticked] })) n ? this._camGo("test") : this._camClick("close"); return; }
      case "none":
        if (c.data.cameras.some((x) => x.chosen) && !c.confirmNone) { c.confirmNone = true; return this._schedule(true); }
        if (await this._camLoad({ none: true })) this._camClick("close");
        return;
      case "picture": return this._camPicture(value);
      case "listen": return this._camListen();
    }
  }

  async _camPicture(id) {
    const c = this._cam;
    if (c.pics?.[id]?.url) URL.revokeObjectURL(c.pics[id].url);
    c.pics = { ...c.pics, [id]: { busy: true } }; this._schedule(true);
    let pic = { note: "Couldn't get a picture. Check that the camera is online", bad: true };
    try {
      const res = await this._hass.fetchWithAuth(`/api/nebula/camera_snapshot/${id}`);
      const blob = res.ok && (await res.blob());
      const head = blob && new Uint8Array(await blob.slice(0, 2).arrayBuffer());
      if (head && head[0] === 0xff && head[1] === 0xd8) {
        pic = res.headers.get("X-Nebula-Fresh") === "0" ? { url: URL.createObjectURL(blob), note: "This is an older picture. The camera didn't send a new one" } : { url: URL.createObjectURL(blob), note: "Picture works" };
      } else if (res.ok || c.data.cameras.find((x) => x.id === id)?.brand === "nest") pic = { note: "This camera gives no still pictures. Watch it live on a panel instead" };
    } catch (_) { /* the note above says it */ }
    if (this._cam !== c || c.step !== "test") { if (pic.url) URL.revokeObjectURL(pic.url); return; }
    c.pics = { ...c.pics, [id]: pic }; this._schedule(true);
  }

  // Waits for a real ring or movement, long enough for Ring's once-a-minute check too.
  _camListen() {
    const c = this._cam;
    c.heard = null; c.wait = 90;
    const end = () => { clearInterval(c.clock); c.clock = null; c.wait = null; c.unsub?.then((u) => u()).catch(() => {}); c.unsub = null; this._schedule(true); };
    c.unsub = this._hass.connection.subscribeMessage((ev) => {
      if (ev.type !== "alert" || c.wait == null) return;
      c.heard = { ok: true, ...ev }; end();
    }, { type: "nebula/cameras" });
    c.unsub.catch(() => { c.heard = { ok: false }; end(); });
    c.clock = setInterval(() => {
      if (--c.wait > 0) { const el = this.shadowRoot.querySelector("[data-left]"); if (el) el.textContent = `${c.wait} s`; return; }
      c.heard = { ok: false }; end();
    }, 1000);
    this._schedule(true);
  }

  _camerasView() {
    const c = this._cam, data = c.data;
    const head = `<button class="back" data-cam="close">${ic("back", 22, 2.2)}Settings</button>${this._title("Cameras")}`;
    if (!data) return `<div class="col gap24 settings">${head}${c.err ? `<p class="err">${esc(c.err)}</p>` : `<p class="sec">Looking at what Home Assistant already has…</p>`}</div>`;
    const steps = [["brand", "Brand"], ["connect", "Connect"], ["choose", "Choose"], ["test", "Test"]];
    const at = steps.findIndex(([id]) => id === c.step);
    const can = { brand: true, connect: !!c.brand, choose: data.cameras.length > 0, test: data.cameras.some((x) => x.chosen) };
    const bar = `<ol class="csteps">${steps.map(([id, t], i) => `<li class="${i === at ? "now" : i < at ? "past" : ""}"><button data-cam="step" data-value="${id}" ${can[id] && i !== at && id !== "connect" ? "" : "disabled"} ${i === at ? 'aria-current="step"' : ""}><i>${i < at ? ic("check", 14, 3) : i + 1}</i>${t}</button></li>`).join("")}</ol>`;
    const body = { brand: () => this._camBrands(), connect: () => this._camConnect(), choose: () => this._camChoose(), test: () => this._camTest() }[c.step]();
    return `<div class="col gap18 settings cams">${head}${bar}${c.err ? `<p class="err">${esc(c.err)}</p>` : ""}${body}</div>`;
  }

  _camChip(b) {
    const t = { found: ["Found on your network", "good"], starting: ["Starting…", ""], signin: ["Sign in again", "warn"], failed: ["Not connecting", "warn"],
      connected: [b.video ? `${b.video} camera${b.video === 1 ? "" : "s"}` : "Connected", "good"] }[b.state];
    return t ? `<span class="cchip ${t[1]}">${t[0]}</span>` : "";
  }
  _camBrands() {
    const { brands, cameras } = this._cam.data;
    const rank = (b) => ({ signin: 0, failed: 0, found: 1 }[b.state] ?? 2);
    const stars = brands.filter((b) => b.star).sort((a, b) => rank(a) - rank(b));
    const card = (b) => `<button class="card cbrand" data-cam="brand" data-value="${b.id}"><span class="cstar">${ic("star", 18)}</span><b>${esc(b.name)}</b><small>${esc(b.effort)}</small>${this._camChip(b)}</button>`;
    const row = (b) => `<button class="nrow" data-cam="brand" data-value="${b.id}"><div class="col grow"><b>${esc(b.name)}</b><small>${esc(b.effort)}</small></div>${this._camChip(b)}<span class="mut">${ic("chev", 16)}</span></button>`;
    const none = this._cam.confirmNone ? `<p class="sec">Your panels will stop showing the cameras you chose. Nothing changes in Home Assistant.</p><div class="row gap10"><button class="pill red" data-cam="none">Yes, no cameras</button><button class="pill neu" data-cam="step" data-value="brand">Keep them</button></div>`
      : `<button class="link cnone" data-cam="none">I don't have cameras</button>`;
    return `<h2>Which brand do you have?</h2><div class="cbrands">${stars.map(card).join("")}</div>
      <div class="col gap10">${brands.filter((b) => !b.star).map(row).join("")}</div>
      ${cameras.length ? `<div><button class="pill" data-cam="choose">Choose from ${cameras.length} connected camera${cameras.length === 1 ? "" : "s"}</button></div>` : ""}${none}`;
  }

  _camConnect() {
    const b = this._cam.data.brands.find((x) => x.id === this._cam.brand);
    if (!b) return this._camBrands();
    const link = (url, label, cls = "") => `<a class="pill sm ${cls}" href="${esc(url)}" ${url.startsWith("/") ? "" : 'target="_blank" rel="noopener"'}>${esc(label)}</a>`;
    const box = (kind, title, text, act = "") => `<div class="card cbox ${kind}" role="status"><span class="sg ${kind}">${ic({ ok: "check", attention: "warn", missing: "x" }[kind], 14, 3)}</span><div class="col grow gap4"><b>${title}</b><small>${text}</small></div>${act}</div>`;
    const name = esc(b.name);
    const more = `<button class="link" data-cam="step" data-value="brand">Pick another brand</button>`;
    if (b.id !== "other" && b.state === "connected" && b.video) return `<h2>${name}</h2>${box("ok", `${name} is connected`, `${b.video} camera${b.video === 1 ? "" : "s"} with live video`, `<button class="pill sm" data-cam="choose">Choose cameras</button>`)}${more}`;
    const status = {
      signin: () => box("attention", `${name} needs you to sign in again`, "Home Assistant has the form ready. Your cameras come back by themselves", link("/config/integrations/dashboard", "Sign in")),
      failed: () => box("attention", `Home Assistant can't reach ${name}`, "It keeps trying. Its page says what went wrong", link(b.page, `Open ${b.name}`)),
      starting: () => box("attention", `${name} is starting`, "This page updates by itself"),
      connected: () => box("attention", `${name} is connected, but no camera has live video`, "Check the camera in its own app first. Some models never offer live video to Home Assistant", link(b.page, `Open ${b.name}`)),
      found: () => box("ok", `Home Assistant found ${name} on your network`, "Most of the work is done: just sign in"),
    }[b.id === "other" ? "" : b.state];
    if (["signin", "failed", "starting", "connected"].includes(b.state) && b.id !== "other") return `<h2>${name}</h2>${status()}${more}`;
    if (b.problem) return `<h2>${name}</h2>${box("missing", "One thing first", esc(b.problem), link("/config/updates", "Updates"))}${more}`;
    const list = b.steps.map((s, i) => {
      const done = b.id === "vivint" && b.installed && i === 1;
      return `<li class="card"><i>${done ? ic("check", 16, 3) : i + 1}</i><p class="grow">${esc(s.text)}</p>${done ? `<small class="sec">Installed</small>` : s.url ? link(s.url, s.label) : ""}</li>`;
    }).join("");
    return `<h2>${b.id === "other" ? "Another brand" : `Connect ${name}`}</h2>${status ? status() : ""}${b.note ? `<div class="card cnote">${esc(b.note)}</div>` : ""}
      <ol class="clist">${list}</ol>
      <p class="sec">You sign in on Home Assistant's own pages. Nebula never sees your camera password.</p>
      <p class="cwait" role="status"><span class="cdot"></span>${b.id === "other" && b.video ? `${b.video} connected.` : `Waiting for ${b.id === "other" ? "your camera" : name}. This page updates by itself.`}</p>
      ${b.id === "other" && b.video ? `<div><button class="pill" data-cam="choose">Choose cameras</button></div>` : ""}${more}`;
  }

  _camChoose() {
    const c = this._cam, on = c.ticked || new Set();
    const rows = c.data.cameras.map((x) => `<button class="pick" role="checkbox" aria-checked="${on.has(x.id)}" data-cam="tick" data-value="${esc(x.id)}">
      <span class="box ${on.has(x.id) ? "on" : ""}">${on.has(x.id) ? ic("check", 16, 3) : ""}</span><div class="col grow"><b>${esc(x.name)}</b><small>${esc([x.maker, x.doorbell && "Doorbell", x.battery && "Battery", !x.online && "Offline"].filter(Boolean).join(" · "))}</small></div></button>`).join("");
    return `<h2>Which cameras may panels show?</h2>
      <p class="sec">Anyone standing at a panel can watch these, so leave out rooms you'd rather keep private. Nebula saves no video or pictures.</p>
      <div class="card cpick">${rows}</div>
      <div class="row gap10 cfoot"><button class="pill" data-cam="save">${on.size ? `Show ${on.size} camera${on.size === 1 ? "" : "s"}` : "Show none"}</button><button class="link" data-cam="step" data-value="brand">Add another brand</button></div>`;
  }

  _camTest() {
    const c = this._cam, cams = c.data.cameras.filter((x) => x.chosen);
    const bell = cams.some((x) => x.doorbell);
    const rows = cams.map((x) => {
      const p = c.pics?.[x.id];
      return `<div class="srow ctest"><div class="cpic">${p?.url ? `<img alt="Picture from ${esc(x.name)}" src="${p.url}">` : ic("cam", 24)}</div>
        <div class="col grow"><b>${esc(x.name)}</b><small>${esc(p?.note || [x.maker, x.battery && "Battery", !x.online && "Offline"].filter(Boolean).join(" · "))}</small></div>
        <button class="pill sm neu" data-cam="picture" data-value="${esc(x.id)}" ${p?.busy ? "disabled" : ""}>${p?.busy ? "Asking…" : p ? "Again" : "Show a picture"}</button></div>`;
    }).join("");
    const h = c.heard;
    const what = { doorbell: "The doorbell rang", person: "Person seen", sound: "Sound heard" }[h?.kind] || "Motion seen";
    const brands = [...new Set(cams.map((x) => x.brand))].map((id) => c.data.brands.find((b) => b.id === id)).filter(Boolean);
    const tips = (list) => list.map((b) => `<div class="col gap4"><b>${b.id === "other" ? "Things to try" : esc(b.name)}</b><ul>${b.tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>`).join("");
    const result = c.wait != null ? `<p class="cwait" role="status"><span class="cdot"></span>Listening… <span data-left>${c.wait} s</span></p>`
      : h?.ok && h.late ? `<p class="cres warn" role="status"><b>${what} at ${esc(h.name)}, but it arrived late.</b> Ring's instant alerts aren't reaching Home Assistant, so doorbell rings won't show on panels yet.</p>${tips(brands.filter((b) => b.id === "ring"))}`
      : h?.ok ? `<p class="cres good" role="status"><b>${what} at ${esc(h.name)}.</b> Alerts work.</p>`
      : h ? `<p class="cres warn" role="status"><b>Nothing arrived in 90 seconds.</b></p>${tips(brands)}` : "";
    return `<h2>Do they work?</h2><div class="card setup">${rows}</div>
      <div class="card col gap12 pad16"><div class="col gap4"><b class="t17">Alerts</b><p class="sec">${bell ? "Press the button, then ring your doorbell or walk past a camera." : "Press the button, then walk past a camera."} Nebula waits up to 90 seconds.</p></div>
        ${result}<div><button class="pill ${h?.ok && !h.late ? "neu" : ""}" data-cam="listen" ${c.wait != null ? "disabled" : ""}>${h ? "Test again" : "Test alerts"}</button></div></div>
      <p class="sec">Motion popups are off until you turn them on at each panel: Cameras, then the gear.</p>
      <div class="row gap10 cfoot"><button class="pill" data-cam="close">Done</button><button class="link" data-cam="choose">Change cameras</button><button class="link" data-cam="step" data-value="brand">Add another brand</button></div>`;
  }

  // ---- Panel QR landing (?session&pin&name): confirm, then link via HA's relay

  _pairView() {
    const p = this._pair;
    const home = esc(this._hass.config?.location_name || "your home");
    const user = esc(this._hass.user?.name || "you");
    let mid;
    if (p.state === "done") {
      mid = `<span class="okcircle"><svg aria-hidden="true" width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></span>
        ${this._title(`${esc(p.name)} is linked`, "The panel finishes on its own in a few seconds. You can close this page.", 30)}
        <button class="pill wide" data-act="pairdone">Open Nebula</button>`;
    } else {
      const busy = p.state === "busy";
      mid = `${MARK}${this._title(`Link ${esc(p.name)}?`, `This panel will join <b>${home}</b> as ${user}. It can then show your rooms, control lights and play music.`, 30)}
        <div class="card row gap12 pad14"><span class="ico">${ic("speaker", 22)}</span><div class="col grow"><b>${esc(p.name)}</b><small>Code ${esc(p.pin.replace(/^(\d{3})(\d{3})$/, "$1 $2"))}</small></div></div>
        ${p.error ? `<p class="err">Couldn't link: ${esc(p.error)}. Scan the QR on the panel again and retry.</p>` : ""}
        <div class="col gap10"><button class="pill wide" data-act="pairlink" ${busy ? "disabled" : ""}>${busy ? "Linking…" : "Link panel"}</button>
        <button class="pill wide neu" data-act="pairdone">Not now</button></div>`;
    }
    return `${this._narrow ? this._menuBtn() : ""}<div class="main"><div class="pairwrap col gap18">${mid}</div></div>`;
  }

  // --------------------------------------------------------------- input

  _onClick(e) {
    const el = e.target.closest("[data-act],[data-setup],[data-cam],[data-rep],[data-pick],[data-tab],[data-room],[data-area-power],[data-toggle],[data-scene],[data-source],[data-jump],[data-power],[data-void-off],[data-void-on]");
    if (!el || this._suppressClick) return;
    const d = el.dataset;
    if (d.setup) return this._setupAction(d.setup);
    if (d.pick) {
      this._chosen.has(d.pick) ? this._chosen.delete(d.pick) : this._chosen.add(d.pick);
      this._saveChosen();
      return this._schedule(true);
    }
    if (d.areaPower) { e.stopPropagation(); return this._areaPower(d.areaPower); }
    if (d.toggle) { e.stopPropagation(); return this._toggle(d.toggle); }
    if (d.cam) return this._camClick(d.cam, d.value);
    if (d.rep) return this._repClick(d.rep, d.value);
    if (d.tab) { this._camStop(); this._cam = null; this._repClose(); this._tab = d.tab; this._room = null; return this._schedule(true); }
    if (d.room) { this._room = d.room; return this._schedule(true); }
    if (d.scene) return this._call("scene", "turn_on", d.scene);
    if (d.jump) return this._panel("queue_jump", { uri: d.jump });
    if (d.power) return this._call("media_player", d.on === "true" ? "turn_off" : "turn_on", d.power);
    if (d.voidOff) return this._call("media_player", "turn_off", d.voidOff);
    if (d.voidOn) return this._call("media_player", "turn_on", d.voidOn);
    if (d.source) {
      if (d.source === "void") {
        const vid = this._voidId();
        return vid && this._call("media_player", "turn_on", vid);
      }
      return this._panel("source", { value: d.source });
    }
    const m = this._media;
    const vol = m.volume ?? 0;
    switch (d.act) {
      case "menu": return this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true }));
      case "back": this._room = null; return this._schedule(true);
      case "voice":
        if (this._panelOnline) return this._panel("voice_start");
        // No panel to listen: open Home Assistant's own chat, which talks to Nebula.
        history.pushState(null, "", "/lovelace?conversation=1");
        return window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
      case "cameras": return this._camOpen();
      case "setup": this._camStop(); this._cam = null; return this._openSettings(".setup .nextstep");
      case "welcomelater": return this._welcomeSet("later");
      case "welcomedone": return this._welcomeSet("done");
      case "welcomepair": this._welcomeSet("done"); return this._openSettings("#paircode");
      case "checklist":
        this._showSetup = !this._showSetup;
        return this._showSetup ? this._openSettings(".setup") : this._schedule(true);
      case "playpause": return this._panel("transport", { value: m.playing ? "pause" : "play" });
      case "prev": return this._panel("transport", { value: "prev" });
      case "next": return this._panel("transport", { value: "next" });
      case "shuffle": return this._panel("shuffle", { value: !m.shuffle });
      case "queue": return this.shadowRoot.getElementById("upnext")?.scrollIntoView({ behavior: "smooth", block: "start" });
      case "roomoff": return this._panel("transport", { value: "pause" });
      case "voldown": return this._setVol(vol - 10);
      case "volup": return this._setVol(vol + 10);
      case "mute":
        if (vol) { this._preMute = vol; return this._setVol(0); }
        return this._setVol(this._preMute || 30);
      case "alloff":
        return this._visibleSessions().filter((p) => this._isOn(p))
          .forEach((p) => this._call("media_player", "turn_off", p.entity_id));
      case "pick": this._picking = true; this._pickQuery = ""; return this._schedule(true);
      case "pickdone": this._picking = false; return this._schedule(true);
      case "code": return this._getCode();
      case "pairlink": return this._pairLink();
      case "pairdone":
        this._pair = null;
        history.replaceState(null, "", location.pathname);
        return this._schedule(true);
    }
  }

  _setVol(v) {
    v = Math.max(0, Math.min(100, Math.round(v)));
    this._media = { ...this._media, volume: v };
    this._schedule(true);
    return this._panel("volume", { value: v });
  }
  _toggle(id) {
    const e = this._hass.states[id];
    const d = id.split(".")[0];
    this._call(CONTROLLABLE.includes(d) ? d : "homeassistant", e?.state === "on" ? "turn_off" : "turn_on", id);
  }
  _areaPower(areaId) {
    const a = this._areas().find((x) => x.id === areaId);
    if (!a) return;
    const ents = a.ents.filter((e) => CONTROLLABLE.includes(e.entity_id.split(".")[0]));
    const lights = this._lights(ents);
    const targets = lights.length ? lights : ents;
    const anyOn = targets.some((e) => e.state === "on");
    const byDomain = {};
    targets.forEach((e) => (byDomain[e.entity_id.split(".")[0]] ||= []).push(e.entity_id));
    for (const d in byDomain) this._call(d, anyOn ? "turn_off" : "turn_on", byDomain[d]);
  }

  // Drag-to-set for volume bars and light rows. A press that doesn't move is
  // a tap: on a light row that toggles the light, on a bar it jumps there.
  _onPointerDown(e) {
    const bar = e.target.closest("[data-slider],[data-light]");
    if (!bar || e.target.closest("button")) return;
    const rect = bar.getBoundingClientRect();
    const light = bar.dataset.light;
    const fillEl = light ? bar.querySelector(".band") : bar.querySelector("i");
    const pctAt = (x) => Math.max(0, Math.min(100, ((x - rect.left) / rect.width) * 100));
    this._drag = { x0: e.clientX, moved: false, pct: pctAt(e.clientX) };
    bar.setPointerCapture(e.pointerId);
    if (!light) fillEl.style.width = this._drag.pct + "%";
    const move = (ev) => {
      if (Math.abs(ev.clientX - this._drag.x0) > 6) this._drag.moved = true;
      if (light && !this._drag.moved) return;
      this._drag.pct = pctAt(ev.clientX);
      fillEl.style.width = this._drag.pct + "%";
      if (light) { bar.classList.add("on"); bar.querySelector("small").textContent = Math.round(this._drag.pct) + "%"; }
    };
    const up = () => {
      bar.removeEventListener("pointermove", move);
      bar.removeEventListener("pointerup", up);
      bar.removeEventListener("pointercancel", up);
      const { pct, moved } = this._drag;
      this._drag = null;
      this._suppressClick = true;
      setTimeout(() => (this._suppressClick = false), 0);
      if (light) {
        if (!moved) this._toggle(light);
        else if (pct < 3) this._call("light", "turn_off", light);
        else this._call("light", "turn_on", light, { brightness_pct: Math.round(pct) });
      } else {
        const key = bar.dataset.slider;
        if (key === "vol") this._setVol(pct);
        else if (key.startsWith("room:")) this._call("media_player", "volume_set", key.slice(5), { volume_level: Math.round(pct) / 100 });
      }
      this._schedule(true);
    };
    bar.addEventListener("pointermove", move);
    bar.addEventListener("pointerup", up);
    bar.addEventListener("pointercancel", up);
  }

  async _getCode() {
    try {
      const res = await this._hass.callWS({ type: "call_service", domain: "nebula", service: "pair_code", service_data: {}, return_response: true });
      const pin = res?.response?.pin;
      if (!pin) throw new Error(res?.response?.error || "no code returned");
      this._code = { pin, qr: res.response.qr, mins: Math.round((res.response.expires_in || 1800) / 60) };
    } catch (err) {
      this._code = { error: err?.message || "unknown error" };
    }
    this._schedule(true);
  }

  async _pairLink() {
    const p = this._pair;
    p.state = "busy"; p.error = null;
    this._schedule(true);
    try {
      const qs = new URLSearchParams({ session: p.session, pin: p.pin, name: p.name }).toString();
      await this._hass.callApi("GET", `nebula/pair_confirm?${qs}`);
      p.state = "done";
    } catch (err) {
      p.state = "ask";
      p.error = err?.body?.message || err?.message || "unknown error";
    }
    this._schedule(true);
  }
}

const CSS = `
:host { display: block; height: 100vh; height: 100dvh; }
* { box-sizing: border-box; }
.loading { padding: 40px; font-family: Roboto, sans-serif; color: var(--secondary-text-color); }
.app { --acc: #7C3AED; position: relative; height: 100%; overflow: hidden; font-family: Roboto, system-ui, sans-serif; color: var(--tx); background: var(--bg); -webkit-font-smoothing: antialiased; }
.app.dark { --bg: radial-gradient(130% 100% at 100% 0%, rgba(76,29,149,.62), rgba(42,20,80,.25) 45%, transparent 70%), #0B0A10;
  --card: rgba(196,181,253,.06); --line: rgba(196,181,253,.16); --tx: #FFFFFF; --sec: #B8B2C9; --lab: #9A93B0; --icon: #C4B5FD;
  --neu: #3A3550; --neutx: #FFFFFF; --chip: rgba(255,255,255,.08); --chipsel: #FFFFFF; --chipseltx: #0B0A10; --dock: rgba(20,16,30,.82); --track: rgba(196,181,253,.16); --spir: .22; --sheet: #16131F; --ok: #34D399; }
.app.light { --bg: radial-gradient(130% 100% at 100% 0%, rgba(167,139,250,.34), rgba(196,181,253,.12) 45%, transparent 70%), #F7F5FC;
  --card: #FFFFFF; --line: rgba(76,29,149,.12); --tx: #16121F; --sec: #5E5873; --lab: #7A7390; --icon: #7C3AED;
  --neu: #E7E2F3; --neutx: #16121F; --chip: rgba(22,18,31,.06); --chipsel: #16121F; --chipseltx: #FFFFFF; --dock: rgba(255,255,255,.86); --track: rgba(76,29,149,.12); --spir: .16; --sheet: #FFFFFF; --ok: #059669; }
.spiral { position: absolute; width: 520px; height: 520px; top: -160px; right: -170px; opacity: var(--spir); pointer-events: none; }
.narrow .spiral { width: 330px; height: 330px; top: -70px; right: -110px; }
.main { position: absolute; inset: 0; overflow-y: auto; }
.pad-wide { padding: 22px 32px 40px; display: flex; flex-direction: column; gap: 26px; }
.pad-phone { padding: 76px 20px 190px; }
.pad { padding: 40px; }
button { font: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; }
button:focus-visible, [tabindex]:focus-visible, a:focus-visible { outline: 3px solid #A78BFA; outline-offset: 2px; border-radius: 12px; }
a { color: inherit; text-decoration: none; }
b { font-weight: 500; }
small { font-size: 13px; color: var(--sec); }
.row { display: flex; align-items: center; } .col { display: flex; flex-direction: column; min-width: 0; }
.between { justify-content: space-between; } .around { justify-content: space-between; padding: 0 6px; }
.grow { flex: 1; min-width: 0; }
.gap2 { gap: 2px } .gap4 { gap: 4px } .gap8 { gap: 8px } .gap10 { gap: 10px } .gap12 { gap: 12px } .gap14 { gap: 14px } .gap16 { gap: 16px } .gap18 { gap: 18px } .gap22 { gap: 22px } .gap24 { gap: 24px }
.pad14 { padding: 14px } .pad16 { padding: 16px }
.sec { color: var(--sec); } .mut { color: var(--lab); } .acc { color: var(--icon); } .center { text-align: center; }
.t14 { font-size: 14px } .t15 { font-size: 15px } .t17 { font-size: 17px; font-weight: 700 } .t22 { font-size: 22px; line-height: 26px; font-weight: 700 }
.lab { font-size: 11px; font-weight: 500; letter-spacing: .12em; text-transform: uppercase; color: var(--lab); }
.lab2 { font-size: 13px; color: var(--lab); }
.cut { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.reppic { width: 100%; border-radius: 16px; border: 1px solid var(--line); }
.replines { padding: 6px 18px; } .replines > div { display: grid; grid-template-columns: 170px 1fr; gap: 4px 16px; padding: 9px 0; } .replines span { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 15px; }
.narrow .replines > div { grid-template-columns: 1fr; }
section { display: flex; flex-direction: column; gap: 10px; }
.title { display: flex; flex-direction: column; gap: 6px; }
.title h1 { margin: 0; line-height: 1.15; font-weight: 700; text-wrap: balance; }
.title p { margin: 0; font-size: 15px; line-height: 21px; color: var(--sec); }
.title p b { color: var(--tx); }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 16px; }
.chips { display: flex; gap: 8px; overflow-x: auto; scrollbar-width: none; } .chips.wrap { flex-wrap: wrap; overflow: visible; }
.chip { height: 44px; padding: 0 18px; border-radius: 22px; background: var(--chip); color: var(--tx); display: inline-flex; align-items: center; gap: 8px; font-size: 15px; font-weight: 500; white-space: nowrap; flex: none; }
.chip.sel { background: var(--chipsel); color: var(--chipseltx); }
.ghost { height: 40px; padding: 0 14px; border-radius: 20px; background: var(--card); border: 1px solid var(--line); display: inline-flex; align-items: center; gap: 8px; font-size: 14px; }
.topnav { display: flex; flex-wrap: wrap; align-items: center; gap: 14px; position: relative; }
.topnav .brand { flex: none; } .topnav .grow + .ghost { margin-left: auto; }
.brand { display: flex; align-items: center; gap: 10px; margin-right: 10px; } .brand b { display: block; font-size: 16px; font-weight: 700; } .brand small { font-size: 12px; }
.tabs { display: flex; gap: 8px; }
.split { display: flex; gap: 32px; align-items: flex-start; position: relative; }
.split.music { gap: 36px; } .split.music .left { width: 520px; flex: none; }
.side { width: 320px; flex: none; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; }
.narrow .tiles { grid-template-columns: 1fr 1fr; }
.tile { height: 132px; background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 14px 14px 14px 16px; display: flex; flex-direction: column; justify-content: space-between; cursor: pointer; }
.narrow .tile { height: 124px; }
.tile .tico { color: var(--lab); } .tile b { font-size: 17px; }
.tile.on { background: var(--acc); border-color: transparent; color: #FFFFFF; box-shadow: 0 8px 22px rgba(124,58,237,.28); }
.tile.on .tico, .tile.on b { color: #FFFFFF; } .tile.on small { color: rgba(255,255,255,.78); }
.pwr { width: 44px; height: 44px; border-radius: 22px; background: var(--neu); color: var(--sec); display: flex; align-items: center; justify-content: center; flex: none; }
.on > .row > .pwr, .on > .pwr, .session.on .pwr { background: rgba(255,255,255,.24); color: #FFFFFF; }
.art { object-fit: cover; flex: none; box-shadow: 0 12px 26px rgba(124,58,237,.25); }
.art.ph { background: linear-gradient(135deg,#F472B6,#7C3AED 55%,#1E1B4B); color: rgba(255,255,255,.8); display: flex; align-items: center; justify-content: center; }
.src { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; font-weight: 500; letter-spacing: .1em; text-transform: uppercase; color: var(--lab); }
.bar { position: relative; height: 24px; flex: 1; touch-action: none; }
.bar::before { content: ""; position: absolute; left: 0; right: 0; top: 50%; height: var(--h, 4px); transform: translateY(-50%); border-radius: 6px; background: var(--track); }
.bar i { position: absolute; left: 0; top: 50%; height: var(--h, 4px); transform: translateY(-50%); border-radius: 6px; background: var(--icon); }
.bar.slider { cursor: pointer; }
.bar em { position: absolute; top: 50%; width: 14px; height: 14px; margin: -7px 0 0 -7px; border-radius: 7px; background: var(--tx); }
.times { font-size: 12px; color: var(--sec); font-variant-numeric: tabular-nums; }
.num { width: 28px; text-align: right; font-size: 12px; font-variant-numeric: tabular-nums; }
.icon { width: 44px; height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 22px; color: var(--tx); }
.icon.sm { width: 36px; height: 36px; } .icon.mut { color: var(--lab); } .icon.acc { color: var(--icon); }
.playbtn { width: var(--s, 56px); height: var(--s, 56px); border-radius: 50%; background: var(--acc); color: #FFFFFF; display: flex; align-items: center; justify-content: center; box-shadow: 0 10px 24px rgba(124,58,237,.4); flex: none; }
.playbtn.sm { --s: 40px; box-shadow: none; }
.transport { padding: 0 4px; }
.round { width: 40px; height: 40px; border-radius: 20px; background: var(--neu); color: var(--neutx); display: flex; align-items: center; justify-content: center; flex: none; }
.volcard { padding: 8px 10px; }
.speaker { height: 52px; display: flex; align-items: center; gap: 10px; padding: 0 14px; } .speaker .ico { color: var(--icon); } .speaker b { font-size: 15px; } .speaker small { font-size: 12px; }
.roomoff { height: 44px; min-width: 44px; padding: 0 14px; border-radius: 22px; background: rgba(220,38,38,.14); color: #F87171; display: inline-flex; align-items: center; justify-content: center; gap: 6px; font-size: 14px; font-weight: 500; flex: none; }
.narrow .roomoff { padding: 0; }
.zone, .session { padding: 10px 12px 10px 14px; display: flex; flex-direction: column; gap: 4px; }
.zone .zi, .session .zi { color: var(--icon); display: flex; } .zone b, .session b { font-size: 15px; } .zone small, .session small { font-size: 12px; }
.zone .zv, .session .zv { color: var(--sec); }
.zone.this, .session.on { background: var(--acc); border-color: transparent; color: #FFFFFF; box-shadow: 0 8px 22px rgba(124,58,237,.28); }
.zone.this .zi, .session.on .zi { color: #FFFFFF; } .zone.this small, .zone.this .zv, .session.on small, .session.on .zv { color: rgba(255,255,255,.78); }
.zone.this .bar::before, .session.on .bar::before { background: rgba(255,255,255,.28); }
.tag { font-weight: 500; }
.link { font-size: 13px; font-weight: 500; color: var(--icon); }
.dashed { height: 46px; border-radius: 16px; border: 1px dashed var(--line); display: flex; align-items: center; justify-content: center; gap: 8px; font-size: 14px; font-weight: 500; color: var(--icon); }
.qrow { display: flex; align-items: center; gap: 12px; height: 52px; text-align: left; } .qrow b { font-size: 15px; font-weight: 400; } .qrow small { font-size: 12px; }
.grid3 { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); }
.ghost.tall { height: 46px; padding: 0 18px; font-size: 15px; font-weight: 500; }
.scrim { position: fixed; inset: 0; background: rgba(0,0,0,.55); z-index: 10; }
.sheet { position: fixed; z-index: 11; left: 50%; top: 60px; width: min(520px, calc(100vw - 24px)); transform: translateX(-50%); max-height: calc(100dvh - 120px);
  display: flex; flex-direction: column; border-radius: 22px; background: var(--sheet); border: 1px solid var(--line); box-shadow: 0 30px 80px rgba(0,0,0,.5); overflow: hidden; }
.narrow .sheet { top: auto; bottom: 12px; }
.sheethead { padding: 20px 20px 14px; } .sheethead h2 { margin: 0; font-size: 22px; font-weight: 700; } .gap6 { gap: 6px; }
.search { margin-top: 8px; height: 42px; border-radius: 21px; border: 0; background: var(--chip); color: var(--tx); padding: 0 16px; font: 14px Roboto, sans-serif; outline: none; }
.search:focus-visible { outline: 3px solid #A78BFA; }
.picklist { overflow-y: auto; flex: 1; }
.pick { width: 100%; min-height: 56px; display: flex; align-items: center; gap: 14px; padding: 8px 16px; border-top: 1px solid var(--line); text-align: left; }
.pick[hidden] { display: none; }
.pick b { font-size: 15px; } .pick small { font-size: 12px; overflow-wrap: anywhere; }
.box { width: 26px; height: 26px; border-radius: 8px; flex: none; display: flex; align-items: center; justify-content: center; border: 2px solid var(--lab); }
.box.on { background: var(--acc); border-color: var(--acc); color: #FFFFFF; }
.playing { font-size: 11px; font-weight: 500; letter-spacing: .08em; text-transform: uppercase; color: var(--ok); flex: none; }
.sheetfoot { padding: 14px 16px; gap: 10px; border-top: 1px solid var(--line); }
.grid2 { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); }
.pill { height: 46px; padding: 0 22px; border-radius: 23px; background: var(--acc); color: #FFFFFF; display: inline-flex; align-items: center; justify-content: center; gap: 8px; font-size: 15px; font-weight: 500; }
.pill.red { background: #DC2626; } .pill.neu { background: var(--neu); color: var(--neutx); } .pill.wide { width: 100%; height: 54px; border-radius: 27px; }
.pill[disabled] { opacity: .6; cursor: default; }
.nrow { min-height: 62px; background: var(--card); border: 1px solid var(--line); border-radius: 16px; display: flex; align-items: center; gap: 14px; padding: 10px 16px; }
.nrow .ico, .card .ico { color: var(--icon); display: flex; } .nrow b { font-size: 16px; }
.toggle { width: 52px; height: 32px; border-radius: 16px; background: var(--neu); position: relative; flex: none; }
.toggle i { position: absolute; top: 3px; left: 3px; width: 26px; height: 26px; border-radius: 13px; background: #FFFFFF; transition: left .15s; }
.toggle.on { background: var(--acc); } .toggle.on i { left: 23px; }
.back { display: inline-flex; align-items: center; gap: 4px; height: 44px; margin-left: -10px; font-size: 16px; color: var(--tx); align-self: flex-start; }
.lightrow { position: relative; overflow: hidden; height: 72px; background: var(--card); border: 1px solid var(--line); border-radius: 16px; display: flex; align-items: center; gap: 14px; padding: 0 14px 0 16px; cursor: pointer; touch-action: pan-y; user-select: none; }
.lightrow .band { position: absolute; left: 0; top: 0; bottom: 0; background: var(--fill); opacity: 0; transition: opacity .2s; }
.lightrow.on { border-color: transparent; color: #FFFFFF; background: color-mix(in srgb, var(--fill) 55%, #0B0A10); }
.lightrow.on .band { opacity: 1; } .lightrow.on small { color: rgba(255,255,255,.82); }
.lightrow > *:not(.band) { position: relative; } .lightrow .lico { color: var(--lab); display: flex; } .lightrow.on .lico { color: #FFFFFF; } .lightrow b { font-size: 16px; }
.lightrow.on .pwr { background: rgba(255,255,255,.24); color: #FFFFFF; }
.qr { display: block; width: 220px; height: 220px; margin: 4px auto 0; border-radius: 12px; image-rendering: pixelated; background: #FFFFFF; }
.code { text-align: center; font-size: 40px; font-weight: 700; letter-spacing: .2em; margin: 0; font-variant-numeric: tabular-nums; }
.err { color: #F87171; margin: 0; font-size: 14px; }
.setup { padding: 0; gap: 0; overflow: hidden; max-width: 760px; } .setup .big { font-size: 18px; font-weight: 700; }
.sbar { height: 6px; border-radius: 3px; background: var(--chip); } .sbar div { height: 6px; border-radius: 3px; background: var(--acc); }
.srow { min-height: 68px; display: flex; align-items: center; gap: 16px; padding: 8px 16px; border-top: 1px solid var(--line); }
.srow b { font-size: 15px; } .srow small { color: var(--sec); overflow-wrap: anywhere; }
.sg { width: 24px; height: 24px; border-radius: 12px; flex: none; display: flex; align-items: center; justify-content: center; border: 2px solid var(--sec); }
.sg.ok { border-color: #4ADE80; color: #4ADE80; } .sg.missing { border-color: #F87171; color: #F87171; } .sg.attention { border-color: #FBBF24; color: #FBBF24; }
.narrow .srow.tall { flex-wrap: wrap; padding: 14px 16px; } .narrow .srow.tall .grow { flex-basis: calc(100% - 40px); } .narrow .srow.tall .pill { margin-left: 40px; }
.srow.nextstep { background: color-mix(in srgb, var(--acc) 16%, transparent); }
.welcome { flex-direction: row; align-items: center; gap: 20px; padding: 20px 24px; position: relative; }
.welcome > svg { width: 56px; height: 56px; flex: none; } .welcome h2 { margin: 0; font-size: 22px; line-height: 26px; font-weight: 700; }
.welcome p { margin: 0; font-size: 15px; line-height: 21px; color: var(--sec); } .welcome p b { color: var(--tx); } .welcome .sbar { max-width: 420px; }
.wbtns { display: flex; align-items: center; gap: 8px; flex: none; } .wbtns .link { height: 44px; padding: 0 14px; font-size: 15px; }
.narrow .welcome { flex-wrap: wrap; gap: 14px; padding: 18px; } .narrow .welcome > svg { width: 44px; height: 44px; }
.narrow .wbtns { width: 100%; } .narrow .wbtns .pill { flex: 1; }
.count { font-style: normal; min-width: 20px; height: 20px; padding: 0 6px; border-radius: 10px; background: var(--acc); color: #FFFFFF; font-size: 12px; line-height: 20px; font-weight: 700; text-align: center; }
.dock button { position: relative; } .dock .count { position: absolute; top: 3px; left: calc(50% + 5px); min-width: 18px; height: 18px; line-height: 18px; padding: 0 5px; font-size: 11px; }
button.nrow { width: 100%; text-align: left; }
.pill.sm { height: 36px; padding: 0 16px; border-radius: 18px; font-size: 14px; text-decoration: none; flex: none; }
.settings, .roomview { max-width: 720px; }
button.nrow { width: 100%; text-align: left; }
.cams h2 { margin: 0; font-size: 22px; line-height: 28px; font-weight: 700; text-wrap: balance; } .cams p { margin: 0; font-size: 15px; line-height: 21px; }
.csteps { list-style: none; margin: 0; padding: 0; display: flex; gap: 8px; } .csteps li { flex: 1; min-width: 0; }
.csteps button { width: 100%; height: 44px; display: flex; align-items: center; justify-content: center; gap: 8px; border-radius: 22px; background: var(--chip); color: var(--sec); font-size: 14px; font-weight: 500; } .csteps button[disabled] { cursor: default; }
.csteps i { font-style: normal; width: 22px; height: 22px; border-radius: 11px; display: flex; align-items: center; justify-content: center; font-size: 12px; font-weight: 700; background: var(--track); flex: none; }
.csteps .now button { background: var(--acc); color: #FFFFFF; } .csteps .now i { background: rgba(255,255,255,.24); } .csteps .past button { color: var(--tx); }
.narrow .csteps { gap: 6px; } .narrow .csteps button { flex-direction: column; height: 60px; gap: 3px; border-radius: 16px; font-size: 13px; }
.cbrands { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; } .narrow .cbrands { grid-template-columns: 1fr; }
.cbrand { position: relative; text-align: left; padding: 18px 16px; display: flex; flex-direction: column; align-items: flex-start; gap: 6px; } .cbrand b { font-size: 19px; font-weight: 700; } .cbrand small { line-height: 18px; }
.cstar { color: #FBBF24; position: absolute; top: 16px; right: 14px; display: flex; } .light .cstar { color: #D97706; }
.cchip { font-size: 13px; font-weight: 500; padding: 4px 10px; border-radius: 12px; background: var(--chip); color: var(--tx); flex: none; } .cbrand .cchip { margin-top: auto; }
.cchip.good { background: rgba(52,211,153,.16); color: var(--ok); } .cchip.warn { background: rgba(251,191,36,.18); color: #FBBF24; } .light .cchip.warn { color: #92400E; }
.cams .link { min-height: 44px; padding: 0 4px; font-size: 15px; align-self: flex-start; } .cfoot .link { padding: 0 12px; } .cfoot { flex-wrap: wrap; }
.cbox { display: flex; align-items: center; gap: 14px; padding: 16px; } .cbox b { font-size: 16px; } .narrow .cbox { flex-wrap: wrap; } .narrow .cbox .grow { flex-basis: calc(100% - 40px); } .narrow .cbox .pill { margin-left: 38px; }
.cnote { padding: 14px 16px; font-size: 15px; line-height: 21px; border-color: rgba(251,191,36,.5); background: rgba(251,191,36,.08); }
.clist { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; } .clist li { display: flex; align-items: center; gap: 14px; padding: 14px 16px; }
.clist i { font-style: normal; width: 30px; height: 30px; border-radius: 15px; background: var(--neu); color: var(--neutx); display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: 14px; flex: none; }
.narrow .clist li { flex-wrap: wrap; align-items: flex-start; } .narrow .clist li .grow { flex-basis: calc(100% - 44px); } .narrow .clist .pill { margin-left: 44px; }
.cwait { display: flex; align-items: center; gap: 10px; color: var(--sec); font-variant-numeric: tabular-nums; } .cdot { width: 10px; height: 10px; border-radius: 5px; background: var(--icon); animation: cpulse 1.4s ease-in-out infinite; }
@keyframes cpulse { 50% { opacity: .3; } }
.cpick { overflow: hidden; } .cpick .pick:first-child { border-top: 0; } .cams .setup { max-width: none; } .cams .setup .srow:first-child { border-top: 0; }
.ctest { padding: 12px 16px; } .cpic { width: 112px; height: 63px; border-radius: 10px; background: #000000; color: #6B6580; display: flex; align-items: center; justify-content: center; overflow: hidden; flex: none; } .cpic img { width: 100%; height: 100%; object-fit: contain; }
.narrow .ctest { flex-wrap: wrap; } .narrow .ctest .grow { flex-basis: calc(100% - 130px); } .narrow .ctest .pill { margin-left: 128px; }
.cres.good b { color: var(--ok); } .cres.warn b { color: #FBBF24; } .light .cres.warn b { color: #92400E; } .cams ul { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 6px; font-size: 14px; line-height: 20px; color: var(--sec); }
.pairwrap { max-width: 440px; margin: 0 auto; padding: 130px 24px 40px; position: relative; }
.wide .pairwrap { padding-top: 90px; }
.okcircle { width: 64px; height: 64px; border-radius: 32px; background: #16A34A; color: #FFFFFF; display: flex; align-items: center; justify-content: center; }
.menu { position: absolute; left: 14px; top: 14px; z-index: 3; width: 44px; height: 44px; border-radius: 22px; background: var(--card); border: 1px solid var(--line); color: var(--tx); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px); }
.dock { position: absolute; left: 14px; right: 14px; bottom: calc(14px + env(safe-area-inset-bottom)); height: 62px; border-radius: 31px; background: var(--dock); border: 1px solid var(--line); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px); display: flex; align-items: center; padding: 0 5px; gap: 2px; z-index: 3; }
.dock button { flex: 1; height: 52px; border-radius: 26px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px; color: var(--sec); }
.dock button span { font-size: 10.5px; font-weight: 500; }
.dock button.sel { background: var(--chipsel); color: var(--chipseltx); }
.mini { position: absolute; left: 14px; right: 14px; bottom: calc(84px + env(safe-area-inset-bottom)); height: 64px; border-radius: 16px; background: var(--dock); border: 1px solid var(--line); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px); display: flex; align-items: center; gap: 12px; padding: 0 10px; z-index: 3; cursor: pointer; }
.mini b { font-size: 15px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .mini small { font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
@media (max-width: 1100px) { .wide .side { display: none; } .split.music .left { width: 440px; } }
@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; scroll-behavior: auto !important; } }
`;

customElements.define("nebula-panel", NebulaPanel);
