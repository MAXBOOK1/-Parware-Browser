"""Opt-in real WebView2 smoke test. Requires a visible Windows desktop.

Run separately from unit tests after building/copying the native DLL:
  set PARWARE_RUN_WEBVIEW2_TESTS=1
  python -m unittest discover -s integration_tests -v
This starts a loopback HTTP server; it is not a media or casting test.
"""
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer


@unittest.skipUnless(sys.platform == "win32" and os.environ.get("PARWARE_RUN_WEBVIEW2_TESTS") == "1",
                     "Requires Windows, native DLL, WebView2 and explicit opt-in")
class WebView2SmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
            raise unittest.SkipTest("A Windows desktop and native Qt window are required")
        from PySide6.QtWidgets import QApplication
        from tools.webview_test_server import Handler
        cls.app = QApplication.instance() or QApplication([])
        cls.dll = Path(__file__).resolve().parents[1] / "parware" / "parware_webview2.dll"
        if not cls.dll.is_file():
            raise RuntimeError(f"Native bridge DLL missing: {cls.dll}")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def test_create_navigate_and_close(self):
        from PySide6.QtCore import QEventLoop, QTimer, Qt
        from PySide6.QtWidgets import QWidget
        from parware.bridge import WebViewBridge

        # Each wait is bounded. Signals are connected before activate and no
        # assertion relies on a fabricated event or on Internet access.
        def wait_for(predicate, timeout_ms=20000):
            loop = QEventLoop()
            poll = QTimer()
            poll.setInterval(20)
            poll.timeout.connect(lambda: loop.quit() if predicate() else None)
            deadline = QTimer()
            deadline.setSingleShot(True)
            deadline.timeout.connect(loop.quit)
            poll.start()
            deadline.start(timeout_ms)
            if not predicate(): loop.exec()
            poll.stop()
            deadline.stop()
            return predicate()

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            host = QWidget()
            host.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
            host.resize(640, 480)
            host.show()
            bridge = None
            try:
                bridge = WebViewBridge(int(host.winId()), Path(profile), self.dll, host)
                ready, errors, starts, completions, sources = [], [], [], [], []
                bridge.ready.connect(lambda: ready.append(True))
                bridge.error.connect(errors.append)
                bridge.navigation_started.connect(starts.append)
                bridge.navigation_completed.connect(lambda nav_id, success: completions.append((nav_id, success)))
                bridge.source_changed.connect(sources.append)
                bridge.activate()
                self.assertTrue(wait_for(lambda: bool(ready or errors)), "Timed out initializing WebView2")
                self.assertFalse(errors, f"WebView2 initialization error: {errors}")
                bridge.resize(640, 480)
                url = f"http://127.0.0.1:{self.server.server_port}/"
                starts.clear()
                completions.clear()
                bridge.navigate(url)
                def finished():
                    return (bool(errors) or (bool(starts) and bool(completions)
                            and completions[-1][0] == starts[-1]
                            and any(source.startswith(url) for source in sources)))
                self.assertTrue(wait_for(finished), "Timed out navigating")
                self.assertFalse(errors, f"WebView2 error: {errors}")
                self.assertTrue(completions[-1][1], f"Navigation failed: {completions}")
                bridge.open_downloads()  # Visual dialog still needs manual verification.
                clear_results = []
                bridge.website_data_cleared.connect(clear_results.append)
                bridge.clear_website_data(1)  # Isolated temporary profile only.
                self.assertTrue(wait_for(lambda: bool(clear_results)), "Timed out clearing cookies")
                self.assertGreaterEqual(clear_results[-1], 0, f"Clear failed: {clear_results}")
            finally:
                if bridge is not None:
                    bridge.close()
                    bridge.close()  # idempotent
                host.close()
                self.app.processEvents()
