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

**1. Install, via HACS (recommended):**

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=kamtechsol&repository=nebula-hass&category=integration)

Click the button above (opens HACS straight to "Add this repository"), or add it by hand:

1. HACS → ⋮ → **Custom repositories**
2. Add `https://github.com/kamtechsol/nebula-hass`, category **Integration**
3. Install **Nebula**, restart Home Assistant

**2. Add the integration:** Settings → Devices & Services → **Add Integration**
→ search **Nebula**. Setup takes no input — this creates the hub, generates a
panel token, and turns on LAN discovery and local-first Assist immediately.

**3. Pair your panel or the app** — see [Pairing](#pairing) below.

That's it. Everything above works with zero configuration; Advanced setup
only matters once you want Spotify playback or a different voice/LLM setup.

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

**From the app itself (iOS + Android):** the Connect screen's "New code" /
"Ask Home Assistant for a new code" button POSTs to a webhook instead of
requiring Developer Tools — add this automation once and it does the same
thing `nebula.pair_code` does, triggered by the app instead of by hand:

```yaml
# Settings → Automations → ⋮ → Edit in YAML (or automations.yaml directly)
alias: Nebula — new pairing notification on request
description: >-
  Refreshes the "Pair the Nebula app" notification whenever the Nebula Home
  app (iOS or Android) asks for a fresh code from its own Connect screen,
  instead of the person needing to open Developer Tools.
triggers:
  - trigger: webhook
    webhook_id: nebula_pairing_request
    allowed_methods:
      - POST
    local_only: true          # LAN only, same trust model as /api/enroll
conditions: []
actions:
  - action: nebula.pair_code
mode: single
```

`webhook_id: nebula_pairing_request` is the value both apps already POST to
(`http://<host>:<port>/api/webhook/nebula_pairing_request`, no auth needed —
that's the point) — keep it as-is unless you change it on the app side too.
No response body is returned; the *result* is the refreshed "Pair the Nebula
app" notification, same as running the service by hand. `pair_code`'s
service handler falls back to the household owner when the caller has no
attributable user (true for a webhook-triggered automation), so this works
without any extra configuration.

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
