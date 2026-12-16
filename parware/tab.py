"""One WebView2 controller and native home page per browser tab."""
from pathlib import Path
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import QStackedLayout, QWidget
from .address import is_parware_search_url
from .bridge import BridgeError, WebViewBridge
from .i18n import tr
from .engine.runtime import Runtime
from .homepage import HomePage
from .navigation import NavigationState
from .session import tab_session_url


class BrowserTab(QWidget):
    changed = Signal()
    visited = Signal(str, str)
    shortcuts_changed = Signal()
    website_data_cleared = Signal(int)
    disposed = Signal()
    website_data_interrupted = Signal()
    permission_requested = Signal(int, int, str, bool)
    permission_canceled = Signal(int)
    new_window_requested = Signal(str)
    download_snapshot = Signal(object)
    download_events_drained = Signal()

    def __init__(self, dll_path: Path, profile: Path, initial_url: str | None, store=None, language="en", parent=None, runtime=None):
        super().__init__(parent)
        self.dll_path, self.profile, self.initial_url = dll_path, profile, initial_url
        self.runtime = runtime if runtime is not None else Runtime(WebViewBridge)
        self.bridge = None
        self.ready = self._can_back = self._can_forward = False
        self.navigation = NavigationState()
        self._url = ""
        self._pending_url = None
        self._title = "New tab"
        self.message = "Starting WebView2…"
        self.closed = False
        self.website_clear_uncertain = False
        self.audio_playing = self.audio_muted = None
        self.media_generation = 0
        self._forward_home = False
        self.stack = QStackedLayout(self); self.stack.setContentsMargins(0, 0, 0, 0)
        self.home_page = HomePage(store, language, self)
        self.host = QWidget(self); self.host.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.host.installEventFilter(self)
        self.stack.addWidget(self.home_page); self.stack.addWidget(self.host)
        self.stack.setCurrentWidget(self.home_page)
        self.home_page.navigate.connect(lambda url: self.run("navigate", url))
        self.home_page.error.connect(self.on_error)
        self.home_page.refresh_shortcuts()
        self.home_page.shortcuts_changed.connect(self.shortcuts_changed.emit)
        self.home_page.search.setEnabled(False); self.home_page.go.setEnabled(False); self.home_page.shortcut_container.setEnabled(False)
        QTimer.singleShot(0, self.start)

    @property
    def at_home(self): return self.stack.currentWidget() is self.home_page
    @property
    def url(self): return "" if self.at_home else self._url
    @property
    def session_url(self):
        return tab_session_url(self.at_home, self.ready, self.initial_url, self._url, self._pending_url)
    @property
    def title(self): return "New tab" if self.at_home else self._title
    @property
    def can_back(self): return bool(self._url) if self.at_home else self._can_back
    @property
    def can_forward(self): return False if self.at_home else (self._forward_home or self._can_forward)

    def start(self):
        if self.closed: return
        try:
            self.bridge = self.runtime.create_controller(int(self.host.winId()), self.profile, self.dll_path, self)
            self.bridge.ready.connect(self.on_ready)
            self.bridge.error.connect(self.on_error)
            self.bridge.source_changed.connect(self.on_source)
            self.bridge.title_changed.connect(self.on_title)
            self.bridge.navigation_started.connect(self.on_start)
            self.bridge.navigation_completed.connect(self.on_complete)
            self.bridge.navigation_error.connect(self.on_navigation_error)
            self.bridge.history_changed.connect(self.on_history)
            self.bridge.process_failed.connect(self.on_process_failed)
            self.bridge.website_data_cleared.connect(self.website_data_cleared.emit)
            self.bridge.download_started.connect(self.on_download_started)
            self.bridge.download_snapshot.connect(self.download_snapshot.emit)
            self.bridge.download_events_drained.connect(self.download_events_drained.emit)
            self.bridge.permission_requested.connect(self.permission_requested.emit)
            self.bridge.permission_canceled.connect(self.permission_canceled.emit)
            self.bridge.new_window_requested.connect(self.new_window_requested.emit)
            self.bridge.audio_state_changed.connect(self.on_audio_state)
            self.bridge.activate()
        except (BridgeError, OSError, RuntimeError) as exc:
            if self.bridge:
                self.bridge.close()
                self.bridge = None
            self.on_error(str(exc))

    def on_ready(self):
        if self.closed: return
        self.ready = True
        self.home_page.search.setEnabled(True); self.home_page.go.setEnabled(True); self.home_page.shortcut_container.setEnabled(True)
        self.message = "Ready"
        self.resize_bridge()
        self.changed.emit()
        if self.initial_url:
            url, self.initial_url = self.initial_url, None
            self.run("navigate", url)

    def on_audio_state(self, playing, muted):
        if not self.closed:
            self.audio_playing, self.audio_muted = playing, muted
            self.changed.emit()

    def set_muted(self, muted):
        if self.closed or not self.ready or self.audio_muted is None or not self.bridge: return
        try: self.bridge.set_audio_muted(muted)
        except (BridgeError, ValueError) as exc: self.on_error(str(exc))

    def on_download_started(self):
        if not self.closed:
            self.message = "Download started. Open Downloads to view it."
            self.changed.emit()

    def on_error(self, message):
        self.message = message
        self.changed.emit()

    def on_source(self, url):
        self._url = url
        self._pending_url = None
        self.changed.emit()

    def on_title(self, title):
        self._title = title or self._url or "New tab"
        self.changed.emit()

    @property
    def loading(self): return self.navigation.loading

    def on_start(self, navigation_id):
        self.media_generation += 1
        self._forward_home = False
        self.navigation.start(navigation_id)
        self.message = self.navigation.message
        self.changed.emit()

    def on_navigation_error(self, navigation_id, status):
        if self.navigation.fail(navigation_id, status):
            if status in (6, 7, 8, 9, 10, 11, 12, 13) and is_parware_search_url(self._pending_url or self._url):
                self.navigation.message = tr(self.home_page.language, "Parware Search is unavailable. Start the local search service and try again.")
            self.message = self.navigation.message
            self.changed.emit()

    def on_complete(self, navigation_id, success):
        if not self.navigation.complete(navigation_id, success): return
        self.message = self.navigation.message
        if success and self._url.startswith(("http://", "https://")):
            self.visited.emit(self._title, self._url)
        self.changed.emit()

    def on_history(self, back, forward):
        self._can_back, self._can_forward = back, forward
        self.changed.emit()

    def on_process_failed(self, kind):
        self.media_generation += 1
        self.audio_playing = self.audio_muted = None
        self.website_data_interrupted.emit()
        self.navigation.loading = False
        self.navigation.navigation_id = None
        if kind == 0:
            self.ready = False
            self.home_page.search.setEnabled(False); self.home_page.go.setEnabled(False); self.home_page.shortcut_container.setEnabled(False)
        self.message = f"WebView2 process failed (kind {kind}); reopen the tab if reload is unavailable."
        self.changed.emit()

    def show_home(self):
        if not self.at_home:
            self.stack.setCurrentWidget(self.home_page)
            self._forward_home = False
            self.changed.emit()

    def run(self, method, *args):
        if not self.ready or not self.bridge or self.closed: return
        if method == "back" and self.at_home and self._url:
            self.stack.setCurrentWidget(self.host); self._forward_home = True
            self.resize_bridge(); self.changed.emit(); return
        if method == "forward" and not self.at_home and self._forward_home:
            self._forward_home = False; self.stack.setCurrentWidget(self.home_page)
            self.changed.emit(); return
        if method == "reload" and self.at_home:
            self.home_page.refresh_shortcuts(); return
        reveal_downloads = method == "open_downloads" and self.at_home
        if reveal_downloads:
            # WebView2's dialog is anchored to its host, not the Qt home page.
            self.stack.setCurrentWidget(self.host)
            self.resize_bridge()
        previous_pending = self._pending_url
        if method == "navigate":
            self.media_generation += 1
            self._pending_url = args[0]
            self._forward_home = False
            self.stack.setCurrentWidget(self.host)
            self.resize_bridge()
        try:
            getattr(self.bridge, method)(*args)
        except BridgeError as exc:
            if method == "navigate": self._pending_url = previous_pending
            if reveal_downloads: self.stack.setCurrentWidget(self.home_page)
            self.on_error(str(exc))
        self.changed.emit()

    def resize_bridge(self):
        if self.bridge and not self.closed:
            try:
                ratio = self.host.devicePixelRatioF()
                self.bridge.resize(round(self.host.width() * ratio), round(self.host.height() * ratio))
            except BridgeError as exc: self.on_error(str(exc))

    def eventFilter(self, watched, event):
        if watched is self.host and event.type() == QEvent.Type.Resize:
            self.resize_bridge()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resize_bridge()

    def shutdown(self):
        if not self.closed:
            self.closed = True
            self.disposed.emit()
            if self.bridge: self.bridge.close()
