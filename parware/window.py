from pathlib import Path
import logging
import sqlite3

from PySide6.QtCore import QObject, QRunnable, QStandardPaths, QThreadPool, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QDialog, QLineEdit, QMainWindow, QTabWidget, QToolBar)

from .address import resolve_address
from .library import LibraryDialog
from .storage import Store
from .tab import BrowserTab
from .theme import Theme, stylesheet

HOME = "https://www.bing.com/"
log = logging.getLogger(__name__)


class WorkerSignals(QObject):
    error = Signal(str)


class HistoryWrite(QRunnable):
    def __init__(self, store, title, url):
        super().__init__()
        self.store, self.title, self.url = store, title, url
        self.signals = WorkerSignals()

    def run(self):
        try:
            self.store.add_history(self.title, self.url)
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.signals.error.emit(f"Could not save history: {exc}")


class BrowserWindow(QMainWindow):
    def __init__(self, dll_path: Path):
        super().__init__()
        self.setWindowTitle("Parware 1.15.7")
        self.resize(1200, 800)
        self.setStyleSheet(stylesheet(Theme()))
        self._dll_path = dll_path
        self._closing = False
        self._displayed_tab = None
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        self.profile = Path(root) / "WebView2" if root else None
        self.store = None
        self._storage_error = ""
        try:
            if not root: raise OSError("No writable application data location is available.")
            self.store = Store(Path(root) / "library.sqlite3")
        except (sqlite3.Error, OSError) as exc:
            self._storage_error = f"Library unavailable: {exc}"
        self.tabs = QTabWidget(self)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.refresh)
        self.setCentralWidget(self.tabs)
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
        self.bookmark_action = self._action(bar, "☆", "Bookmark current page", self.bookmark_current, "Ctrl+D")
        self.library_action = self._action(bar, "Bookmarks", "Manage bookmarks", self.bookmarks, "Ctrl+Shift+B")
        self.history_action = self._action(bar, "History", "Browsing history", self.history, "Ctrl+H")
        self._action(bar, "+", "New tab", self.new_tab, "Ctrl+T")
        self._shortcut("Ctrl+W", self.close_current_tab)
        self._shortcut("Ctrl+L", self._focus_address)
        self.new_tab()
        self.refresh()
        if self._storage_error: self.statusBar().showMessage(self._storage_error)

    def _action(self, bar, label, tooltip, slot, shortcut):
        action = QAction(label, self)
        action.setToolTip(f"{tooltip} ({shortcut})")
        action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(slot)
        bar.addAction(action)
        return action

    def _shortcut(self, key, slot):
        action = QAction(self); action.setShortcut(QKeySequence(key)); action.triggered.connect(slot); self.addAction(action)

    def current(self):
        return self.tabs.currentWidget()

    def new_tab(self, url=HOME):
        # QAction passes a checked bool, not a URL.
        if not isinstance(url, str): url = HOME
        if not self.profile:
            self.statusBar().showMessage("No writable application data location is available.")
            return
        tab = BrowserTab(self._dll_path, self.profile, url, self.tabs)
        tab.changed.connect(lambda t=tab: self.tab_changed(t))
        tab.visited.connect(self.save_visit)
        index = self.tabs.addTab(tab, "New tab")
        self.tabs.setCurrentIndex(index)
        self.refresh()

    def close_current_tab(self):
        self.close_tab(self.tabs.currentIndex())

    def close_tab(self, index):
        tab = self.tabs.widget(index)
        if tab is None: return
        tab.shutdown()
        self.tabs.removeTab(index)
        tab.deleteLater()
        if not self.tabs.count() and not self._closing:
            self.new_tab()
        self.refresh()

    def tab_changed(self, tab):
        index = self.tabs.indexOf(tab)
        if index < 0: return
        self.tabs.setTabText(index, ("◌ " if tab.loading else "") + (tab.title or "New tab")[:32])
        self.tabs.setTabToolTip(index, tab.url or tab.message)
        if tab is self.current(): self.refresh()

    def refresh(self, *_):
        if not hasattr(self, "address"): return
        tab = self.current()
        ready = bool(tab and tab.ready)
        self.address.setEnabled(ready)
        if tab is not self._displayed_tab:
            self.address.setText(tab.url if tab else "")
            self._displayed_tab = tab
        elif tab and (not self.address.hasFocus() or not self.address.isModified()):
            self.address.setText(tab.url)
        self.back_action.setEnabled(ready and tab.can_back)
        self.forward_action.setEnabled(ready and tab.can_forward)
        self.reload_action.setEnabled(ready)
        self.home_action.setEnabled(ready)
        self.bookmark_action.setEnabled(bool(ready and self.store and tab.url.startswith(("https://", "http://"))))
        self.library_action.setEnabled(bool(self.store))
        self.history_action.setEnabled(bool(self.store))
        self.statusBar().showMessage(tab.message if tab else self._storage_error)

    def save_visit(self, title, url):
        if self.store:
            job = HistoryWrite(self.store, title, url)
            job.signals.error.connect(self.show_error)
            self.pool.start(job)

    def show_error(self, message):
        log.error("Browser error: %s", message)
        self.statusBar().showMessage(message)

    def _focus_address(self): self.address.setFocus(); self.address.selectAll()
    def navigate_input(self):
        try:
            url = resolve_address(self.address.text())
            self.address.setModified(False)
            self.run("navigate", url)
        except ValueError as exc: self.show_error(str(exc))

    def run(self, method, *args):
        tab = self.current()
        if tab: tab.run(method, *args)

    def home(self): self.run("navigate", HOME)
    def back(self): self.run("back")
    def forward(self): self.run("forward")
    def reload(self): self.run("reload")

    def bookmark_current(self):
        tab = self.current()
        if not tab or not self.store: return
        try:
            self.store.add_bookmark(tab.title, tab.url)
            self.statusBar().showMessage("Bookmark added", 3000)
        except (ValueError, sqlite3.Error, OSError) as exc: self.show_error(f"Could not add bookmark: {exc}")

    def open_library(self, kind):
        if not self.store: return
        dialog = LibraryDialog(self.store, kind, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.url:
            self.run("navigate", dialog.url)

    def bookmarks(self): self.open_library("bookmarks")
    def history(self): self.open_library("history")

    def closeEvent(self, event):
        self._closing = True
        for index in range(self.tabs.count()):
            self.tabs.widget(index).shutdown()
        super().closeEvent(event)
