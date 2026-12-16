"""One native WebView2 controller and navigation state per tab."""
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QWidget
from .bridge import BridgeError, WebViewBridge
from .navigation import NavigationState


class BrowserTab(QWidget):
    changed = Signal()
    visited = Signal(str, str)

    def __init__(self, dll_path: Path, profile: Path, initial_url: str, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.dll_path, self.profile, self.initial_url = dll_path, profile, initial_url
        self.bridge = None
        self.ready = self.can_back = self.can_forward = False
        self.navigation = NavigationState()
        self.url = ""
        self.title = "New tab"
        self.message = "Starting WebView2…"
        self.closed = False
        QTimer.singleShot(0, self.start)

    def start(self):
        if self.closed:
            return
        try:
            self.bridge = WebViewBridge(int(self.winId()), self.profile, self.dll_path, self)
            self.bridge.ready.connect(self.on_ready)
            self.bridge.error.connect(self.on_error)
            self.bridge.source_changed.connect(self.on_source)
            self.bridge.title_changed.connect(self.on_title)
            self.bridge.navigation_started.connect(self.on_start)
            self.bridge.navigation_completed.connect(self.on_complete)
            self.bridge.navigation_error.connect(self.on_navigation_error)
            self.bridge.history_changed.connect(self.on_history)
            self.bridge.process_failed.connect(self.on_process_failed)
        except (BridgeError, OSError) as exc:
            self.on_error(str(exc))

    def on_ready(self):
        if self.closed: return
        self.ready = True
        self.message = "Ready"
        self.resize_bridge()
        self.changed.emit()
        self.run("navigate", self.initial_url)

    def on_error(self, message):
        self.message = message
        self.changed.emit()

    def on_source(self, url):
        self.url = url
        self.changed.emit()

    def on_title(self, title):
        self.title = title or self.url or "New tab"
        self.changed.emit()

    @property
    def loading(self):
        return self.navigation.loading

    def on_start(self, navigation_id):
        self.navigation.start(navigation_id)
        self.message = self.navigation.message
        self.changed.emit()

    def on_navigation_error(self, navigation_id, status):
        if self.navigation.fail(navigation_id, status):
            self.message = self.navigation.message
            self.changed.emit()

    def on_complete(self, navigation_id, success):
        if not self.navigation.complete(navigation_id, success):
            return
        self.message = self.navigation.message
        if success and self.url.startswith(("http://", "https://")):
            self.visited.emit(self.title, self.url)
        self.changed.emit()

    def on_history(self, back, forward):
        self.can_back, self.can_forward = back, forward
        self.changed.emit()

    def on_process_failed(self, kind):
        self.navigation.loading = False
        self.navigation.navigation_id = None
        if kind == 0:
            self.ready = False
        self.message = f"WebView2 process failed (kind {kind}); reopen the tab if reload is unavailable."
        self.changed.emit()

    def run(self, method, *args):
        if self.ready and self.bridge and not self.closed:
            try:
                getattr(self.bridge, method)(*args)
            except BridgeError as exc:
                self.on_error(str(exc))

    def resize_bridge(self):
        if self.bridge and not self.closed:
            try:
                ratio = self.devicePixelRatioF()
                self.bridge.resize(round(self.width() * ratio), round(self.height() * ratio))
            except BridgeError as exc:
                self.on_error(str(exc))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resize_bridge()

    def shutdown(self):
        if not self.closed:
            self.closed = True
            if self.bridge: self.bridge.close()
