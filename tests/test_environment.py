"""Validate target runtime and exact installed distribution versions."""

import importlib.metadata
import platform
import struct
import sys
import unittest

EXPECTED = {
    "PySide6": "6.12.1", "PySide6-WebEngine": "6.12.1.140",
    "PySide6-Addons": "6.12.1", "PySide6-Essentials": "6.12.1",
    "PySide6-Pdf": "6.12.1.140", "shiboken6": "6.12.1",
}


class EnvironmentTests(unittest.TestCase):
    def test_target_interpreter(self):
        self.assertEqual(platform.python_implementation(), "CPython")
        self.assertEqual(sys.version_info[:2], (3, 13))
        self.assertEqual(struct.calcsize("P") * 8, 64)
        self.assertTrue(getattr(sys, "_is_gil_enabled", lambda: False)())

    def test_target_platform(self):
        self.assertEqual(sys.platform, "win32", "Phase 1 target is Windows x64")

    def test_package_versions(self):
        for name, expected in EXPECTED.items():
            with self.subTest(package=name):
                self.assertEqual(importlib.metadata.version(name), expected)

    def test_qt_runtime_version(self):
        from PySide6.QtCore import qVersion
        self.assertEqual(qVersion(), "6.12.1")

    def test_webengine_import_and_versions(self):
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWebEngineCore import (qWebEngineVersion, qWebEngineChromiumVersion,
                                             qWebEngineChromiumSecurityPatchVersion)
        self.assertTrue(QWebEngineView)
        for version in (qWebEngineVersion(), qWebEngineChromiumVersion(), qWebEngineChromiumSecurityPatchVersion()):
            self.assertTrue(version)
