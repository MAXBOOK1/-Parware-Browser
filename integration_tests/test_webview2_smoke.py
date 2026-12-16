"""Opt-in real WebView2 smoke test. Requires a visible Windows desktop.

Run separately from unit tests after building/copying the native DLL:
  set PARWARE_RUN_WEBVIEW2_TESTS=1
  python -m unittest discover -s integration_tests -v
This starts a loopback HTTP server. It tests a limited media DOM command,
not playback reliability, a download lifecycle, or casting.
"""
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer


@unittest.skipUnless(sys.platform == "win32" and os.environ.get("PARWARE_RUN_WEBVIEW2_TESTS") == "1",
                     "Requires Windows, native DLL and explicit opt-in")
class NativeDLLLoadTests(unittest.TestCase):
    def test_load_and_required_exports(self):
        import ctypes
        dll = Path(__file__).resolve().parents[1] / "parware" / "parware_webview2.dll"
        self.assertTrue(dll.is_file(), f"Build and copy the native DLL first: {dll}")
        library = ctypes.CDLL(str(dll))
        names = ("pw_initialize", "pw_create", "pw_destroy", "pw_resize", "pw_navigate",
                 "pw_back", "pw_forward", "pw_reload", "pw_stop", "pw_open_downloads",
                 "pw_media_script", "pw_set_audio_muted", "pw_permission_response", "pw_clear_website_data",
                 "pw_download_action", "pw_download_release")
        for name in names:
            with self.subTest(export=name): self.assertTrue(hasattr(library, name), name)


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
        class PermissionHandler(Handler):
            results = []
            def do_GET(self):
                if self.path == "/permission-test":
                    body = (b"<!doctype html><title>Permission integration test</title><script>"
                            b"navigator.geolocation.getCurrentPosition("
                            b"()=>fetch('/permission-result?granted'),"
                            b"e=>fetch('/permission-result?error='+e.code));</script>")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers(); self.wfile.write(body)
                elif self.path.startswith("/permission-result?"):
                    self.results.append(self.path.split("?", 1)[1])
                    self.send_response(204); self.end_headers()
                else:
                    super().do_GET()
        cls.permission_handler = PermissionHandler
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), PermissionHandler)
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
        from parware.media import media_script, parse_media_result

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
                ready, errors, starts, completions, sources, audio, media = [], [], [], [], [], [], []
                bridge.ready.connect(lambda: ready.append(True))
                bridge.error.connect(errors.append)
                bridge.audio_state_changed.connect(lambda playing, muted: audio.append((playing, muted)))
                bridge.media_result.connect(lambda ident, result: media.append((ident, result)))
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
                starts.clear(); completions.clear()
                bridge.reload()
                self.assertTrue(wait_for(finished), "Timed out reloading")
                self.assertFalse(errors, f"WebView2 error: {errors}")
                self.assertTrue(completions[-1][1], f"Reload failed: {completions}")
                # DOM identity detects an unexpected document, but is NOT a
                # screenshot or evidence that pixels reached the screen.
                import json
                request = bridge.new_media_request_id()
                bridge.execute_media_script(request, "document.querySelector('h1')?.textContent")
                self.assertTrue(wait_for(lambda: bool(media and media[-1][0] == request)), "Fixture DOM check timed out")
                self.assertEqual(json.loads(media[-1][1]), "Local WebView2 integration fixture")
                self.assertTrue(wait_for(lambda: bool(audio)), "No WebView2 audio-state event")
                bridge.set_audio_muted(True)
                self.assertTrue(wait_for(lambda: bool(audio and audio[-1][1])), "Mute state did not update")
                bridge.set_audio_muted(False)
                self.assertTrue(wait_for(lambda: bool(audio and not audio[-1][1])), "Unmute state did not update")
                request = bridge.new_media_request_id()
                bridge.execute_media_script(request, media_script("refresh", url, None))
                self.assertTrue(wait_for(lambda: bool(media and media[-1][0] == request)), "Media snapshot timed out")
                snapshot = parse_media_result(media[-1][1], url)
                request = bridge.new_media_request_id()
                bridge.execute_media_script(request, media_script("volume_down", url, snapshot.clock, snapshot.source))
                self.assertTrue(wait_for(lambda: bool(media and media[-1][0] == request)), "Media volume command timed out")
                changed = parse_media_result(media[-1][1], url)
                self.assertAlmostEqual(changed.volume, max(0, snapshot.volume - .1), places=4)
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

    def test_geolocation_permission_event_and_real_denial(self):
        # Requires Windows location services and a WebView2 runtime that raises
        # this event for loopback. No synthetic native callback is injected.
        from PySide6.QtCore import QEventLoop, QTimer, Qt
        from PySide6.QtWidgets import QWidget
        from parware.bridge import WebViewBridge

        def wait_for(predicate):
            loop, poll, deadline = QEventLoop(), QTimer(), QTimer()
            poll.setInterval(20)
            poll.timeout.connect(lambda: loop.quit() if predicate() else None)
            deadline.setSingleShot(True); deadline.timeout.connect(loop.quit)
            poll.start(); deadline.start(20000)
            if not predicate(): loop.exec()
            poll.stop(); deadline.stop()
            return predicate()

        self.permission_handler.results.clear()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            host = QWidget(); host.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
            host.resize(640, 480); host.show()
            bridge = None
            try:
                bridge = WebViewBridge(int(host.winId()), Path(profile), self.dll, host)
                ready, errors, requests = [], [], []
                bridge.ready.connect(lambda: ready.append(True))
                bridge.error.connect(errors.append)
                bridge.permission_requested.connect(lambda *args: requests.append(args))
                bridge.activate()
                self.assertTrue(wait_for(lambda: bool(ready or errors)), "WebView2 initialization timed out")
                self.assertFalse(errors, errors)
                bridge.navigate(f"http://127.0.0.1:{self.server.server_port}/permission-test")
                self.assertTrue(wait_for(lambda: bool(requests or errors)), "No geolocation permission event; check Windows location and runtime")
                self.assertFalse(errors, errors)
                ident, kind, origin, _gesture = requests[0]
                self.assertEqual(kind, 3)
                self.assertTrue(origin.startswith(f"http://127.0.0.1:{self.server.server_port}"), origin)
                bridge.permission_response(ident, False)
                self.assertTrue(wait_for(lambda: bool(self.permission_handler.results)), "The page did not receive the decision")
                self.assertEqual(self.permission_handler.results[-1], "error=1")
            finally:
                if bridge is not None: bridge.close()
                host.close(); self.app.processEvents()

    def test_two_controllers_and_reload_after_first_closes(self):
        from PySide6.QtCore import QEventLoop, QTimer, Qt
        from PySide6.QtWidgets import QWidget
        from parware.bridge import WebViewBridge

        def wait_for(predicate):
            loop, poll, deadline = QEventLoop(), QTimer(), QTimer()
            poll.setInterval(20)
            poll.timeout.connect(lambda: loop.quit() if predicate() else None)
            deadline.setSingleShot(True); deadline.timeout.connect(loop.quit)
            poll.start(); deadline.start(20000)
            if not predicate(): loop.exec()
            poll.stop(); deadline.stop()
            return predicate()

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            hosts, bridges, events = [], [], [{"ready": False, "errors": [], "sources": [], "starts": [], "completed": []} for _ in range(2)]
            try:
                for i in range(2):
                    host = QWidget(); host.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
                    host.resize(480, 320); host.show(); hosts.append(host)
                    bridge = WebViewBridge(int(host.winId()), Path(profile), self.dll, host); bridges.append(bridge)
                    state = events[i]
                    bridge.ready.connect(lambda s=state: s.update(ready=True))
                    bridge.error.connect(state["errors"].append)
                    bridge.source_changed.connect(state["sources"].append)
                    bridge.navigation_started.connect(state["starts"].append)
                    bridge.navigation_completed.connect(lambda ident, success, s=state: s["completed"].append((ident, success)))
                    bridge.activate()
                self.assertTrue(wait_for(lambda: all(s["ready"] or s["errors"] for s in events)), "Controller initialization timed out")
                self.assertFalse(any(s["errors"] for s in events), events)
                base = f"http://127.0.0.1:{self.server.server_port}"
                paths = ("/", "/check-cookie")
                for i, path in enumerate(paths):
                    events[i]["starts"].clear(); events[i]["completed"].clear(); events[i]["sources"].clear()
                    bridges[i].navigate(base + path)
                def both_navigated():
                    return all(s["starts"] and s["completed"] and s["completed"][-1][0] == s["starts"][-1]
                               and any(url.startswith(base + paths[i]) for url in s["sources"]) for i, s in enumerate(events))
                self.assertTrue(wait_for(both_navigated), "Tab navigation timed out")
                self.assertTrue(all(s["completed"][-1][1] for s in events), events)
                self.assertTrue(events[0]["sources"][-1].startswith(base + "/"), events)
                self.assertTrue(events[1]["sources"][-1].startswith(base + "/check-cookie"), events)
                bridges[0].close()
                before = len(events[1]["completed"])
                bridges[1].reload()
                self.assertTrue(wait_for(lambda: len(events[1]["completed"]) > before), "Remaining tab reload timed out")
                self.assertTrue(events[1]["completed"][-1][1], events)
            finally:
                for bridge in bridges: bridge.close()
                for host in hosts: host.close()
                self.app.processEvents()
