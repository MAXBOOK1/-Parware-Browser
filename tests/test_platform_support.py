import unittest
from unittest.mock import patch

from parware.platform_support import supports_native_bridge


class PlatformSupportTests(unittest.TestCase):
    def check(self, system, tag, size):
        with patch("parware.platform_support.sys.platform", system), patch("parware.platform_support.sysconfig.get_platform", return_value=tag), patch("parware.platform_support.struct.calcsize", return_value=size):
            return supports_native_bridge()

    def test_requires_windows_x64_python_abi(self):
        self.assertTrue(self.check("win32", "win-amd64", 8))
        self.assertFalse(self.check("win32", "win32", 4))
        self.assertFalse(self.check("win32", "win-arm64", 8))
        self.assertFalse(self.check("win32", "win-amd64", 4))
        self.assertFalse(self.check("linux", "linux-x86_64", 8))

    def test_app_shutdown_runs_if_event_loop_returns_or_raises(self):
        import sys
        import types
        from parware import __main__ as entry

        class FakeApp:
            fail = False
            def __init__(self, _args): pass
            def setOrganizationName(self, _name): pass
            def setApplicationName(self, _name): pass
            def exec(self):
                if self.fail: raise RuntimeError("event loop failure")
                return 23

        windows = []
        class FakeWindow:
            def __init__(self, _dll): self.closed = False; windows.append(self)
            def show(self): pass
            def shutdown(self): self.closed = True

        fake_widgets = types.ModuleType("PySide6.QtWidgets")
        fake_widgets.QApplication = FakeApp
        fake_window = types.ModuleType("parware.window")
        fake_window.BrowserWindow = FakeWindow
        with patch.object(entry.sys, "platform", "win32"), patch.object(entry, "supports_native_bridge", return_value=True), patch.dict(sys.modules, {"PySide6.QtWidgets": fake_widgets, "parware.window": fake_window}):
            self.assertEqual(entry.main(), 23)
            self.assertTrue(windows[-1].closed)
            FakeApp.fail = True
            with self.assertRaisesRegex(RuntimeError, "event loop failure"): entry.main()
            self.assertTrue(windows[-1].closed)
