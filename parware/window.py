from pathlib import Path
import logging

from PySide6.QtCore import QStandardPaths, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QLineEdit, QMainWindow, QToolBar, QWidget

from .address import resolve_address
from .bridge import BridgeError, WebViewBridge
from .theme import Theme, stylesheet

HOME = "https://www.bing.com/"
log = logging.getLogger(__name__)


class BrowserWindow(QMainWindow):
    def __init__(self, dll_path: Path):
        super().__init__()
        self.setWindowTitle("Parware 1.15.7")
        self.resize(1200, 800)
        self.setStyleSheet(stylesheet(Theme()))
        self._bridge = None
        self._ready = False
        self._closing = False
        self._host = QWidget(self)
        self._host.setObjectName("browserRoot")
        self._host.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setCentralWidget(self._host)
        bar = QToolBar("Navigation", self)
        bar.setMovable(False)
        self.addToolBar(bar)
        self.back_action = self._action(bar, "←", "Back", self.back, "Alt+Left")
        self.forward_action = self._action(bar, "→", "Forward", self.forward, "Alt+Right")
        self.reload_action = self._action(bar, "↻", "Reload", self.reload, "Ctrl+R")
        self.home_action = self._action(bar, "⌂", "Home", self.home, "Alt+Home")
        self.address = QLineEdit(self)
        self.address.setPlaceholderText("Search or enter a web address")
        self.address.setAccessibleName("Address and search")
        self.address.returnPressed.connect(self.navigate_input)
        bar.addWidget(self.address)
        focus = QAction(self)
        focus.setShortcut(QKeySequence("Ctrl+L"))
        focus.triggered.connect(self._focus_address)
        self.addAction(focus)
        self._set_ready(False)
        self.statusBar().showMessage("Starting WebView2…")
        self._dll_path = dll_path
        QTimer.singleShot(0, self._start_engine)

    def _action(self, bar, label, tooltip, slot, shortcut):
        action = QAction(label, self)
        action.setToolTip(f"{tooltip} ({shortcut})")
        action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(slot)
        bar.addAction(action)
        return action

    def _focus_address(self):
        self.address.setFocus()
        self.address.selectAll()

    def _set_ready(self, ready):
        self._ready = ready
        self.address.setEnabled(ready)
        self.reload_action.setEnabled(ready)
        self.home_action.setEnabled(ready)
        self.back_action.setEnabled(False)
        self.forward_action.setEnabled(False)

    def _start_engine(self):
        if self._closing:
            return
        try:
            root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
            if not root:
                raise BridgeError("No writable application data location is available.")
            self._bridge = WebViewBridge(int(self._host.winId()), Path(root) / "WebView2", self._dll_path, self)
            self._bridge.ready.connect(self._engine_ready)
            self._bridge.error.connect(self._show_error)
            self._bridge.source_changed.connect(self.address.setText)
            self._bridge.history_changed.connect(self._history_changed)
            self._bridge.navigation_completed.connect(self._navigation_completed)
        except (BridgeError, OSError) as exc:
            self._show_error(str(exc))

    def _engine_ready(self):
        self._set_ready(True)
        self.statusBar().showMessage("Ready", 3000)
        ratio = self._host.devicePixelRatioF()
        try:
            self._bridge.resize(round(self._host.width() * ratio), round(self._host.height() * ratio))
        except BridgeError as exc:
            self._show_error(str(exc))
        self.home()

    def _show_error(self, message):
        log.error("Browser error: %s", message)
        self.statusBar().showMessage(message)

    def _history_changed(self, back, forward):
        self.back_action.setEnabled(back)
        self.forward_action.setEnabled(forward)

    def _navigation_completed(self, success):
        if success:
            self.statusBar().showMessage("Page loaded", 3000)

    def _run(self, method, *args):
        if not self._ready or not self._bridge:
            return
        try:
            getattr(self._bridge, method)(*args)
        except BridgeError as exc:
            self._show_error(str(exc))

    def navigate_input(self):
        try:
            self._run("navigate", resolve_address(self.address.text()))
        except ValueError as exc:
            self._show_error(str(exc))

    def home(self): self._run("navigate", HOME)
    def back(self): self._run("back")
    def forward(self): self._run("forward")
    def reload(self): self._run("reload")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._bridge:
            try:
                # HWND dimensions use physical pixels under Qt high-DPI scaling.
                ratio = self._host.devicePixelRatioF()
                self._bridge.resize(round(self._host.width() * ratio), round(self._host.height() * ratio))
            except BridgeError as exc:
                self._show_error(str(exc))

    def closeEvent(self, event):
        self._closing = True
        if self._bridge:
            self._bridge.close()
        super().closeEvent(event)
