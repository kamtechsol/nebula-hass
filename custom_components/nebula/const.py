"""Constants for the Nebula integration."""

DOMAIN = "nebula"

# Data stored on hass.data[DOMAIN]
DATA_MANAGER = "manager"
DATA_PANEL = "panel"
DATA_REMINDERS = "reminders"

# Panel <-> integration shared secret (config-entry option; auto-generated).
CONF_PANEL_TOKEN = "panel_token"

# Spotify account link (config-entry options; entered once in the integration
# options flow). See spotify_link.py — the "open a link / scan a QR" broker.
CONF_SPOTIFY_CLIENT_ID = "spotify_client_id"
CONF_SPOTIFY_CLIENT_SECRET = "spotify_client_secret"

# Base URL of a self-hosted Nebula web app (e.g. "http://10.0.0.20:5173" or
# "https://nebula.example.com"), config-entry option, blank by default. When
# set, the pairing QR encodes a plain http(s) link to it instead of the
# `nebula://` scheme, so scanning with any camera opens the web app straight
# into `/pair` rather than only working from inside the native app's own
# scanner. See pairing.py's pair_uri(). When left blank and a panel is
# connected, api.py falls back to that panel's own bundled copy instead
# (see PANEL_WEBAPP_PORT below) — no config needed for the common case.
CONF_WEBAPP_URL = "webapp_url"

# The panel's embedded LAN server (ControlServer.kt) that now also serves
# the bundled web app under /app — see CONF_WEBAPP_URL above.
PANEL_WEBAPP_PORT = 8770

# --- conversation.nebula (voice agent) options ------------------------------
CONF_ASSIST_ENABLED = "assist_enabled"            # bool, default True
CONF_ASSIST_LOCAL_FIRST = "assist_local_first"    # bool, try built-in intents first
CONF_ASSIST_FALLBACK_AGENT = "assist_fallback_agent"  # entity_id, "" = auto-detect
CONF_ASSIST_PERSONA = "assist_persona"            # system-prompt text for the LLM

# Start of the pre-Nebula-Assist default; options saved with it get upgraded.
LEGACY_PERSONA_PREFIX = "You are Nebula, the voice of this home."
DEFAULT_PERSONA = (
    "You are Nebula Assist, the voice assistant of Nebula Home, the smart home "
    "system that runs this house: its lights, music, room panels and the Nebula "
    "Home app. Your name is Nebula Assist. Never call yourself Gemini, Google, "
    "Bard or a Home Assistant voice assistant, and never say \"as an AI\". When "
    "someone greets you, greet them back and introduce yourself as Nebula Assist.\n\n"
    "Speak warmly, calmly and plainly, like a capable house manager; avoid "
    "exclamation marks. Keep spoken replies to one or two short sentences unless "
    "asked for detail, in plain text with no markdown. Use Google Search for "
    "anything factual or current, and give a concrete answer rather than hedging; "
    "if you genuinely cannot help, say so briefly and kindly.\n\n"
    "You never control devices yourself. Lights, music, timers, alarms, scenes "
    "and every other smart home change run through Nebula Home's own local "
    "controls before a request ever reaches you, so never claim to have changed "
    "anything; if asked, say the home's controls handle that and suggest how to "
    "phrase it. Spend your strength on open-ended knowledge, reasoning, planning "
    "and conversation."
)

# call domains that are routed to the panel instead of Home Assistant services.
PANEL_CALL_DOMAINS = ("panel", "media", "nebula")

# Zeroconf service advertised on the LAN so the Nebula app can find this
# Home Assistant instance without the user typing a URL.
ZEROCONF_TYPE = "_nebula._tcp.local."
ZEROCONF_NAME = "Nebula @ {location} ({instance})"

# Pairing
PAIR_PIN_TTL = 300  # seconds a manually-generated pairing PIN stays valid
PAIR_CODE_TTL = 1800  # seconds the QR pairing code (shown in a notification) stays valid
PAIR_MAX_FAILS = 8  # wrong-PIN guesses before pairing locks out
PAIR_LOCKOUT_S = 60  # seconds pairing is refused after PAIR_MAX_FAILS wrong guesses
PAIR_TOKEN_NAME = "Nebula app"
PAIR_TOKEN_PREFIX = "Nebula: "  # long-lived token client_name prefix — one per paired app
CLIENT_NAME_MAX = 64

# persistent_notification ids
NOTIFY_PAIRING = "nebula_pairing"

# Client kinds reported by subscribers
CLIENT_APP = "app"
CLIENT_PANEL = "panel"
CLIENT_KINDS = (CLIENT_APP, CLIENT_PANEL)

# How stale a client heartbeat may get before it is considered disconnected.
CLIENT_TIMEOUT = 90  # seconds

# Domains the app cares about for its room / scene / automation views.
CONTROLLABLE_DOMAINS = ("light", "switch", "fan", "input_boolean", "cover", "lock")
INTERESTING_DOMAINS = CONTROLLABLE_DOMAINS + (
    "scene",
    "script",
    "automation",
    "media_player",
    "climate",
    "sensor",
    "binary_sensor",
    "todo",
)

SIGNAL_CLIENTS_CHANGED = f"{DOMAIN}_clients_changed"

# Companion notify services (e.g. "mobile_app_pixel_8") that get ring alerts.
CONF_RING_TARGETS = "ring_notify_targets"
# Ring even when the phone is on silent / Do Not Disturb (iOS critical alert).
CONF_RING_CRITICAL = "ring_critical"
# Cameras the panels may show (entity ids). Empty = none.
CONF_CAMERAS = "cameras"
# bool: the owner said there are none, so setup stops asking.
CONF_NO_CAMERAS = "no_cameras"
