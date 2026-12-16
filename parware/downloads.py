"""Persistence and validated state transitions for a future WebView2 manager.

This module does not start downloads or infer WebView2 events. Callers must
supply confirmed operation observations. Database work must run off the Qt GUI
thread when integrated. Paths and URLs may contain private information.
"""
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

STATES = frozenset({"downloading", "paused", "completed", "failed", "cancelled", "unknown"})
TERMINAL_STATES = frozenset({"completed", "failed", "cancelled"})
TRANSITIONS = {
    "downloading": frozenset({"downloading", "paused", "completed", "failed", "cancelled", "unknown"}),
    "paused": frozenset({"paused", "downloading", "completed", "failed", "cancelled", "unknown"}),
    "completed": frozenset({"completed"}),
    "failed": frozenset({"failed"}),
    "cancelled": frozenset({"cancelled"}),
    "unknown": frozenset({"unknown", "downloading", "paused", "completed", "failed", "cancelled"}),
}


def _text(value, name, maximum, *, empty=False):
    if not isinstance(value, str) or len(value) > maximum or (not empty and not value) or "\x00" in value:
        raise ValueError(f"Invalid {name}.")
    return value


def _count(value, name, *, optional=False):
    if optional and value is None:
        return None
    if type(value) is not int or not 0 <= value <= 9223372036854775807:
        raise ValueError(f"Invalid {name}.")
    return value


@dataclass(frozen=True)
class Download:
    id: str
    source_url: str
    path: str
    status: str
    received_bytes: int = 0
    total_bytes: int | None = None
    error: str = ""
    updated_at: str = ""

    def validate(self):
        _text(self.id, "download ID", 128)
        _text(self.source_url, "source URL", 8192)
        try:
            parts = urlsplit(self.source_url)
            if parts.scheme.lower() not in ("http", "https") or not parts.hostname or parts.username is not None or parts.password is not None:
                raise ValueError("Invalid URL")
            _ = parts.port
            if any(ord(c) < 32 or c.isspace() for c in self.source_url):
                raise ValueError("Invalid URL")
        except ValueError as exc:
            raise ValueError("Invalid source URL.") from exc
        _text(self.path, "download path", 32767)
        if self.status not in STATES:
            raise ValueError("Invalid download status.")
        _count(self.received_bytes, "received bytes")
        _count(self.total_bytes, "total bytes", optional=True)
        _text(self.error, "error", 2048, empty=True)
        _text(self.updated_at, "updated timestamp", 64, empty=True)
        return self

    @property
    def percent(self):
        if self.total_bytes is None or self.total_bytes == 0:
            return None
        return min(100, self.received_bytes * 100 // self.total_bytes)


class DownloadStore:
    """SQLite metadata only. Never deletes, creates, or renames downloaded files."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS downloads (
                id TEXT PRIMARY KEY, source_url TEXT NOT NULL, path TEXT NOT NULL,
                status TEXT NOT NULL, received_bytes INTEGER NOT NULL,
                total_bytes INTEGER, error TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")

    def _connect(self):
        return sqlite3.connect(str(self.path), timeout=2)

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    def add(self, item: Download):
        item = replace(item.validate(), updated_at=self._now())
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO downloads VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (item.id, item.source_url, item.path, item.status, item.received_bytes,
                        item.total_bytes, item.error, item.updated_at))
        return item

    def update(self, ident: str, *, status: str, received_bytes: int, total_bytes: int | None, error: str = "", source_url: str | None = None, path: str | None = None):
        _text(ident, "download ID", 128)
        with closing(self._connect()) as db:
            # Acquire a write lock before reading to make the transition atomic.
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id, source_url, path, status, received_bytes, total_bytes, error, updated_at FROM downloads WHERE id=?", (ident,)).fetchone()
            if row is None:
                raise KeyError("Download no longer exists.")
            old = Download(*row).validate()
            if status not in TRANSITIONS[old.status]:
                raise ValueError("Invalid download state transition.")
            item = replace(old, status=status, received_bytes=received_bytes, total_bytes=total_bytes,
                           source_url=old.source_url if source_url is None else source_url,
                           path=old.path if path is None else path, error=error, updated_at=self._now()).validate()
            db.execute("UPDATE downloads SET status=?, received_bytes=?, total_bytes=?, error=?, updated_at=?, source_url=?, path=? WHERE id=?",
                       (item.status, item.received_bytes, item.total_bytes, item.error, item.updated_at, item.source_url, item.path, ident))
            db.commit()
            return item

    def save_many(self, items):
        """Atomically apply snapshots; a rejected item rolls back the whole batch.

        This is a durable SQLite transaction, not a guarantee against disk or
        operating-system failure. Call on a worker, never the GUI thread.
        """
        items = tuple(items)
        if not items:
            return
        if len(items) > 5000 or any(not isinstance(item, Download) for item in items):
            raise ValueError("Invalid download batch.")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            for original in items:
                item = replace(original.validate(), updated_at=self._now())
                row = db.execute("SELECT status FROM downloads WHERE id=?", (item.id,)).fetchone()
                if row is None:
                    db.execute("INSERT INTO downloads VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                               (item.id, item.source_url, item.path, item.status, item.received_bytes,
                                item.total_bytes, item.error, item.updated_at))
                else:
                    if row[0] not in TRANSITIONS or item.status not in TRANSITIONS[row[0]]:
                        raise ValueError("Invalid download state transition.")
                    db.execute("UPDATE downloads SET source_url=?, path=?, status=?, received_bytes=?, total_bytes=?, error=?, updated_at=? WHERE id=?",
                               (item.source_url, item.path, item.status, item.received_bytes, item.total_bytes,
                                item.error, item.updated_at, item.id))
            db.commit()

    def history(self, limit=500):
        if type(limit) is not int or not 1 <= limit <= 5000:
            raise ValueError("Invalid download history limit.")
        with closing(self._connect()) as db:
            rows = db.execute("SELECT id, source_url, path, status, received_bytes, total_bytes, error, updated_at FROM downloads ORDER BY updated_at DESC, id DESC LIMIT ?", (limit,)).fetchall()
        return [Download(*row).validate() for row in rows]

    def mark_active_unknown(self):
        """After restart, prior active transfers cannot be assumed to survive."""
        with closing(self._connect()) as db, db:
            return db.execute("UPDATE downloads SET status='unknown', updated_at=? WHERE status IN ('downloading', 'paused')", (self._now(),)).rowcount

    def recover_unverified_history(self):
        """Conservatively recover records without proof of final-file ownership.

        Existing schema has no verification provenance, including old completed
        rows. Preserve them but do not assert that their files were verified.
        Run once at startup before later writes enter the ordered queue.
        """
        with closing(self._connect()) as db, db:
            active = db.execute("UPDATE downloads SET status='unknown', updated_at=? WHERE status IN ('downloading', 'paused')", (self._now(),)).rowcount
            completed = db.execute("UPDATE downloads SET status='unknown', error=?, updated_at=? WHERE status='completed'",
                                   ("Previous completion has no recorded file verification", self._now())).rowcount
            return active, completed

    def remove(self, ident):
        _text(ident, "download ID", 128)
        with closing(self._connect()) as db, db:
            cursor = db.execute("DELETE FROM downloads WHERE id=? AND status NOT IN ('downloading', 'paused')", (ident,))
            return cursor.rowcount == 1

    def clear_history(self):
        with closing(self._connect()) as db, db:
            return db.execute("DELETE FROM downloads WHERE status NOT IN ('downloading', 'paused')").rowcount
