import sqlite3
import tempfile
from datetime import datetime, timezone
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from parware.storage import Store, validate_url


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "library.sqlite3"
        self.store = Store(self.path)

    def tearDown(self): self.tmp.cleanup()

    def test_bookmark_crud_and_reopen(self):
        ident = self.store.add_bookmark("Example", "https://example.org")
        self.assertEqual(Store(self.path).bookmarks(), [(ident, "Example", "https://example.org")])
        self.store.edit_bookmark(ident, "Updated", "http://example.com/a")
        self.assertEqual(self.store.bookmarks(), [(ident, "Updated", "http://example.com/a")])
        self.store.delete_bookmark(ident)
        self.assertEqual(Store(self.path).bookmarks(), [])
        with self.assertRaises(ValueError): self.store.delete_bookmark(ident)
        with self.assertRaises(ValueError): self.store.edit_bookmark(ident, "Missing", "https://x.org")

    def test_duplicate_rejected_and_original_preserved(self):
        self.store.add_bookmark("one", "https://example.org")
        with self.assertRaises(sqlite3.IntegrityError): self.store.add_bookmark("two", "https://example.org")
        self.assertEqual(self.store.bookmarks()[0][1], "one")

    def test_history_order_limit_and_persistence(self):
        self.store.add_history("first", "https://example.com/1")
        self.store.add_history("", "https://example.com/2")
        rows = Store(self.path).history(1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1:3], ("https://example.com/2", "https://example.com/2"))
        with self.assertRaises(ValueError): self.store.history(0)
        self.store.clear_history()
        self.assertEqual(self.store.history(), [])

    def test_concurrent_connections(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda i: self.store.add_history(str(i), f"https://example.com/{i}"), range(20)))
        self.assertEqual(len(self.store.history()), 20)

    def test_url_rejection(self):
        for url in ("", "file:///etc/passwd", "javascript:alert(1)", "https://a:b@example.org", "https://@example.org", "https://example.com:99999", "https://example.com/hello world", "http://[broken"):
            with self.subTest(url=url), self.assertRaises(ValueError): validate_url(url)

    def test_shortcut_crud_and_seed_only_once(self):
        original = self.store.shortcuts()
        self.assertEqual([row[1] for row in original], ["Google", "YouTube", "GitHub", "X", "Roblox"])
        key = self.store.add_shortcut("Example", "https://example.org/")
        self.store.edit_shortcut(key, "Updated", "https://example.net/")
        self.assertIn((key, "Updated", "https://example.net/"), Store(self.path).shortcuts())
        with self.assertRaises(sqlite3.IntegrityError): self.store.add_shortcut("Duplicate", "https://example.net/")
        with self.assertRaises(ValueError): self.store.add_shortcut("", "https://example.com/")
        with self.assertRaises(ValueError): self.store.edit_shortcut(key, "Name", "file:///etc/passwd")
        for row in self.store.shortcuts(): self.store.delete_shortcut(row[0])
        self.assertEqual(Store(self.path).shortcuts(), [])
        with self.assertRaises(ValueError): self.store.delete_shortcut(key)

    def test_history_delete_selected_and_time_range(self):
        with sqlite3.connect(self.path) as db:
            db.executemany("INSERT INTO history(title,url,visited_at) VALUES(?,?,?)", [
                ("old", "https://example.org/old", "2020-01-01T00:00:00+00:00"),
                ("new", "https://example.org/new", "2024-01-01T00:00:00+00:00"),
                ("latest", "https://example.org/latest", "2025-01-01T00:00:00+00:00")])
        rows = self.store.history()
        self.assertEqual([row[1] for row in rows], ["latest", "new", "old"])
        self.store.delete_history([rows[1][0]])
        self.assertEqual([row[1] for row in self.store.history()], ["latest", "old"])
        self.store.clear_history(datetime(2024, 1, 1, tzinfo=timezone.utc))
        self.assertEqual([row[1] for row in self.store.history()], ["old"])
        with self.assertRaises(ValueError): self.store.clear_history(datetime(2024, 1, 1))
        with self.assertRaises(ValueError): self.store.delete_history([])

    def test_bookmark_folders_migration_and_delete_preserves_bookmarks(self):
        folder = self.store.add_folder("Work")
        bookmark = self.store.add_bookmark("Docs", "https://example.org/")
        self.store.move_bookmark(bookmark, folder)
        self.assertEqual(self.store.bookmark_entries(), [(bookmark, "Docs", "https://example.org/", folder, "Work")])
        self.store.rename_folder(folder, "Research")
        self.assertEqual(Store(self.path).bookmark_folders(), [(folder, "Research")])
        with self.assertRaises(sqlite3.IntegrityError): self.store.add_folder("research")
        with self.assertRaises(sqlite3.IntegrityError): self.store.move_bookmark(bookmark, folder + 1000)
        self.store.delete_folder(folder)
        self.assertEqual(self.store.bookmark_entries(), [(bookmark, "Docs", "https://example.org/", None, None)])
        with self.assertRaises(ValueError): self.store.delete_folder(folder)

    def test_legacy_bookmark_schema_is_migrated(self):
        old = Path(self.tmp.name) / "legacy.sqlite3"
        with sqlite3.connect(old) as db:
            db.execute("CREATE TABLE bookmarks(id INTEGER PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL UNIQUE)")
            db.execute("INSERT INTO bookmarks(title,url) VALUES('Legacy','https://example.net/')")
        migrated = Store(old)
        self.assertEqual(migrated.bookmark_entries()[0][1:], ("Legacy", "https://example.net/", None, None))
        folder = migrated.add_folder("Saved")
        migrated.move_bookmark(migrated.bookmark_entries()[0][0], folder)
        self.assertEqual(Store(old).bookmark_entries()[0][4], "Saved")
