"""Constants for Tuya Permanent Outdoor Lights (Per-Bulb)."""

DOMAIN = "tuya_outdoor_lights"

CONF_DEVICE_ID = "device_id"
CONF_HOST = "host"
CONF_LOCAL_KEY = "local_key"
CONF_PROTOCOL_VERSION = "protocol_version"
CONF_BULB_COUNT = "bulb_count"
CONF_CREATE_BULB_ENTITIES = "create_bulb_entities"

DEFAULT_PROTOCOL_VERSION = 3.5
DEFAULT_BULB_COUNT = 76

# Tuya DPs verified on BYR-OE-ST-60D-30M-36V (category dd, protocol 3.5)
DP_SWITCH = "20"
DP_WORK_MODE = "21"
DP_BRIGHT = "22"
DP_TEMP = "23"
DP_COLOUR = "24"
DP_COUNTDOWN = "26"
DP_DND = "34"
DP_MAX_PIXELS = "47"
DP_DREAMLIGHT_SCENE = "51"
DP_DREAMLIGHT_MUSIC = "52"
DP_PIXEL_COUNT = "53"
DP_PAINT_COLOUR = "61"

# Built-in DP 51 (dreamlight_scene_mode) verified presets
SCENE_PRESETS: dict[str, str] = {
    "Rainbow": "AQEAAmRkAAAAZAAAZAA8ZAB4ZAC0ZADwZAEsZAAAAA==",
    "Christmas": "AQEAAmRkAAAAZAAAZAB4ZAAAZAB4ZAAAZAB4ZAAAAA==",
    "Halloween": "AQEAAmRkAAAAZAAeZAEUZAAeZAEUZAAeZAEUZAAAAA==",
    "Ocean": "AQEAAmRkAAAAZAC0ZADwZAC0ZADwZAC0ZADwZAAAAA==",
    "Warm Glow": "AQEAAmRkAAAAZAAeZAA8ZAAeZAA8ZAAeZAA8ZAAAAA==",
}
