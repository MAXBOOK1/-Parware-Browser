"""ctypes binding to the native WebView2 bridge; used on the Qt GUI thread only."""
from collections import deque
import ctypes
import logging
import os
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .threading_guard import require_gui_thread
from .download_events import parse_download_snapshot

EVENT_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p, ctypes.c_int)
HRESULT = ctypes.c_int32
_com_initialized = False
log = logging.getLogger(__name__)


class BridgeError(RuntimeError):
    pass


def check_hresult(value: int, operation: str) -> None:
    if value < 0:
        raise BridgeError(f"{operation} failed (HRESULT 0x{value & 0xffffffff:08X}).")


class WebViewBridge(QObject):
    ready = Signal()
    source_changed = Signal(str)
    navigation_started = Signal(str)
    navigation_completed = Signal(str, bool)
    navigation_error = Signal(str, int)
    title_changed = Signal(str)
    process_failed = Signal(int)
    website_data_cleared = Signal(int)
    download_started = Signal()
    download_snapshot = Signal(object)
    download_events_drained = Signal()
    permission_requested = Signal(int, int, str, bool)
    permission_canceled = Signal(int)
    new_window_requested = Signal(str)
    audio_state_changed = Signal(bool, bool)
    media_result = Signal(int, str)
    error = Signal(str)
    history_changed = Signal(bool, bool)

    def __init__(self, parent_hwnd: int, profile: Path, dll_path: Path, parent=None):
        require_gui_thread()
        super().__init__(parent)
        if os.name != "nt":
            raise BridgeError("The WebView2 bridge requires Windows.")
        try:
            self._dll = ctypes.CDLL(str(dll_path))
        except OSError as exc:
            raise BridgeError(f"Cannot load native WebView2 bridge at {dll_path}: {exc}") from exc
        try:
            self._configure()
        except AttributeError as exc:
            raise BridgeError(f"Native bridge has an incompatible API: {exc}") from exc
        self._handle = ctypes.c_void_p()
        self._closed = False
        self._active = False
        self._events = deque()
        self._drain_scheduled = False
        self._next_media_request = 1
        self._retired_downloads = set()
        self._callback = EVENT_CALLBACK(self._dispatch)
        global _com_initialized
        if not _com_initialized:
            check_hresult(self._dll.pw_initialize(), "COM initialization (GUI thread must be STA)")
            _com_initialized = True
        profile.mkdir(parents=True, exist_ok=True)
        result = self._dll.pw_create(ctypes.c_void_p(parent_hwnd), str(profile), self._callback, None, ctypes.byref(self._handle))
        if result < 0:
            self._closed = True
            self._events.clear()
        check_hresult(result, "WebView2 initialization")
        if not self._handle:
            self._closed = True
            self._events.clear()
            raise BridgeError("WebView2 initialization returned no native handle.")

    def _configure(self):
        dll = self._dll
        dll.pw_initialize.argtypes = []; dll.pw_initialize.restype = HRESULT
        dll.pw_create.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, EVENT_CALLBACK, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        dll.pw_create.restype = HRESULT
        dll.pw_destroy.argtypes = [ctypes.c_void_p]; dll.pw_destroy.restype = None
        dll.pw_resize.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]; dll.pw_resize.restype = HRESULT
        self._download_actions = getattr(dll, "pw_download_action", None)
        if self._download_actions is not None:
            self._download_actions.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
            self._download_actions.restype = HRESULT
        self._download_release = getattr(dll, "pw_download_release", None)
        if self._download_release is not None:
            self._download_release.argtypes = [ctypes.c_void_p, ctypes.c_int]
            self._download_release.restype = HRESULT
        dll.pw_media_script.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]; dll.pw_media_script.restype = HRESULT
        dll.pw_set_audio_muted.argtypes = [ctypes.c_void_p, ctypes.c_int]; dll.pw_set_audio_muted.restype = HRESULT
        dll.pw_permission_response.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]; dll.pw_permission_response.restype = HRESULT
        dll.pw_clear_website_data.argtypes = [ctypes.c_void_p, ctypes.c_int]; dll.pw_clear_website_data.restype = HRESULT
        dll.pw_navigate.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]; dll.pw_navigate.restype = HRESULT
        for name in ("pw_back", "pw_forward", "pw_reload", "pw_stop", "pw_open_downloads"):
            func = getattr(dll, name); func.argtypes = [ctypes.c_void_p]; func.restype = HRESULT

    def _dispatch(self, _context, event, text, value):
        # Copy borrowed data and defer delivery until the GUI loop runs. In
        # particular, a reentrant create callback cannot precede connections.
        if self._closed:
            return
        try:
            require_gui_thread()
            self._events.append((event, text or "", value))
            self._schedule_drain()
        except Exception:
            # ctypes must not let Python exceptions escape through a C callback.
            log.exception("WebView2 callback could not be queued")

    def activate(self):
        """Enable delivery after every application signal handler is connected."""
        require_gui_thread()
        if self._closed or not self._handle:
            raise BridgeError("WebView2 has been closed.")
        self._active = True
        self._schedule_drain()

    def _schedule_drain(self):
        if self._active and self._events and not self._drain_scheduled:
            self._drain_scheduled = True
            QTimer.singleShot(0, self._drain_events)

    def _drain_events(self):
        self._drain_scheduled = False
        saw_download = False
        while self._events and not self._closed:
            event, text, value = self._events.popleft()
            saw_download = saw_download or event in (11, 17)
            self._emit_event(event, text, value)
        if saw_download and not self._closed:
            self.download_events_drained.emit()

    def has_pending_download_events(self):
        """Protect a controller while already-queued download callbacks drain."""
        require_gui_thread()
        return not self._closed and any(event in (11, 17) for event, _, _ in self._events)

    def _emit_event(self, event, text, value):
        if event == 1:
            self.ready.emit()
        elif event == 2:
            self.source_changed.emit(text or "")
        elif event == 3:
            self.navigation_completed.emit(text or "", bool(value))
        elif event == 4:
            self.error.emit(f"{text} (code 0x{value & 0xffffffff:08X})")
        elif event == 5:
            self.history_changed.emit(bool(value & 1), bool(value & 2))
        elif event == 6:
            self.navigation_started.emit(text or "")
        elif event == 7:
            self.title_changed.emit(text or "")
        elif event == 8:
            self.navigation_error.emit(text or "", value)
        elif event == 9:
            self.process_failed.emit(value)
        elif event == 10:
            self.website_data_cleared.emit(value)
        elif event == 11:
            self.download_started.emit()
        elif event == 12:
            try:
                kind, gesture, uri = text.split("\n", 2)
                if gesture not in ("0", "1") or value <= 0:
                    raise ValueError("Invalid permission request")
                self.permission_requested.emit(value, int(kind), uri, gesture == "1")
            except (ValueError, OverflowError):
                try: self.permission_response(value, False)
                except BridgeError: log.exception("Could not reject malformed permission request")
        elif event == 13:
            self.permission_canceled.emit(value)
        elif event == 14:
            self.audio_state_changed.emit(bool(value & 1), bool(value & 2))
        elif event == 15:
            self.media_result.emit(value, text)
        elif event == 16:
            if text.startswith(("https://", "http://")):
                self.new_window_requested.emit(text)
        elif event == 17:
            if value in self._retired_downloads:
                return
            try:
                self.download_snapshot.emit(parse_download_snapshot(value, text))
            except (ValueError, TypeError):
                log.warning("Invalid native download snapshot discarded")

    def _call(self, name, *args):
        require_gui_thread()
        if self._closed or not self._handle:
            raise BridgeError("WebView2 has been closed.")
        check_hresult(getattr(self._dll, "pw_" + name)(self._handle, *args), name)

    def navigate(self, url): self._call("navigate", url)
    def back(self): self._call("back")
    def forward(self): self._call("forward")
    def reload(self): self._call("reload")
    def stop(self): self._call("stop")
    def open_downloads(self): self._call("open_downloads")
    @property
    def supports_download_actions(self):
        return self._download_actions is not None and not self._closed

    def download_action(self, operation_id, action):
        if type(operation_id) is not int or not 1 <= operation_id <= 2147483647 or action not in (1, 2, 3) or type(action) is not int:
            raise ValueError("Invalid download action")
        if self._download_actions is None:
            raise BridgeError("Download controls require an updated native bridge.")
        self._call("download_action", operation_id, action)
    def release_download(self, operation_id):
        if type(operation_id) is not int or not 1 <= operation_id <= 2147483647:
            raise ValueError("Invalid download ID")
        if self._download_release is None:
            return False
        self._call("download_release", operation_id)
        self._retired_downloads.add(operation_id)
        return True

    def new_media_request_id(self):
        require_gui_thread()
        if self._closed or self._next_media_request > 2147483647: raise BridgeError("Media request unavailable")
        request_id = self._next_media_request
        self._next_media_request += 1
        return request_id
    def execute_media_script(self, request_id, script):
        if type(request_id) is not int or not 1 <= request_id <= 2147483647 or not isinstance(script, str) or len(script) > 32768:
            raise ValueError("Invalid media request")
        self._call("media_script", request_id, script)
    def set_audio_muted(self, muted):
        if type(muted) is not bool: raise ValueError("Invalid mute state")
        self._call("set_audio_muted", int(muted))
    def permission_response(self, request_id, allow):
        if type(request_id) is not int or request_id <= 0 or type(allow) is not bool:
            raise ValueError("Invalid permission response")
        self._call("permission_response", request_id, int(allow))
    def clear_website_data(self, kind):
        if type(kind) is not int or kind not in (1, 2, 3):
            raise ValueError("Invalid website data kind")
        self._call("clear_website_data", kind)
    def resize(self, width, height): self._call("resize", width, height)

    def close(self):
        require_gui_thread()
        if not self._closed:
            self._closed = True
            self._events.clear()
            handle, self._handle = self._handle, ctypes.c_void_p()
            if handle:
                self._dll.pw_destroy(handle)
