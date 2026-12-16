import tempfile
import unittest
from pathlib import Path

from parware.permissions import PermissionStore, action_for_preference, normalize_origin, validate_kind


class PermissionTests(unittest.TestCase):
    def test_allow_is_never_an_automatic_grant(self):
        self.assertEqual(action_for_preference("allow"), "confirm")
        self.assertEqual(action_for_preference("ask"), "confirm")
        self.assertEqual(action_for_preference("deny"), "deny")
        with self.assertRaises(ValueError): action_for_preference("unknown")

    def test_origins_are_canonical_and_include_ports(self):
        self.assertEqual(normalize_origin("HTTPS://Example.COM:443/path?q=x"), "https://example.com")
        self.assertEqual(normalize_origin("https://EXAMPLE.com:444/"), "https://example.com:444")
        self.assertEqual(normalize_origin("https://xn--bcher-kva.example/"), "https://xn--bcher-kva.example")
        self.assertEqual(normalize_origin("http://[::1]:80/"), "http://[::1]")
        self.assertNotEqual(normalize_origin("https://example.com./"), normalize_origin("https://example.com/"))

    def test_invalid_and_opaque_origins_are_rejected(self):
        for value in ("file:///tmp/a", "null", "https://user@example.com", "https://example.com\\@bad", "https://example.com:99999", "https://bad host/", "https://bücher.example/", "https://bad%2ehost/", "https://[fe80::1%25eth0]/"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_origin(value)
        for kind in (0, 14, True, "1"):
            with self.assertRaises(ValueError): validate_kind(kind)

    def test_persistence_is_per_origin_and_kind_and_reset_means_ask(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "permissions.sqlite3"
            store = PermissionStore(path)
            self.assertEqual(store.get("https://example.com/a", 1), "ask")
            store.set("https://EXAMPLE.com:443/a", 1, "deny")
            store.set("https://example.com", 2, "allow")
            store.set("https://example.com:8443", 1, "deny")
            store = PermissionStore(path)
            self.assertEqual(store.get("https://example.com", 1), "deny")
            self.assertEqual(store.get("https://example.com", 2), "allow")
            self.assertEqual(store.get("http://example.com", 1), "ask")
            self.assertEqual(len(store.list()), 3)
            store.set("https://example.com", 1, "ask")
            self.assertEqual(store.get("https://example.com", 1), "ask")
            store.reset_all()
            self.assertEqual(store.list(), [])
            with self.assertRaises(ValueError): store.set("https://example.com", 1, "yes")
