import unittest

from parware.engine.diagnostics import probe_evergreen


class Registry:
    HKEY_CURRENT_USER = 1
    HKEY_LOCAL_MACHINE = 2
    KEY_READ = 4
    KEY_WOW64_32KEY = 8
    KEY_WOW64_64KEY = 16

    def __init__(self, records):
        self.records = records
        self.paths = []

    def OpenKey(self, hive, path, reserved, access):
        self.paths.append(path)
        item = self.records.get((hive, access))
        if isinstance(item, Exception):
            raise item
        if item is None:
            raise FileNotFoundError()
        class Key:
            def __enter__(self): return item
            def __exit__(self, *args): pass
        return Key()

    def QueryValueEx(self, key, name):
        if isinstance(key, Exception): raise key
        return key, 1


class RuntimeDiagnosticsTests(unittest.TestCase):
    def test_not_windows_is_unknown(self):
        result = probe_evergreen(platform="linux")
        self.assertEqual(result.state, "unknown")
        self.assertIsNone(result.version)

    def test_registrations_and_missing(self):
        registry = Registry({(2, 20): "130.0.2849.68"})
        result = probe_evergreen(platform="win32", registry=registry)
        self.assertEqual((result.state, result.version), ("registered", "130.0.2849.68"))
        self.assertIn("not tested", result.detail)
        self.assertTrue(all("{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" in path for path in registry.paths))
        result = probe_evergreen(platform="win32", registry=Registry({}))
        self.assertEqual(result.state, "not_registered")
        self.assertIn("fixed-version", result.detail)

    def test_access_denied_or_invalid_is_not_a_negative_detection(self):
        for value in (PermissionError("denied"), "0.0.0.0", "invalid", 123):
            result = probe_evergreen(platform="win32", registry=Registry({(1, 12): value}))
            self.assertEqual(result.state, "unknown")
            self.assertIsNone(result.version)

    def test_valid_registration_wins_after_inaccessible_view(self):
        registry = Registry({(1, 12): PermissionError(), (2, 20): "140.0.1.2"})
        self.assertEqual(probe_evergreen(platform="win32", registry=registry).version, "140.0.1.2")
