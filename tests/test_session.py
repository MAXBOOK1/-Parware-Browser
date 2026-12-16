import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from parware.session import Session, SessionStore, tab_session_url


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "session.json"
        self.store = SessionStore(self.path)

    def tearDown(self): self.tmp.cleanup()

    def test_snapshot_prefers_navigation_in_flight_and_respects_home(self):
        self.assertEqual(tab_session_url(False, True, None, "https://old.example/", "https://new.example/"), "https://new.example/")
        self.assertEqual(tab_session_url(False, True, None, "https://old.example/", None), "https://old.example/")
        self.assertIsNone(tab_session_url(True, True, None, "https://old.example/", "https://new.example/"))
        self.assertEqual(tab_session_url(True, False, "https://restore.example/", "", None), "https://restore.example/")
        self.assertIsNone(tab_session_url(False, True, None, "", None))

    def test_round_trip_and_clear(self):
        self.assertIsNone(self.store.load())
        value = Session((None, "https://example.org/a?q=1", "http://localhost/"), 1)
        self.store.save(value)
        self.assertEqual(SessionStore(self.path).load(), value)
        self.store.clear()
        self.assertIsNone(self.store.load())

    def test_invalid_sessions_are_rejected(self):
        cases = [Session((), 0), Session((None,), 1), Session((None,), True),
                 Session(("file:///etc/passwd",), 0), Session(("https://user@example.com/",), 0),
                 Session((None,) * 51, 0), Session(("https://example.com/" + "a" * 8192,), 0)]
        for value in cases:
            with self.subTest(value=value), self.assertRaises(ValueError): self.store.save(value)

    def test_bad_file_preserved_and_atomic_failure(self):
        self.path.write_text("{bad")
        with self.assertRaises(ValueError): self.store.load()
        self.assertEqual(self.path.read_text(), "{bad")
        good = Session(("https://example.org/",), 0)
        self.store.save(good)
        with patch("parware.session.os.replace", side_effect=OSError("failure")):
            with self.assertRaises(OSError): self.store.save(Session((None,), 0))
        self.assertEqual(self.store.load(), good)
        self.assertFalse(list(self.path.parent.glob(".session-*.tmp")))
