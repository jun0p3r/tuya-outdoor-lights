"""Constants for Tuya Permanent Outdoor Lights (Per-Bulb)."""

DOMAIN = "tuya_outdoor_lights"

CONF_DEVICE_ID = "device_id"
CONF_HOST = "host"
CONF_LOCAL_KEY = "local_key"
CONF_PROTOCOL_VERSION = "protocol_version"
CONF_BULB_COUNT = "bulb_count"
CONF_CREATE_BULB_ENTITIES = "create_bulb_entities"
CONF_REVERSE_ORDER = "reverse_order"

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
DP_SAVED_SLOT = "104"

# Onboard controller DIY memory slots recalled via DP 104 (verified via live Smart Life sniff)
SAVED_SLOTS: dict[str, int] = {
    "Saved Set 1": 221,
    "Saved Set 2": 222,
    "Saved Set 3": 223,
    "Saved Set 4": 224,
}

# Verified DP 51 (dreamlight_scene_mode) payloads captured live from Smart Life
# (9-byte header: ver=01, id>=0x80, mode, interval, changeTime, optA, optB, optC, bright + 3B HSV stops)
SCENE_PRESETS: dict[str, str] = {
    "Scene 1 (Warm/Red)": "AYQFUFAIAABkAABkADwyAMgy",
    "Scene 2 (Multi)": "AYUPRkaAAABkADxkAHhkAABkAPBkALRkARhk",
    "Scene 3 (Cool Blue)": "AYYMUFAAAABkALRkAMhkAMgyALQy",
}
