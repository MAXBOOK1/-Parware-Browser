"""SQLite persistence; each operation uses its own short-lived connection."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit


def validate_url(url: str) -> str:
    value = url.strip()
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname or parts.username is not None or parts.password is not None:
            raise ValueError("Enter an HTTP or HTTPS URL without credentials.")
        _ = parts.port
        if any(ord(c) < 32 or c.isspace() for c in value):
            raise ValueError("URL contains invalid characters.")
    except ValueError as exc:
        raise ValueError("Enter a valid HTTP or HTTPS URL without credentials.") from exc
    return value


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS bookmark_folders (id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE);
                CREATE TABLE IF NOT EXISTS bookmarks (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL, visited_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS history_recent ON history(id DESC);
                CREATE INDEX IF NOT EXISTS history_visited ON history(visited_at DESC, id DESC);
                CREATE TABLE IF NOT EXISTS shortcuts (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(bookmarks)")}
            if "folder_id" not in columns:
                db.execute("ALTER TABLE bookmarks ADD COLUMN folder_id INTEGER REFERENCES bookmark_folders(id) ON DELETE SET NULL")
            if db.execute("SELECT 1 FROM metadata WHERE key='shortcuts_seeded'").fetchone() is None:
                db.executemany("INSERT OR IGNORE INTO shortcuts(title,url) VALUES(?,?)", [
                    ("Google", "https://www.google.com/"), ("YouTube", "https://www.youtube.com/"),
                    ("GitHub", "https://github.com/"), ("X", "https://x.com/"),
                    ("Roblox", "https://www.roblox.com/")])
                db.execute("INSERT OR IGNORE INTO metadata(key,value) VALUES('shortcuts_seeded','1')")

    def _connect(self):
        db = sqlite3.connect(str(self.path), timeout=2)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def add_history(self, title, url):
        url = validate_url(url)
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO history(title,url,visited_at) VALUES(?,?,?)", (title.strip() or url, url, datetime.now(timezone.utc).isoformat()))

    def history(self, limit=500):
        if not 1 <= limit <= 5000:
            raise ValueError("History limit must be between 1 and 5000.")
        with closing(self._connect()) as db:
            return db.execute("SELECT id,title,url,visited_at FROM history ORDER BY visited_at DESC, id DESC LIMIT ?", (limit,)).fetchall()

    def delete_history(self, ids):
        ids = tuple(ids)
        if not ids or len(ids) > 5000 or any(type(value) is not int or value < 1 for value in ids):
            raise ValueError("Invalid history selection.")
        with closing(self._connect()) as db, db:
            db.executemany("DELETE FROM history WHERE id=?", ((value,) for value in ids))

    def clear_history(self, since=None):
        if since is not None:
            if not isinstance(since, datetime) or since.tzinfo is None or since.utcoffset() is None:
                raise ValueError("History cutoff must be timezone-aware.")
            since = since.astimezone(timezone.utc).isoformat()
        with closing(self._connect()) as db, db:
            if since is None:
                db.execute("DELETE FROM history")
            else:
                db.execute("DELETE FROM history WHERE visited_at>=?", (since,))

    def bookmarks(self):
        with closing(self._connect()) as db:
            return db.execute("SELECT id,title,url FROM bookmarks ORDER BY title COLLATE NOCASE, id").fetchall()

    def add_bookmark(self, title, url):
        url = validate_url(url)
        with closing(self._connect()) as db, db:
            cursor = db.execute("INSERT INTO bookmarks(title,url) VALUES(?,?)", (title.strip() or url, url))
            return cursor.lastrowid

    def edit_bookmark(self, bookmark_id, title, url):
        url = validate_url(url)
        with closing(self._connect()) as db, db:
            cursor = db.execute("UPDATE bookmarks SET title=?,url=? WHERE id=?", (title.strip() or url, url, bookmark_id))
            if cursor.rowcount != 1:
                raise ValueError("Bookmark no longer exists.")

    def delete_bookmark(self, bookmark_id):
        with closing(self._connect()) as db, db:
            cursor = db.execute("DELETE FROM bookmarks WHERE id=?", (bookmark_id,))
            if cursor.rowcount != 1:
                raise ValueError("Bookmark no longer exists.")

    def bookmark_folders(self):
        with closing(self._connect()) as db:
            return db.execute("SELECT id,name FROM bookmark_folders ORDER BY name COLLATE NOCASE, id").fetchall()

    @staticmethod
    def _folder_name(name):
        name = name.strip()
        if not name or len(name) > 80:
            raise ValueError("Folder name must be 1–80 characters.")
        return name

    def add_folder(self, name):
        with closing(self._connect()) as db, db:
            return db.execute("INSERT INTO bookmark_folders(name) VALUES(?)", (self._folder_name(name),)).lastrowid

    def rename_folder(self, folder_id, name):
        with closing(self._connect()) as db, db:
            if db.execute("UPDATE bookmark_folders SET name=? WHERE id=?", (self._folder_name(name), folder_id)).rowcount != 1:
                raise ValueError("Folder no longer exists.")

    def delete_folder(self, folder_id):
        with closing(self._connect()) as db, db:
            if db.execute("DELETE FROM bookmark_folders WHERE id=?", (folder_id,)).rowcount != 1:
                raise ValueError("Folder no longer exists.")

    def move_bookmark(self, bookmark_id, folder_id):
        with closing(self._connect()) as db, db:
            if db.execute("UPDATE bookmarks SET folder_id=? WHERE id=?", (folder_id, bookmark_id)).rowcount != 1:
                raise ValueError("Bookmark no longer exists.")

    def bookmark_entries(self):
        with closing(self._connect()) as db:
            return db.execute("SELECT b.id,b.title,b.url,b.folder_id,f.name FROM bookmarks b LEFT JOIN bookmark_folders f ON f.id=b.folder_id ORDER BY b.title COLLATE NOCASE,b.id").fetchall()

    def shortcuts(self):
        with closing(self._connect()) as db:
            return db.execute("SELECT id,title,url FROM shortcuts ORDER BY id").fetchall()

    def add_shortcut(self, title, url):
        url = validate_url(url)
        title = title.strip()
        if not title or len(title) > 80:
            raise ValueError("Shortcut name must be 1–80 characters.")
        with closing(self._connect()) as db, db:
            return db.execute("INSERT INTO shortcuts(title,url) VALUES(?,?)", (title, url)).lastrowid

    def edit_shortcut(self, shortcut_id, title, url):
        url = validate_url(url)
        title = title.strip()
        if not title or len(title) > 80:
            raise ValueError("Shortcut name must be 1–80 characters.")
        with closing(self._connect()) as db, db:
            if db.execute("UPDATE shortcuts SET title=?,url=? WHERE id=?", (title, url, shortcut_id)).rowcount != 1:
                raise ValueError("Shortcut no longer exists.")

    def delete_shortcut(self, shortcut_id):
        with closing(self._connect()) as db, db:
            if db.execute("DELETE FROM shortcuts WHERE id=?", (shortcut_id,)).rowcount != 1:
                raise ValueError("Shortcut no longer exists.")
