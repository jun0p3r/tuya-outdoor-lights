# Tuya Permanent Outdoor Lights (Per-Bulb) for Home Assistant

Local LAN (Tuya Protocol 3.5 / AES-GCM) Home Assistant integration for Tuya `dd` category addressable permanent outdoor string lights (e.g. `BYR-OE-ST-60D-30M-36V`) using **DP 61 (`paint_colour_data`)** and **DP 51 (`dreamlight_scene_mode`)**.

## Features
- Direct local TCP 6668 control over **Tuya Protocol 3.5** (zero cloud dependency).
- **Whole-string master light** with RGB, warm/cool white, and built-in `DP 51` RGBIC effects.
- **Individual per-bulb light entities** (`Bulb 01` … `Bulb N`) with a 150 ms coalescing batch queue that groups simultaneous HA updates into minimal `DP 61` packets.
- **`Active Bulb Count` number entity** (`DP 53`, `lightpixel_number_set`).
- **`tuya_outdoor_lights.set_pattern`** service for instant multi-colour repeating patterns, explicit bulb ranges, and turning individual bulbs off.
- **`tuya_outdoor_lights.send_raw_dp`** service for sending arbitrary `DP 51` / `DP 61` payloads.

## Installation (HACS)
1. Open **HACS → Integrations → ⋮ (top right) → Custom repositories**.
2. Add `https://github.com/jun0p3r/tuya-outdoor-lights` as **Integration**.
3. Download **Tuya Permanent Outdoor Lights (Per-Bulb)** and restart Home Assistant.
4. Go to **Settings → Devices & Services → Add Integration → Tuya Permanent Outdoor Lights (Per-Bulb)** and enter your device's LAN IP, Device ID, Local Key, and Protocol Version (`3.5`).
