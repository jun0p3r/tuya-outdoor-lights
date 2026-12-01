"""Protocol 3.5 Tuya LAN client and DP 61 SmearFormater encoder."""
from __future__ import annotations

import asyncio
import base64
from collections import defaultdict
import logging
import struct
import threading
import time
from typing import Any, Callable

import tinytuya

from .const import (
    DP_BRIGHT,
    DP_COLOUR,
    DP_DREAMLIGHT_SCENE,
    DP_MAX_PIXELS,
    DP_PAINT_COLOUR,
    DP_PIXEL_COUNT,
    DP_SAVED_SLOT,
    DP_SWITCH,
    DP_TEMP,
    DP_WORK_MODE,
)

_LOGGER = logging.getLogger(__name__)
PAINT_GAP = 0.02


def _is_powercut_empty_status(res: Any) -> bool:
    """Return True when device replies Err 900 'json obj data unvalid' right after power-on."""
    if not isinstance(res, dict):
        return False
    err = str(res.get("Err", ""))
    msg = str(res.get("Error", "")).lower()
    return err == "900" or "json obj data unvalid" in msg


def pack_smear_fill(
    led_count: int, h: int, s: int, v: int, gradient: bool = False
) -> str:
    """Pack DP 61 paint_colour_data paint-bucket fill (smearMode = 0)."""
    raw = struct.pack(
        ">BBBBBHHH",
        0x00,
        0x01,  # dimmerMode = colour
        0x01 if gradient else 0x00,
        max(1, min(255, int(led_count))),
        0x00,  # smearMode = all
        max(0, min(360, int(h))),
        max(0, min(1000, int(s))),
        max(0, min(1000, int(v))),
    )
    return base64.b64encode(raw).decode("ascii")


def pack_smear_white(led_count: int, bright: int, temp: int) -> str:
    """Pack DP 61 paint_colour_data whole-string white (dimmerMode = 0, exits scenes cleanly)."""
    raw = struct.pack(
        ">BBBBBHH",
        0x00,
        0x00,  # dimmerMode = white
        0x00,
        max(1, min(255, int(led_count))),
        0x00,  # smearMode = all
        max(0, min(1000, int(bright))),
        max(0, min(1000, int(temp))),
    )
    return base64.b64encode(raw).decode("ascii")


def pack_smear_indices(
    led_count: int,
    indices_1based: list[int],
    h: int,
    s: int,
    v: int,
    clear: bool = False,
    reverse: bool = False,
) -> list[str]:
    """Pack DP 61 discrete 1-based bulb indices (chunked to <=100 per packet).

    Uses smear_mode = 0x01 with H=0, S=0, V=0 (paint black) when clear=True,
    matching Smart Life's exact wire behavior and avoiding hidden-bulb flashes.
    """
    if clear:
        h, s, v = 0, 0, 0
    clean_logical = sorted({int(i) for i in indices_1based if 1 <= int(i) <= led_count})
    if reverse:
        phys = sorted(led_count + 1 - i for i in clean_logical)
    else:
        phys = clean_logical

    packets: list[str] = []
    for offset in range(0, len(phys), 100):
        chunk = phys[offset : offset + 100]
        qty = len(chunk)
        raw = struct.pack(
            f">BBBBBHHHB{qty}B",
            0x00,
            0x01,
            0x00,
            max(1, min(255, int(led_count))),
            0x01,  # smearMode = 1 (paint; H=S=V=0 paints black)
            max(0, min(360, int(h))),
            max(0, min(1000, int(s))),
            max(0, min(1000, int(v))),
            0x80 | qty,
            *chunk,
        )
        packets.append(base64.b64encode(raw).decode("ascii"))
    return packets


def parse_bulb_spec(spec: Any, max_bulbs: int) -> list[int]:
    """Parse '1,3,5-10' or [1, 3, 5] into sorted 1-based bulb indices."""
    if isinstance(spec, int):
        return [spec] if 1 <= spec <= max_bulbs else []
    if isinstance(spec, (list, tuple, set)):
        out: list[int] = []
        for item in spec:
            out.extend(parse_bulb_spec(item, max_bulbs))
        return sorted(set(out))
    if isinstance(spec, str):
        out = []
        for part in spec.split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                a_s, b_s = part.split("-", 1)
                a, b = int(a_s.strip()), int(b_s.strip())
                if a > b:
                    a, b = b, a
                out.extend(i for i in range(a, b + 1) if 1 <= i <= max_bulbs)
            else:
                v = int(part)
                if 1 <= v <= max_bulbs:
                    out.append(v)
        return sorted(set(out))
    return []


class TuyaOutdoorController:
    """Thread-safe persistent Protocol 3.5 controller with ack-echo check and burst sends."""

    def __init__(
        self,
        hass,
        device_id: str,
        host: str,
        local_key: str,
        protocol_version: float = 3.5,
        bulb_count: int = 76,
        reverse_order: bool = False,
    ) -> None:
        self.hass = hass
        self.device_id = device_id
        self.host = host
        self.local_key = local_key
        self.protocol_version = float(protocol_version)
        self.reverse_order = bool(reverse_order)

        self._lock = threading.Lock()
        self._dev: tinytuya.Device | None = None
        self.dps: dict[str, Any] = {}
        self.bulb_count: int = bulb_count
        self.max_pixels: int = 120
        self.available: bool = False
        self.active_effect: str | None = None
        self.blocked_bulbs_spec: str = ""
        self.blocked_bulbs: set[int] = set()

        self.bulbs: dict[int, dict[str, Any]] = {
            i: {"on": True, "h": 0, "s": 0, "v": 1000}
            for i in range(1, max(bulb_count, 120) + 1)
        }

        self._listeners: list[Callable[[], None]] = []
        self._pending_bulbs: dict[int, tuple[bool, int, int, int]] = {}
        self._flush_handle: asyncio.TimerHandle | None = None
        self._flush_lock = asyncio.Lock()

    def _pack_indices(
        self,
        indices_1based: list[int],
        h: int,
        s: int,
        v: int,
        clear: bool = False,
    ) -> list[str]:
        return pack_smear_indices(
            self.bulb_count,
            indices_1based,
            h,
            s,
            v,
            clear=clear,
            reverse=self.reverse_order,
        )

    def add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(cb)

        def _unsub() -> None:
            if cb in self._listeners:
                self._listeners.remove(cb)

        return _unsub

    def _notify(self) -> None:
        for cb in list(self._listeners):
            self.hass.loop.call_soon_threadsafe(cb)

    def _ensure_dev(self) -> tinytuya.Device:
        if self._dev is None:
            dev = tinytuya.Device(
                self.device_id,
                self.host,
                self.local_key,
                version=self.protocol_version,
            )
            dev.set_socketPersistent(True)
            dev.set_socketTimeout(3.0)
            dev.set_socketRetryLimit(2)
            self._dev = dev
        return self._dev

    def _reset_dev(self) -> None:
        if self._dev is not None:
            try:
                self._dev.close()
            except Exception:
                pass
            self._dev = None

    def sync_status(self) -> dict[str, Any]:
        with self._lock:
            for attempt in range(2):
                try:
                    dev = self._ensure_dev()
                    res = dev.status()
                    if isinstance(res, dict) and "dps" in res and res["dps"]:
                        self.dps.update(res["dps"])
                        if DP_PIXEL_COUNT in self.dps:
                            self.bulb_count = int(self.dps[DP_PIXEL_COUNT])
                        if DP_MAX_PIXELS in self.dps:
                            self.max_pixels = int(self.dps[DP_MAX_PIXELS])
                        self.available = True
                        return dict(self.dps)
                    if _is_powercut_empty_status(res):
                        _LOGGER.debug("Device %s returned Err 900 (post-power-cut); treating as available", self.host)
                        self.available = True
                        return dict(self.dps)
                    _LOGGER.warning("Unexpected status from %s: %s", self.host, res)
                    self._reset_dev()
                except Exception as err:
                    _LOGGER.warning("Status error from %s (attempt %d): %s", self.host, attempt + 1, err)
                    self._reset_dev()
            self.available = False
            return {}

    async def async_refresh(self) -> dict[str, Any]:
        res = await self.hass.async_add_executor_job(self.sync_status)
        self._notify()
        return res

    @staticmethod
    def _ack_matches(res: Any, expected: dict[str, Any]) -> bool:
        """Verify reply is not an error and (when dps are echoed) matches what we sent."""
        if res is None:
            return True  # Protocol 3.5 empty ack frame on valid write
        if not isinstance(res, dict):
            return False
        if "Error" in res:
            return False
        echoed = res.get("dps")
        if isinstance(echoed, dict) and echoed:
            for k, v in expected.items():
                if k in echoed and echoed[k] != v:
                    return False
        return True

    def _send_dps_sync(self, dp_map: dict[str, Any], pause_after: float = 0.0) -> bool:
        """Send DPs waiting for ack and verifying echo; reconnect and retry once if stale."""
        with self._lock:
            for attempt in range(2):
                try:
                    dev = self._ensure_dev()
                    res = dev.set_multiple_values(dp_map, nowait=False)
                    if not self._ack_matches(res, dp_map):
                        _LOGGER.warning(
                            "Ack/echo mismatch from %s (attempt %d): sent=%s got=%s — resetting socket",
                            self.host,
                            attempt + 1,
                            dp_map,
                            res,
                        )
                        self._reset_dev()
                        continue
                    self.dps.update(dp_map)
                    self.available = True
                    if pause_after > 0:
                        time.sleep(pause_after)
                    return True
                except Exception as err:
                    _LOGGER.warning("Send exception %s (attempt %d): %s", self.host, attempt + 1, err)
                    self._reset_dev()
            self.available = False
            return False

    def _send_paint_burst_sync(self, packets: list[dict[str, Any]]) -> bool:
        """Send a list of DP dicts as one tight burst: nowait on all but last, ack-verified on last."""
        if not packets:
            return True
        with self._lock:
            for attempt in range(2):
                try:
                    dev = self._ensure_dev()
                    for idx, dp_map in enumerate(packets):
                        is_last = idx == len(packets) - 1
                        res = dev.set_multiple_values(dp_map, nowait=not is_last)
                        if is_last:
                            if not self._ack_matches(res, dp_map):
                                raise ConnectionError(f"Burst tail ack mismatch: {res}")
                        elif isinstance(res, dict) and "Error" in res:
                            raise ConnectionError(f"Burst error: {res}")
                        self.dps.update(dp_map)
                        if not is_last:
                            time.sleep(PAINT_GAP)
                    self.available = True
                    return True
                except Exception as err:
                    _LOGGER.warning(
                        "Paint burst failed on %s (attempt %d): %s — reconnecting",
                        self.host,
                        attempt + 1,
                        err,
                    )
                    self._reset_dev()
            self.available = False
            return False

    async def async_send_dps(self, dp_map: dict[str, Any], pause_after: float = 0.0) -> bool:
        ok = await self.hass.async_add_executor_job(self._send_dps_sync, dp_map, pause_after)
        self._notify()
        return ok

    async def async_send_burst(self, packets: list[dict[str, Any]]) -> bool:
        ok = await self.hass.async_add_executor_job(self._send_paint_burst_sync, packets)
        self._notify()
        return ok

    async def async_set_power(self, is_on: bool) -> None:
        await self.async_send_dps({DP_SWITCH: bool(is_on)})

    async def async_set_white(self, bright_1000: int, temp_1000: int) -> None:
        """Exit any scene cleanly via DP 61 White (matching Smart Life's exact packet)."""
        self.active_effect = None
        b = max(10, min(1000, int(bright_1000)))
        t = max(0, min(1000, int(temp_1000)))
        b64 = pack_smear_white(self.bulb_count, b, t)
        await self.async_send_burst(
            [
                {DP_SWITCH: True, DP_PAINT_COLOUR: b64},
                {DP_WORK_MODE: "white", DP_BRIGHT: b, DP_TEMP: t},
            ]
        )
        for i in range(1, self.bulb_count + 1):
            self.bulbs[i] = {"on": True, "h": 0, "s": 0, "v": b}
        self._notify()

    def set_blocked_bulbs_local(self, spec: str) -> None:
        """Update blocked bulb mask in memory (used on HA state restore)."""
        self.blocked_bulbs_spec = (spec or "").strip()
        self.blocked_bulbs = set(parse_bulb_spec(self.blocked_bulbs_spec, self.bulb_count))
        for idx in self.blocked_bulbs:
            self.bulbs[idx] = {"on": False, "h": 0, "s": 0, "v": 0}

    async def async_set_blocked_bulbs(self, spec: str) -> None:
        """Update blocked bulb mask and immediately paint them black unless strip is known off."""
        self.set_blocked_bulbs_local(spec)
        if self.blocked_bulbs and self.dps.get(DP_SWITCH) is not False:
            pkts = [
                {DP_PAINT_COLOUR: b64}
                for b64 in self._pack_indices(sorted(self.blocked_bulbs), 0, 0, 0, clear=True)
            ]
            await self.async_send_burst(pkts)
        self._notify()

    async def async_fill_colour(self, h: int, s: int, v: int, gradient: bool = False) -> None:
        self.active_effect = None
        b64 = pack_smear_fill(self.bulb_count, h, s, v, gradient=gradient)
        packets: list[dict[str, Any]] = []
        if not self.dps.get(DP_SWITCH):
            packets.append({DP_SWITCH: True})
        packets.append({DP_PAINT_COLOUR: b64})
        if self.blocked_bulbs:
            for eb64 in self._pack_indices(sorted(self.blocked_bulbs), 0, 0, 0, clear=True):
                packets.append({DP_PAINT_COLOUR: eb64})
        await self.async_send_burst(packets)
        self.dps[DP_WORK_MODE] = "colour"
        self.dps[DP_COLOUR] = f"{int(h):04x}{int(s):04x}{int(v):04x}"
        for i in range(1, self.bulb_count + 1):
            if i in self.blocked_bulbs:
                self.bulbs[i] = {"on": False, "h": 0, "s": 0, "v": 0}
            else:
                self.bulbs[i] = {"on": True, "h": int(h), "s": int(s), "v": int(v)}
        self._notify()

    async def async_set_scene_b64(self, b64: str, effect_name: str | None = None) -> None:
        self.active_effect = effect_name
        await self.async_send_dps({DP_SWITCH: True, DP_DREAMLIGHT_SCENE: b64})
        self.dps[DP_WORK_MODE] = "scene"
        self._notify()

    async def async_recall_saved_slot(self, slot: int, effect_name: str | None = None) -> None:
        """Recall an onboard DIY slot via DP 104 (e.g., 221 or 222)."""
        self.active_effect = effect_name or f"Saved Slot {slot}"
        await self.async_send_dps({DP_SWITCH: True, DP_SAVED_SLOT: int(slot)})
        self._notify()

    async def async_set_pixel_count(self, count: int) -> None:
        c = max(1, min(self.max_pixels, int(count)))
        await self.async_send_dps({DP_PIXEL_COUNT: c})
        self.bulb_count = c
        self._notify()

    def queue_bulb_update(self, idx_1based: int, on: bool, h: int, s: int, v: int) -> None:
        """Queue a single-bulb update; coalesces simultaneous calls within 150 ms."""
        self.bulbs[idx_1based] = {"on": on, "h": int(h), "s": int(s), "v": int(v)}
        self._pending_bulbs[idx_1based] = (on, int(h), int(s), int(v))
        self._notify()
        if self._flush_handle is not None:
            self._flush_handle.cancel()
        self._flush_handle = self.hass.loop.call_later(
            0.15, lambda: self.hass.async_create_task(self._async_flush_bulbs())
        )

    async def _async_flush_bulbs(self) -> None:
        async with self._flush_lock:
            if not self._pending_bulbs:
                return
            batch = dict(self._pending_bulbs)
            self._pending_bulbs.clear()
            self._flush_handle = None

            self.active_effect = "Custom Per-Bulb"
            paint_groups: dict[tuple[int, int, int], list[int]] = defaultdict(list)
            off_indices: list[int] = []
            for idx, (on, h, s, v) in batch.items():
                if idx in self.blocked_bulbs or not on or v <= 0:
                    off_indices.append(idx)
                    self.bulbs[idx] = {"on": False, "h": 0, "s": 0, "v": 0}
                else:
                    paint_groups[(h, s, v)].append(idx)

            packets: list[dict[str, Any]] = []
            if not self.dps.get(DP_SWITCH):
                packets.append({DP_SWITCH: True})

            for (h, s, v), indices in paint_groups.items():
                for b64 in self._pack_indices(indices, h, s, v, clear=False):
                    packets.append({DP_PAINT_COLOUR: b64})

            if off_indices:
                for b64 in self._pack_indices(off_indices, 0, 0, 0, clear=True):
                    packets.append({DP_PAINT_COLOUR: b64})

            await self.async_send_burst(packets)
            self.dps[DP_WORK_MODE] = "colour"
            self._notify()

    async def async_apply_pattern(
        self,
        fill_hsv: tuple[int, int, int] | None = None,
        segments: list[dict[str, Any]] | None = None,
        repeating_hsv: list[tuple[int, int, int]] | None = None,
    ) -> None:
        """Apply a multi-colour pattern as one tight burst; skips blocked bulbs."""
        async with self._flush_lock:
            self.active_effect = "Custom Per-Bulb"
            packets: list[dict[str, Any]] = []
            if not self.dps.get(DP_SWITCH):
                packets.append({DP_SWITCH: True})

            did_fill = False
            if fill_hsv is not None:
                did_fill = True
                h, s, v = fill_hsv
                packets.append({DP_PAINT_COLOUR: pack_smear_fill(self.bulb_count, h, s, v)})
                for i in range(1, self.bulb_count + 1):
                    self.bulbs[i] = {"on": True, "h": h, "s": s, "v": v}

            if repeating_hsv:
                n = len(repeating_hsv)
                for offset, (h, s, v) in enumerate(repeating_hsv):
                    indices = [
                        i
                        for i in range(offset + 1, self.bulb_count + 1, n)
                        if i not in self.blocked_bulbs
                    ]
                    if not indices:
                        continue
                    clear = v <= 0
                    for b64 in self._pack_indices(indices, h, s, v, clear=clear):
                        packets.append({DP_PAINT_COLOUR: b64})
                    for idx in indices:
                        self.bulbs[idx] = {"on": not clear, "h": h, "s": s, "v": v}

            if segments:
                for seg in segments:
                    indices = [
                        i
                        for i in parse_bulb_spec(seg.get("bulbs"), self.bulb_count)
                        if i not in self.blocked_bulbs
                    ]
                    if not indices:
                        continue
                    clear = bool(seg.get("off", False))
                    h = int(seg.get("h", 0))
                    s = int(seg.get("s", 1000))
                    v = int(seg.get("v", 1000))
                    if clear or v <= 0:
                        clear = True
                    for b64 in self._pack_indices(indices, h, s, v, clear=clear):
                        packets.append({DP_PAINT_COLOUR: b64})
                    for idx in indices:
                        self.bulbs[idx] = {"on": not clear, "h": h, "s": s, "v": v}

            if did_fill and self.blocked_bulbs:
                for eb64 in self._pack_indices(sorted(self.blocked_bulbs), 0, 0, 0, clear=True):
                    packets.append({DP_PAINT_COLOUR: eb64})
                for idx in self.blocked_bulbs:
                    self.bulbs[idx] = {"on": False, "h": 0, "s": 0, "v": 0}

            await self.async_send_burst(packets)
            self.dps[DP_WORK_MODE] = "colour"
            self._notify()

    def close(self) -> None:
        with self._lock:
            self._reset_dev()
