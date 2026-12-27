<p align="center">
  <img src="custom_components/nebula/brand/icon@2x.png" width="96" alt="Nebula">
</p>

# Nebula for Home Assistant

> **Beta.** Please file issues with your HA install type (OS / Container /
> Supervised) and version.

**Nebula Home** turns Home Assistant into the brain behind a voice- and
touch-controlled room panel: one assistant for lights, music, scenes and
answers, with a companion iOS/Android app for everyone else in the house.
This repo is the **hub** — the integration that gives Nebula clients one
thing to talk to instead of juggling `get_states`, registry calls and a
raw `state_changed` subscription each:

- **Combined feed** — a single `nebula/subscribe` WebSocket command returns a
  snapshot with rooms (entities pre-grouped by area), scenes, scripts and
  automations, then streams deltas.
- **LAN discovery** — advertises `_nebula._tcp` with the instance URL, so the
  app finds Home Assistant without anyone typing an address.
- **One-scan pairing** — a QR code pairs a panel or the app in one scan (see
  [Pairing](#pairing) below).
- **Local voice** — a `conversation.nebula` Assist agent that answers common
  questions and controls devices entirely with built-in intents, grounds
  anything it doesn't know with a live Wikipedia lookup, and only reaches
  out to an LLM for the rest. No subscription required for any of it.
- **Connection sensors** — `binary_sensor.nebula_app_connected` and
  `binary_sensor.nebula_panel_connected`.

The rest of the system — the Nebula HOST config backend, the Nebula Home
iOS/Android app, and an optional wall panel — lives in
[`kamtechsol/nebula-control`](https://github.com/kamtechsol/nebula-control);
start with its `host/SETUP.md`. Firmware updates for panels running Nebula
Cosmos UI are served by a separate integration,
[`kamtechsol/nebula-ota-hass`](https://github.com/kamtechsol/nebula-ota-hass).

## Guided setup

This covers everyone who just wants Nebula working. No Spotify, no custom
LLM, no persona tweaking — those are all optional and live under
[Advanced setup](#advanced-setup) below.

**1. Install it**, whichever of these your Home Assistant has:

*With the Marketplace (built into newer versions):*

1. Open **Marketplace** and choose **Add from link**
2. Paste `https://github.com/kamtechsol/nebula-hass`. The first time, Home Assistant asks you to connect a GitHub account
3. Install **Nebula**. Setup starts right away, with no restart

*With HACS:*

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=kamtechsol&repository=nebula-hass&category=integration)

1. Use the button above, or HACS → ⋮ → **Custom repositories** and add
   `https://github.com/kamtechsol/nebula-hass`, category **Integration**
2. Install **Nebula**, then restart Home Assistant

**2. Add the integration** (skip this if setup already started): Settings →
Devices & Services → **Add Integration** → search **Nebula**. It opens a
checklist of what Nebula needs, with a button for each step it can do for you.
The same checklist is on the **Nebula** page in the sidebar, where **Test voice**
checks that speech recognition works and how quick it is.

**3. Pair your panel or the app** — see [Pairing](#pairing) below.

**4. Cameras (optional):** on the **Nebula** page in the sidebar, open **Settings → Cameras**. Pick your brand (Ring,
Google Nest, Vivint and others), follow its steps, choose which cameras panels may show, and test them. Nebula saves no
video or pictures. Vivint also brings its locks, garage doors and alarm into Home Assistant: Nebula leaves those alone
until you turn them on under **Settings → Voice assistants → Expose**.

That's it. Advanced setup only matters once you want Spotify playback or a
different voice.

### Manual install

Copy `custom_components/nebula` into your HA `config/custom_components/`,
restart, then add the integration as in step 2 above.

## Advanced setup

Optional — all of this lives in the integration's own options (gear icon on
the **Nebula** card under Settings → Devices & Services → Nebula Smart Home).

- **Spotify account link** — add your own Spotify app's Client ID/Secret
  (the options form shows the exact redirect URI to register) and the panel
  and app can sign in to Spotify directly, no key typed on-device.
- **Assist / voice behavior** — turn Assist on/off, control whether local
  built-in intents are tried before any LLM (`assist_local_first`), pick a
  specific fallback conversation agent (`assist_fallback_agent`) instead of
  auto-detecting one, and rewrite Nebula's whole personality
  (`assist_persona`) as free text.
- **General-knowledge grounding** — on by default, no setup: when a
  question needs a real fact Nebula doesn't already know, it looks the
  subject up on Wikipedia's free public API and has the fallback agent
  summarize the real result, instead of letting the LLM guess from memory.
  No API key, works the same for every install.
- **Local FAQ** — a small, growing set of fixed questions about Nebula
  itself (*"what are you"*, *"who made you"*, …) answered instantly with
  zero network call. Nothing to configure; it grows as the integration does.
- **Web app pairing URL** (`webapp_url`) — if you self-host the Nebula web
  app, set its base URL here so the pairing QR encodes a plain link to it
  instead of only working with the native app's own scanner.
- **Panel token** — the shared secret a panel uses on `/api/nebula/panel`;
  regenerate it here if a panel needs to be re-paired from scratch.

## Pairing

**With the panel:** open the panel's pairing screen and scan the QR in the app —
the QR now carries the HA link too, so one scan configures both.

**Without the panel:** Developer Tools → Actions → `nebula.pair_code` → Run.
A PIN appears as a notification; enter it in the app under
*More → Home Assistant → Link*.

**From the app itself (iOS + Android):** tap "New code" on the Connect screen.
The "Pair the Nebula app" notification appears in Home Assistant with a fresh
code. This works on your home network only and needs no setup. If you added the
`nebula_pairing_request` automation for an older version, it keeps working; you
can delete it.

The QR code is only shown to people signed in to Home Assistant.

## HTTP surface

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET  | `/api/nebula/snapshot` | HA token | Full room / scene / automation picture |
| GET  | `/api/nebula/clients`  | HA token | Currently connected clients |
| POST | `/api/nebula/pair`     | PIN in body | Exchange a PIN for a long-lived token |

## WebSocket commands

`nebula/subscribe`, `nebula/heartbeat`, `nebula/pair_code`, `nebula/call` —
served over Home Assistant's authenticated `/api/websocket`.

## License

MIT
