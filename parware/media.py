"""User-initiated top-level HTML media commands and untrusted result parsing.

No persistent script, polling, host objects, or cross-frame access. Exactly one
media element is required so a command never guesses among multiple players.
"""
from dataclasses import dataclass
import json
import math

COMMANDS = frozenset(("refresh", "play", "pause", "back", "forward", "volume_up", "volume_down"))
MAX_RESULT = 8192


@dataclass(frozen=True)
class MediaSnapshot:
    href: str
    clock: float
    title: str
    source: str
    paused: bool
    position: float | None
    duration: float | None
    volume: float
    muted: bool


def media_script(command: str, href: str, clock: float | None, source: str | None = None) -> str:
    if command not in COMMANDS or not isinstance(href, str) or not href or len(href) > 8192:
        raise ValueError("Invalid media command")
    if clock is not None and (type(clock) not in (int, float) or not math.isfinite(clock) or clock < 0):
        raise ValueError("Invalid document identity")
    if command != "refresh" and (clock is None or not isinstance(source, str) or not source or len(source) > 2048):
        raise ValueError("Refresh media state before sending a command")
    # json.dumps safely quotes untrusted URLs; commands are allowlisted constants.
    arguments = json.dumps([command, href, clock, source], ensure_ascii=True, allow_nan=False)
    return r'''((command, expected, stamp, expectedSource) => {
 try {
  if (location.href !== expected || (stamp !== null && performance.timeOrigin !== stamp)) return {status:"changed"};
  const items = document.querySelectorAll('video,audio');
  if (items.length !== 1) return {status:items.length ? "multiple" : "none"};
  const m = items[0];
  const source = m.currentSrc || m.src || "";
  if (typeof source !== "string" || !source || source.length > 2048) return {status:"source"};
  if (expectedSource !== null && source !== expectedSource) return {status:"changed"};
  switch (command) {
   case "play": { const p = m.play(); if (p && typeof p.catch === "function") p.catch(() => {}); break; }
   case "pause": m.pause(); break;
   case "back": m.currentTime = Math.max(0, m.currentTime - 10); break;
   case "forward": m.currentTime = Number.isFinite(m.duration) ? Math.min(m.duration, m.currentTime + 10) : m.currentTime + 10; break;
   case "volume_up": m.volume = Math.min(1, m.volume + 0.1); break;
   case "volume_down": m.volume = Math.max(0, m.volume - 0.1); break;
  }
  return {status:"ok", href:location.href, clock:performance.timeOrigin,
   title:String(document.title).slice(0,256), source, paused:m.paused,
   position:Number.isFinite(m.currentTime) ? m.currentTime : null,
   duration:Number.isFinite(m.duration) ? m.duration : null,
   volume:m.volume, muted:m.muted};
 } catch (_) { return {status:"error"}; }
})(...''' + arguments + r''')'''


def parse_media_result(raw: str, expected_href: str) -> MediaSnapshot:
    if not isinstance(raw, str) or len(raw) > MAX_RESULT:
        raise ValueError("Invalid media response")
    try:
        value = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid number")))
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError("Invalid media response") from exc
    if not isinstance(value, dict): raise ValueError("Media state unavailable")
    status = value.get("status")
    errors = {"none": "No top-level audio or video element found.", "multiple": "Multiple media elements found; use the website controls.", "changed": "Page changed; refresh media state.", "error": "The website rejected the media operation.", "source": "Media source is unavailable; use the website controls."}
    if status != "ok": raise ValueError(errors.get(status, "Media state unavailable") if isinstance(status, str) else "Media state unavailable")
    if value.get("href") != expected_href or not isinstance(value.get("title"), str) or len(value["title"]) > 256:
        raise ValueError("Invalid media response")
    if not isinstance(value.get("source"), str) or not value["source"] or len(value["source"]) > 2048:
        raise ValueError("Invalid media response")
    if type(value.get("paused")) is not bool or type(value.get("muted")) is not bool:
        raise ValueError("Invalid media response")
    def number(key, *, nullable=False, maximum=1e12):
        item = value.get(key)
        if nullable and item is None: return None
        if type(item) not in (int, float) or not 0 <= item <= maximum or not math.isfinite(item):
            raise ValueError("Invalid media response")
        return float(item)
    return MediaSnapshot(expected_href, number("clock", maximum=1e16), value["title"], value["source"], value["paused"],
                         number("position", nullable=True), number("duration", nullable=True),
                         number("volume", maximum=1), value["muted"])
