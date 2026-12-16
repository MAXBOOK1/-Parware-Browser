"""Offscreen UI contract tests with an explicitly fake bridge, not WebView2 tests."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication
except ImportError as exc:
    QT_IMPORT_ERROR = str(exc)
    QApplication = None

if QApplication:
    from parware.window import BrowserWindow, HOME

if QApplication:
    class FakeBridge(QObject):
        ready = Signal()
        source_changed = Signal(str)
        navigation_completed = Signal(bool)
        error = Signal(str)
        history_changed = Signal(bool, bool)
        def __init__(self, *_args):
            super().__init__()
            self.calls = []
            self.closed = False
        def navigate(self, url): self.calls.append(("navigate", url))
        def back(self): self.calls.append(("back",))
        def forward(self): self.calls.append(("forward",))
        def reload(self): self.calls.append(("reload",))
        def resize(self, width, height): self.calls.append(("resize", width, height))
        def close(self): self.closed = True


@unittest.skipIf(QApplication is None, "Qt Widgets unavailable: " + (QT_IMPORT_ERROR if QApplication is None else ""))
class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setApplicationName("ParwareTest")

    def setUp(self):
        self.patch = patch("parware.window.WebViewBridge", FakeBridge)
        self.patch.start()
        self.window = BrowserWindow(Path("unused.dll"))
        self.app.processEvents()
        self.bridge = self.window._bridge

    def tearDown(self):
        self.window.close()
        self.patch.stop()

    def test_ready_navigation_history_and_closure(self):
        self.assertFalse(self.window.address.isEnabled())
        self.bridge.ready.emit()
        self.assertTrue(self.window.address.isEnabled())
        self.assertIn(("navigate", HOME), self.bridge.calls)
        self.window.address.setText("example.com")
        self.window.navigate_input()
        self.assertIn(("navigate", "https://example.com"), self.bridge.calls)
        self.bridge.source_changed.emit("https://example.com/")
        self.assertEqual(self.window.address.text(), "https://example.com/")
        self.bridge.history_changed.emit(True, False)
        self.assertTrue(self.window.back_action.isEnabled())
        self.assertFalse(self.window.forward_action.isEnabled())
        self.window.back_action.trigger()
        self.window.reload_action.trigger()
        self.assertIn(("back",), self.bridge.calls)
        self.assertIn(("reload",), self.bridge.calls)
        self.window.close()
        self.assertTrue(self.bridge.closed)

    def test_invalid_address_and_engine_error(self):
        self.bridge.ready.emit()
        count = len(self.bridge.calls)
        self.window.address.setText("javascript:alert(1)")
        self.window.navigate_input()
        self.assertEqual(count, len(self.bridge.calls))
        self.assertIn("Unsupported", self.window.statusBar().currentMessage())
        self.bridge.error.emit("runtime error")
        self.assertIn("runtime error", self.window.statusBar().currentMessage())
