"""Exercise ctypes signatures and thread checks with a fake DLL, not WebView2."""
import importlib.util
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 Essentials not installed")
class BridgeContractTests(unittest.TestCase):
    def test_fake_dll_and_gui_thread_guard_in_separate_process(self):
        # Separate process avoids installing a QCoreApplication singleton into
        # the QApplication-based test process.
        code = r'''
import ctypes
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import QCoreApplication
from parware import bridge
app = QCoreApplication([])

class Function:
    def __init__(self, func): self.func = func
    def __call__(self, *args): return self.func(*args)

class DLL:
    def __init__(self):
        self.calls = []
        self.pw_initialize = Function(lambda: 0)
        self.pw_create = Function(self.create)
        self.pw_destroy = Function(self.destroy)
        self.on_destroy = lambda: None
        self.pw_resize = Function(lambda *args: 0)
        self.pw_navigate = Function(lambda handle, url: self.calls.append(("navigate", url)) or 0)
        self.pw_back = Function(lambda *args: 0)
        self.pw_forward = Function(lambda *args: 0)
        self.pw_reload = Function(lambda *args: 0)
        self.pw_stop = Function(lambda handle: self.calls.append(("stop", handle.value)) or 0)
        self.pw_media_script = Function(lambda handle, ident, script: self.calls.append(("media", ident, script)) or 0)
        self.pw_set_audio_muted = Function(lambda handle, muted: self.calls.append(("mute", muted)) or 0)
        self.pw_permission_response = Function(lambda handle, ident, allow: self.calls.append(("permission", ident, allow)) or 0)
        self.pw_clear_website_data = Function(lambda handle, kind: self.calls.append(("clear", handle.value, kind)) or 0)
        self.pw_open_downloads = Function(lambda handle: self.calls.append(("downloads", handle.value)) or 0)
    def destroy(self, handle):
        self.calls.append(("destroy", handle.value))
        self.callback(None, 4, "late destroy event", -1)
        self.on_destroy()
    def create(self, hwnd, profile, callback, context, result):
        self.callback = callback
        callback(None, 1, "", 0)  # Explicit fake reentrant initialization callback.
        app.processEvents()  # Simulate a nested message loop before create returns.
        ctypes.cast(result, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.c_void_p(123)
        return 0

dll = DLL()
with tempfile.TemporaryDirectory() as temp:
    profile = Path(temp) / "profile"
    dll_path = Path(temp) / "bridge.dll"
    with patch.object(bridge.os, "name", "nt"), patch.object(bridge.ctypes, "CDLL", return_value=dll):
        view = bridge.WebViewBridge(1, profile, dll_path)
        observed = []
        view.ready.connect(lambda: observed.append(("ready",)))
        view.navigation_started.connect(lambda ident: observed.append(("start", ident)))
        view.navigation_completed.connect(lambda ident, ok: observed.append(("done", ident, ok)))
        view.error.connect(lambda text: observed.append(("error", text)))
        view.website_data_cleared.connect(lambda result: observed.append(("cleared", result)))
        view.download_started.connect(lambda: observed.append(("download",)))
        view.permission_requested.connect(lambda *args: observed.append(("permission", *args)))
        view.permission_canceled.connect(lambda ident: observed.append(("permission-canceled", ident)))
        view.audio_state_changed.connect(lambda playing, muted: observed.append(("audio", playing, muted)))
        view.media_result.connect(lambda ident, raw: observed.append(("media", ident, raw)))
        app.processEvents()
        assert observed == [], observed  # Nothing until the caller arms delivery.
        view.activate()
        dll.callback(None, 6, "42", 0)
        dll.callback(None, 3, "42", 1)
        dll.callback(None, 4, "failure", -1)
        assert observed == [], observed
        app.processEvents()
        assert observed == [("ready",), ("start", "42"), ("done", "42", True), ("error", "failure (code 0xFFFFFFFF)")], observed
        view.navigate("https://example.org/")
        view.stop()
        view.open_downloads()
        view.clear_website_data(2)
        dll.callback(None, 10, "", 0)
        app.processEvents()
        assert observed[-1] == ("cleared", 0)
        dll.callback(None, 11, "", 0)
        app.processEvents()
        assert observed[-1] == ("download",)
        dll.callback(None, 12, "2\n1\nhttps://example.com/", 7)
        dll.callback(None, 13, "", 7)
        app.processEvents()
        assert observed[-2:] == [("permission", 7, 2, "https://example.com/", True), ("permission-canceled", 7)]
        view.permission_response(7, False)
        dll.callback(None, 14, "", 3)
        app.processEvents()
        assert observed[-1] == ("audio", True, True)
        view.set_audio_muted(True)
        ident = view.new_media_request_id()
        assert ident == 1 and view.new_media_request_id() == 2
        view.execute_media_script(ident, "1+1")
        dll.callback(None, 15, "2", ident)
        app.processEvents()
        assert observed[-1] == ("media", 1, "2")
        try: view.set_audio_muted(1)
        except ValueError: pass
        else: raise AssertionError("non-boolean mute accepted")
        dll.callback(None, 12, "malformed", 8)
        app.processEvents()
        assert ("permission", 8, 0) in dll.calls
        try: view.permission_response(9, 1)
        except ValueError: pass
        else: raise AssertionError("non-boolean permission response accepted")
        try: view.clear_website_data(99)
        except ValueError: pass
        else: raise AssertionError("invalid clear kind accepted")
        errors = []
        def wrong_thread():
            try: view.back()
            except RuntimeError as exc: errors.append(str(exc))
        thread = threading.Thread(target=wrong_thread)
        thread.start(); thread.join()
        assert errors and "GUI thread" in errors[0], errors
        with patch.object(bridge.log, "exception") as logged:
            foreign = threading.Thread(target=lambda: dll.callback(None, 4, "wrong thread", -1))
            foreign.start(); foreign.join()
            assert logged.call_count == 1
        app.processEvents()
        assert len(observed) == 10, observed
        dll.callback(None, 2, "https://late.example/", 0)
        dll.on_destroy = view.close  # Test reentrant close while native destroy runs.
        view.close(); view.close()
        app.processEvents()
        assert len(observed) == 10, observed
        assert dll.calls == [("navigate", "https://example.org/"), ("stop", 123), ("downloads", 123), ("clear", 123, 2), ("permission", 7, 0), ("mute", 1), ("media", 1, "1+1"), ("permission", 8, 0), ("destroy", 123)], dll.calls
        try: view.reload()
        except bridge.BridgeError: pass
        else: raise AssertionError("closed handle accepted")
        try: view.activate()
        except bridge.BridgeError: pass
        else: raise AssertionError("closed handle activated")
    null_dll = DLL()
    def no_handle(hwnd, profile, callback, context, result):
        callback(None, 1, "", 0)
        return 0
    null_dll.pw_create = Function(no_handle)
    with patch.object(bridge.os, "name", "nt"), patch.object(bridge.ctypes, "CDLL", return_value=null_dll):
        try: bridge.WebViewBridge(1, profile, dll_path)
        except bridge.BridgeError as exc: assert "no native handle" in str(exc)
        else: raise AssertionError("success without a native handle was accepted")
        app.processEvents()
    failed_dll = DLL()
    def failed_create(hwnd, profile, callback, context, result):
        callback(None, 4, "early failure", -1)
        return -1
    failed_dll.pw_create = Function(failed_create)
    with patch.object(bridge.os, "name", "nt"), patch.object(bridge.ctypes, "CDLL", return_value=failed_dll):
        try: bridge.WebViewBridge(1, profile, dll_path)
        except bridge.BridgeError as exc: assert "0xFFFFFFFF" in str(exc)
        else: raise AssertionError("failed create was accepted")
        app.processEvents()
'''
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
