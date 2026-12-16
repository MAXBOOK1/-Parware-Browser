"""Origin-scoped permission preferences; no operation grants a permission.

WebView2 events, not these preferences alone, must gate a real request. A saved
allow is a preference to present to the user, never permission to auto-grant.
"""
from contextlib import closing
import ipaddress
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

PERMISSION_KINDS = {
    1: "Microphone", 2: "Camera", 3: "Location", 4: "Notifications",
    5: "Sensors", 6: "Clipboard read", 7: "Multiple automatic downloads",
    8: "File read/write", 9: "Autoplay", 10: "Local fonts",
    11: "MIDI system exclusive", 12: "Window management", 13: "Persistent storage",
}
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z", re.ASCII)


def normalize_origin(uri: str) -> str:
    """Conservatively canonicalize an HTTP(S) origin; reject opaque origins."""
    if not isinstance(uri, str) or not uri or len(uri) > 8192:
        raise ValueError("Invalid permission origin")
    if any(ord(ch) < 33 or ord(ch) == 127 for ch in uri) or "\\" in uri:
        raise ValueError("Invalid permission origin")
    try:
        parsed = urlsplit(uri)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError("Unsupported permission origin")
        host, port = parsed.hostname, parsed.port
        if "%" in host or not host.isascii():
            raise ValueError("Invalid host")
        try:
            ip = ipaddress.ip_address(host)
            host = f"[{ip.compressed}]" if ip.version == 6 else ip.compressed
        except ValueError:
            if ":" in host:
                raise ValueError("Invalid IP address")
            host = host.encode("idna").decode("ascii").lower()
            # Preserve a trailing DNS dot: it is part of the serialized origin.
            labels = host[:-1].split(".") if host.endswith(".") else host.split(".")
            if len(host) > 253 or any(not _LABEL.fullmatch(label) for label in labels):
                raise ValueError("Invalid host")
        scheme = parsed.scheme.lower()
        if port is not None and port != (443 if scheme == "https" else 80):
            host += f":{port}"
        return f"{scheme}://{host}"
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Invalid permission origin") from exc


def validate_kind(kind: int) -> int:
    if type(kind) is not int or kind not in PERMISSION_KINDS:
        raise ValueError("Unsupported permission kind")
    return kind


def action_for_preference(preference: str) -> str:
    """Only deny may be automatic; a stored allow still requires confirmation."""
    if preference == "deny": return "deny"
    if preference in ("ask", "allow"): return "confirm"
    raise ValueError("Invalid permission preference")


class PermissionStore:
    """SQLite preferences, created lazily; call from a background worker."""
    def __init__(self, path: Path):
        self.path = Path(path)

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(str(self.path), timeout=2)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS permissions (origin TEXT NOT NULL, kind INTEGER NOT NULL, decision TEXT NOT NULL CHECK(decision IN ('allow','deny')), PRIMARY KEY(origin,kind))")
            return db
        except Exception:
            db.close()
            raise

    def get(self, origin, kind):
        origin, kind = normalize_origin(origin), validate_kind(kind)
        with closing(self._connect()) as db:
            row = db.execute("SELECT decision FROM permissions WHERE origin=? AND kind=?", (origin, kind)).fetchone()
        return row[0] if row and row[0] in ("allow", "deny") else "ask"

    def set(self, origin, kind, decision):
        origin, kind = normalize_origin(origin), validate_kind(kind)
        if decision not in ("ask", "allow", "deny"):
            raise ValueError("Invalid permission decision")
        with closing(self._connect()) as db, db:
            if decision == "ask":
                db.execute("DELETE FROM permissions WHERE origin=? AND kind=?", (origin, kind))
            else:
                db.execute("INSERT INTO permissions(origin,kind,decision) VALUES(?,?,?) ON CONFLICT(origin,kind) DO UPDATE SET decision=excluded.decision", (origin, kind, decision))

    def list(self):
        with closing(self._connect()) as db:
            return db.execute("SELECT origin,kind,decision FROM permissions ORDER BY origin,kind").fetchall()

    def reset_all(self):
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM permissions")
