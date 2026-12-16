from pathlib import Path
import logging
import sqlite3

from PySide6.QtCore import QObject, QRunnable, QStandardPaths, QThreadPool, QTimer, Signal, Slot, Qt, qVersion
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QDialog, QLineEdit, QMainWindow, QMenu, QMessageBox, QTabWidget, QToolBar, QToolButton)

from .address import resolve_address
from .customization import CustomizationDialog
from .download_manager import DownloadCoordinator, DownloadsDialog
from .i18n import tr
from .preferences import Preferences, PreferenceStore
from .permissions import PermissionStore
from .permission_ui import PermissionCoordinator
from .session import Session, SessionStore
from .storage import validate_url
from .library import LibraryDialog
from .media_dialog import MediaDialog
from .storage import Store
from .tab import BrowserTab
from .theme import from_preferences, stylesheet

HOME = None  # The new-tab page is native Qt, not a WebView URL.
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
    website_data_status = Signal(str)

    def __init__(self, dll_path: Path, runtime=None):
        super().__init__()
        self.setWindowTitle("Parware 1.15.7")
        self.resize(1200, 800)
        self._dll_path = dll_path
        self._runtime = runtime
        self._closing = False
        self._downloads_close_ready = False
        self._clearing_tab = None
        self._media_dialog = None
        self._displayed_tab = None
        self._recently_closed = []
        self._restoring = True
        self._session_error = ""
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        self.profile = Path(root) / "WebView2" if root else None
        self.download_manager = DownloadCoordinator(Path(root) / "downloads.sqlite3" if root else None, self)
        self.download_manager.error.connect(self.download_history_error)
        self.download_manager.writer.drained.connect(self.download_history_flushed)
        self.download_manager.notification.connect(lambda message: self.statusBar().showMessage(self.t(message), 5000))
        self._downloads_dialog = None
        self.permission_coordinator = PermissionCoordinator(self, PermissionStore(Path(root) / "permissions.sqlite3") if root else None)
        self.preference_store = PreferenceStore(Path(root) / "preferences.json") if root else None
        self.session_store = SessionStore(Path(root) / "session.json") if root else None
        self.session_timer = QTimer(self)
        self.session_timer.setSingleShot(True)
        self.session_timer.setInterval(750)
        self.session_timer.timeout.connect(self.save_session)
        self.preferences = Preferences()
        self._preferences_error = ""
        try:
            if not self.preference_store:
                raise OSError("No writable application data location is available.")
            self.preferences = self.preference_store.load()
        except (OSError, ValueError) as exc:
            self._preferences_error = str(exc)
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
        self.tabs.tabBar().setAccessibleName("Tabs")
        self.tabs.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self.tab_menu)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.refresh)
        self.tabs.currentChanged.connect(self.schedule_session)
        self.tabs.tabBar().tabMoved.connect(self.schedule_session)
        self.setCentralWidget(self.tabs)
        bar = self.bar = QToolBar("Navigation", self)
        bar.setMovable(False)
        self.addToolBar(bar)
        self.back_action = self._action(bar, "←", "Back", self.back, "Alt+Left")
        self.forward_action = self._action(bar, "→", "Forward", self.forward, "Alt+Right")
        self.reload_action = self._action(bar, "↻", "Reload", self.reload, "Ctrl+R")
        self.stop_action = self._action(bar, "✕", "Stop loading", self.stop, "")
        self.home_action = self._action(bar, "⌂", "Home", self.home, "Alt+Home")
        self.address = QLineEdit(self)
        self.address.setPlaceholderText("Search or enter a web address")
        self.address.setAccessibleName("Address and search")
        self.address.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.address.returnPressed.connect(self.navigate_input)
        bar.addWidget(self.address)
        self.bookmark_action = self._action(bar, "☆", "Bookmark current page", self.bookmark_current, "Ctrl+D")
        self.library_action = self._action(bar, "Bookmarks", "Manage bookmarks", self.bookmarks, "Ctrl+Shift+B")
        self.history_action = self._action(bar, "History", "Browsing history", self.history, "Ctrl+H")
        self.downloads_action = self._action(bar, "↓", "Downloads", self.open_downloads, "Ctrl+J")
        self.new_action = QAction("+", self)
        self.new_action.setShortcut(QKeySequence("Ctrl+T"))
        self.new_action.triggered.connect(self.new_tab)
        self.addAction(self.new_action)
        self.new_tab_button = QToolButton(self)
        self.new_tab_button.setObjectName("newTabButton")
        self.new_tab_button.setDefaultAction(self.new_action)
        self.new_tab_button.setAccessibleName(self.t("New tab"))
        self.tabs.setCornerWidget(self.new_tab_button, Qt.Corner.TopRightCorner)
        self.customize_action = self._action(bar, "⚙", "Customize", self.customize, "Ctrl+,")
        self.customize_action.setEnabled(not bool(self._preferences_error))
        self.menu_action = self._action(bar, "☰", "Main menu", self.show_menu, "Alt+M")
        self.bookmarks_bar = QToolBar(self.t("Bookmark bar"), self)
        self.bookmarks_bar.setObjectName("bookmarksBar"); self.bookmarks_bar.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.bookmarks_bar)
        self._shortcut("Ctrl+W", self.close_current_tab)
        self._shortcut("Ctrl+Shift+T", self.reopen_tab)
        self._shortcut("Ctrl+Shift+Delete", self.clear_history_dialog)
        self._shortcut("Ctrl+L", self._focus_address)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self.system_theme_changed)
        self.apply_preferences()
        restored = None
        if self.preferences.startup_mode == "restore" and self.session_store:
            try: restored = self.session_store.load()
            except (OSError, ValueError) as exc: self._session_error = str(exc)
        if restored:
            for url in restored.tabs: self.new_tab(url)
            self.tabs.setCurrentIndex(restored.selected)
        else:
            self.new_tab(self.preferences.startup_url if self.preferences.startup_mode == "specific" else None)
        self._restoring = False
        self.refresh()
        if self._session_error: self.show_error(f"Session restore unavailable: {self._session_error}")
        if self._preferences_error:
            self.statusBar().showMessage(self.t("Preferences could not be loaded: {error}", error=self._preferences_error))
        elif self._storage_error: self.statusBar().showMessage(self._storage_error)

    def _action(self, bar, label, tooltip, slot, shortcut):
        action = QAction(label, self)
        action.setToolTip(f"{tooltip} ({shortcut})" if shortcut else tooltip)
        if shortcut: action.setShortcut(QKeySequence(shortcut))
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
        if self._closing:
            return False
        if not self.profile:
            self.statusBar().showMessage(self.t("No writable application data location is available."))
            return False
        tab = BrowserTab(self._dll_path, self.profile, url, self.store, self.preferences.language, self.tabs, runtime=self._runtime)
        tab.home_page.search_provider = self.preferences.search_provider
        self.permission_coordinator.attach(tab)
        tab.shortcuts_changed.connect(self.refresh_shortcuts)
        tab.website_data_cleared.connect(lambda code, t=tab: self.website_data_finished(t, code))
        tab.disposed.connect(lambda t=tab: self.website_data_abandoned(t))
        tab.website_data_interrupted.connect(lambda t=tab: self.website_data_abandoned(t))
        tab.changed.connect(lambda t=tab: self.tab_changed(t))
        tab.new_window_requested.connect(self.open_popup_tab)
        tab.download_snapshot.connect(lambda snapshot, t=tab: self.download_manager.observe(t, snapshot))
        tab.download_events_drained.connect(lambda t=tab: self.download_manager.events_drained(t))
        tab.disposed.connect(lambda t=tab: self.download_manager.tab_disposed(t))
        tab.website_data_interrupted.connect(lambda t=tab: self.download_manager.tab_disposed(t))
        tab.visited.connect(self.save_visit)
        index = self.tabs.addTab(tab, "New tab")
        self.tabs.setCurrentIndex(index)
        self.refresh()
        self.schedule_session()
        return True

    def open_popup_tab(self, url):
        """Open supported popup requests in an application-managed tab."""
        if self._closing:
            return
        try:
            safe_url = validate_url(url)
        except (TypeError, ValueError):
            self.statusBar().showMessage("Blocked a popup with an unsupported URL.", 4000)
            return
        self.new_tab(safe_url)

    def refresh_shortcuts(self):
        for index in range(self.tabs.count()):
            self.tabs.widget(index).home_page.refresh_shortcuts()

    def close_current_tab(self):
        self.close_tab(self.tabs.currentIndex())

    def close_tab(self, index):
        tab = self.tabs.widget(index)
        if tab is None: return
        keep_alive = not self._closing and self.download_manager.tab_has_transfer(tab)
        if not self._closing:
            self._recently_closed.append(tab.session_url or None)
            self._recently_closed = self._recently_closed[-10:]
        if keep_alive:
            self.download_manager.retain_background_tab(tab)
            self.tabs.removeTab(index)
            tab.hide()
        else:
            tab.shutdown()
            self.tabs.removeTab(index)
            tab.deleteLater()
        if not self.tabs.count() and not self._closing:
            self.new_tab()
        self.refresh()
        self.schedule_session()

    def reopen_tab(self):
        if self._recently_closed and self.new_tab(self._recently_closed[-1]):
            self._recently_closed.pop()

    def duplicate_tab(self, tab):
        if tab and not tab.closed and self.tabs.indexOf(tab) >= 0:
            self.new_tab(tab.session_url or None)

    def tab_menu(self, position):
        bar = self.tabs.tabBar()
        index = bar.tabAt(position)
        if index < 0: return
        tab = self.tabs.widget(index)
        menu = QMenu(self)
        menu.addAction(self.t("New tab"), self.new_tab)
        menu.addAction(self.t("Duplicate tab"), lambda: self.duplicate_tab(tab))
        mute = menu.addAction(self.t("Unmute tab" if tab.audio_muted else "Mute tab"), lambda: tab.set_muted(not tab.audio_muted))
        mute.setEnabled(tab.ready and tab.audio_muted is not None)
        reopen = menu.addAction(self.t("Reopen closed tab"), self.reopen_tab)
        reopen.setEnabled(bool(self._recently_closed))
        menu.addSeparator()
        others = menu.addAction(self.t("Close other tabs"), lambda: self.close_other_tabs(tab))
        others.setEnabled(self.tabs.count() > 1)
        menu.addAction(self.t("Close tab"), lambda: self.close_tab(self.tabs.indexOf(tab)))
        menu.exec(bar.mapToGlobal(position))

    def close_other_tabs(self, keep):
        for index in range(self.tabs.count() - 1, -1, -1):
            if self.tabs.widget(index) is not keep:
                self.close_tab(index)

    def tab_changed(self, tab):
        index = self.tabs.indexOf(tab)
        if index < 0: return
        title = self.t("New tab") if tab.title == "New tab" else (tab.title or self.t("New tab"))
        audio = "🔇 " if tab.audio_muted else ("♪ " if tab.audio_playing else "")
        self.tabs.setTabText(index, ("◌ " if tab.loading else "") + audio + title[:32])
        self.tabs.setTabToolTip(index, tab.url or tab.message)
        if tab is self.current(): self.refresh()
        self.schedule_session()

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
        self.stop_action.setEnabled(bool(ready and tab.loading))
        self.home_action.setEnabled(ready)
        self.bookmark_action.setEnabled(bool(ready and self.store and tab.url.startswith(("https://", "http://"))))
        self.library_action.setEnabled(bool(self.store))
        self.history_action.setEnabled(bool(self.store))
        self.statusBar().showMessage(self.t(tab.message) if tab else self._storage_error)

    def save_visit(self, title, url):
        if self.store:
            job = HistoryWrite(self.store, title, url)
            job.signals.error.connect(self.show_error)
            self.pool.start(job)

    @Slot(str)
    def show_error(self, message):
        log.error("Browser error: %s", message)
        self.statusBar().showMessage(message)

    def _focus_address(self): self.address.setFocus(); self.address.selectAll()
    def navigate_input(self):
        try:
            url = resolve_address(self.address.text(), self.preferences.search_provider, self.preferences.language)
            self.address.setModified(False)
            self.run("navigate", url)
        except ValueError as exc: self.show_error(str(exc))

    def run(self, method, *args):
        tab = self.current()
        if tab: tab.run(method, *args)

    def home(self):
        tab = self.current()
        if tab: tab.show_home()
    def back(self): self.run("back")
    def forward(self): self.run("forward")
    def reload(self): self.run("reload")
    def stop(self): self.run("stop")

    def bookmark_current(self):
        tab = self.current()
        if not tab or not self.store: return
        try:
            self.store.add_bookmark(tab.title, tab.url)
            self.statusBar().showMessage(self.t("Bookmark added"), 3000)
            self.refresh_bookmarks_bar()
        except (ValueError, sqlite3.Error, OSError) as exc: self.show_error(self.t("Could not add bookmark: {error}", error=str(exc)))

    def open_library(self, kind):
        if not self.store: return
        dialog = LibraryDialog(self.store, kind, self, language=self.preferences.language, history_pool=self.pool)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if kind == "bookmarks": self.refresh_bookmarks_bar()
        if accepted and dialog.url:
            if not self.current() or not self.current().ready:
                self.show_error(self.t("Browser is not ready to navigate."))
            else:
                self.run("navigate", dialog.url)

    def clear_history_dialog(self):
        if not self.store: return
        dialog = LibraryDialog(self.store, "history", self, language=self.preferences.language, history_pool=self.pool)
        # Prompt after the dialog starts; writes and removal share the same worker queue.
        def prompt_when_ready():
            if dialog.busy:
                QTimer.singleShot(50, prompt_when_ready)
            elif dialog.isVisible():
                dialog.clear_history()
        QTimer.singleShot(0, prompt_when_ready)
        dialog.exec()

    def refresh_bookmarks_bar(self):
        self.bookmarks_bar.clear()
        if not self.store: return
        try:
            for _ident, title, url in self.store.bookmarks():
                action = self.bookmarks_bar.addAction(title)
                action.setToolTip(url)
                action.triggered.connect(lambda _checked=False, link=url: self.open_bookmark_url(link))
        except (sqlite3.Error, OSError) as exc:
            self.show_error(f"Could not load bookmarks: {exc}")

    def open_bookmark_url(self, url):
        if not self.current() or not self.current().ready:
            self.show_error(self.t("Browser is not ready to navigate."))
        else:
            self.run("navigate", url)

    def bookmarks(self): self.open_library("bookmarks")
    def history(self): self.open_library("history")

    def clear_website_data(self, kind):
        tab = self.current()
        if self._clearing_tab is not None:
            self.website_data_status.emit("A website-data clear is already in progress.")
            return False
        if not tab or not tab.ready or not tab.bridge or tab.closed:
            self.website_data_status.emit("A ready WebView2 tab is required.")
            return False
        if tab.website_clear_uncertain:
            self.website_data_status.emit("The previous clear result is unknown; use another tab or restart before retrying.")
            return False
        self._clearing_tab = tab
        try:
            tab.bridge.clear_website_data(kind)
        except (RuntimeError, OSError, ValueError) as exc:
            self._clearing_tab = None
            self.website_data_status.emit(f"Could not start website-data clear: {exc}")
            return False
        self.website_data_status.emit("Clearing website data… Keep this tab open until completion.")
        return True

    def website_data_finished(self, tab, result):
        if tab is not self._clearing_tab:
            return
        self._clearing_tab = None
        if result < 0:
            message = f"Website-data clear failed (HRESULT 0x{result & 0xffffffff:08X}); data may be partially cleared."
        else:
            message = "Selected WebView2 website data cleared. Parware history was not changed."
        self.website_data_status.emit(message)
        self.statusBar().showMessage(message)

    def website_data_abandoned(self, tab):
        if tab is self._clearing_tab:
            self._clearing_tab = None
            tab.website_clear_uncertain = True
            message = "Tab closed or WebView2 failed before website-data clear completed; the result is unknown."
            self.website_data_status.emit(message)
            self.statusBar().showMessage(message)

    def open_media(self):
        tab = self.current()
        if not tab or not tab.ready or not tab.bridge or tab.closed or tab.at_home:
            self.show_error("Open a page in a ready tab to use media controls.")
            return
        if self._media_dialog:
            self._media_dialog.close()
        self._media_dialog = MediaDialog(self, tab)
        self._media_dialog.finished.connect(self.media_dialog_closed)
        self._media_dialog.show()

    @Slot(int)
    def media_dialog_closed(self, _result):
        self._media_dialog = None

    def open_downloads(self):
        if self._downloads_dialog is None:
            self._downloads_dialog = DownloadsDialog(self.download_manager, self.preferences.language, self)
            self._downloads_dialog.finished.connect(self._downloads_closed)
        self._downloads_dialog.show(); self._downloads_dialog.raise_(); self._downloads_dialog.activateWindow()

    def _downloads_closed(self, _result):
        self._downloads_dialog = None

    def open_webview_downloads(self):
        self.run("open_downloads")

    def show_menu(self):
        menu = QMenu(self)
        menu.addAction(self.t("New tab"), self.new_tab)
        reopen = menu.addAction(self.t("Reopen closed tab"), self.reopen_tab)
        reopen.setEnabled(bool(self._recently_closed))
        menu.addSeparator()
        bookmarks = menu.addAction(self.t("Bookmarks"), self.bookmarks); bookmarks.setEnabled(bool(self.store))
        history = menu.addAction(self.t("History"), self.history); history.setEnabled(bool(self.store))
        menu.addAction(self.t("Downloads"), self.open_downloads)
        native_downloads = menu.addAction(self.t("WebView2 downloads"), self.open_webview_downloads)
        native_downloads.setEnabled(bool(self.current() and self.current().ready))
        media = menu.addAction(self.t("Media controls"), self.open_media)
        media.setEnabled(bool(self.current() and self.current().ready and not self.current().at_home))
        settings = menu.addAction(self.t("Customize"), self.customize); settings.setEnabled(not bool(self._preferences_error))
        menu.addSeparator()
        menu.addAction(self.t("About Parware"), self.about)
        button = self.bar.widgetForAction(self.menu_action)
        if button: menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def about(self):
        QMessageBox.information(self, self.t("About Parware"),
            self.t("Parware 1.15.7\nInterface: PySide6 / Qt {version}\nEngine: Microsoft Edge WebView2 (runtime required)\nThis development build is not yet verified on Windows.", version=qVersion()))

    def t(self, text, **kwargs):
        return tr(self.preferences.language, text, **kwargs)

    def customize(self):
        if self.preference_store and not self._preferences_error:
            CustomizationDialog(self).exec()

    def update_preferences(self, **changes):
        try:
            updated = self.preferences.updated(**changes)
        except ValueError as exc:
            self.show_error(self.t("Preferences could not be saved: {error}", error=str(exc)))
            return False
        return self.replace_preferences(updated)

    def replace_preferences(self, preferences):
        try:
            if not self.preference_store or self._preferences_error:
                raise OSError("Preferences storage is unavailable.")
            self.preference_store.save(preferences)
        except (OSError, ValueError) as exc:
            self.show_error(self.t("Preferences could not be saved: {error}", error=str(exc)))
            return False
        previous = self.preferences
        self.preferences = preferences
        session_warning = ""
        if previous.startup_mode == "restore" and preferences.startup_mode != "restore" and self.session_store:
            self.session_timer.stop()
            try:
                self.session_store.clear()
                self._session_error = ""
            except OSError as exc:
                self._session_error = str(exc)
                session_warning = f"Could not remove saved session: {exc}"
        self.apply_preferences()
        self.schedule_session()
        if session_warning: self.show_error(session_warning)
        return True

    def system_theme_changed(self, *_):
        if self.preferences.theme == "system": self.apply_preferences()

    def apply_preferences(self):
        p = self.preferences
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if p.language == "ar" else Qt.LayoutDirection.LeftToRight)
        self.address.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        scheme = QGuiApplication.styleHints().colorScheme()
        self.setStyleSheet(stylesheet(from_preferences(p, system_dark=scheme != Qt.ColorScheme.Light)))
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea if p.toolbar_position == "top" else Qt.ToolBarArea.BottomToolBarArea, self.bar)
        self.tabs.setTabPosition(QTabWidget.TabPosition.North if p.tab_position == "top" else QTabWidget.TabPosition.South)
        self.bookmarks_bar.setWindowTitle(self.t("Bookmark bar"))
        self.bookmarks_bar.setVisible(p.show_bookmark_bar and bool(self.store))
        self.refresh_bookmarks_bar()
        actions = {"back": self.back_action, "forward": self.forward_action, "reload": self.reload_action,
                   "home": self.home_action, "bookmark": self.bookmark_action,
                   "bookmarks": self.library_action, "history": self.history_action}
        for key, action in actions.items(): action.setVisible(getattr(p, "show_" + key))
        self.back_action.setText("→" if p.language == "ar" else "←")
        self.forward_action.setText("←" if p.language == "ar" else "→")
        self.library_action.setText(self.t("Bookmarks")); self.history_action.setText(self.t("History"))
        for action, name, shortcut in ((self.back_action, "Back", "Alt+Left"), (self.forward_action, "Forward", "Alt+Right"),
                (self.reload_action, "Reload", "Ctrl+R"), (self.stop_action, "Stop loading", ""), (self.home_action, "Home", "Alt+Home"),
                (self.bookmark_action, "Bookmark current page", "Ctrl+D"), (self.library_action, "Manage bookmarks", "Ctrl+Shift+B"),
                (self.history_action, "Browsing history", "Ctrl+H"), (self.new_action, "New tab", "Ctrl+T"),
                (self.customize_action, "Customize", "Ctrl+,"), (self.menu_action, "Main menu", "Alt+M"),
                (self.downloads_action, "Downloads", "Ctrl+J")):
            action.setToolTip(f"{self.t(name)} ({shortcut})" if shortcut else self.t(name))
            action.setStatusTip(self.t(name))
            button = self.bar.widgetForAction(action)
            if button: button.setAccessibleName(self.t(name))
        self.new_tab_button.setToolTip(f"{self.t('New tab')} (Ctrl+T)")
        self.new_tab_button.setAccessibleName(self.t("New tab"))
        self.tabs.tabBar().setAccessibleName(self.t("Tabs"))
        self.address.setPlaceholderText(self.t("Search or enter a web address"))
        self.address.setAccessibleName(self.t("Address and search"))
        for index in range(self.tabs.count()):
            tab = self.tabs.widget(index)
            tab.home_page.search_provider = p.search_provider
            tab.home_page.retranslate(p.language)
            self.tab_changed(tab)
        self.refresh()

    def schedule_session(self, *_):
        if not self._restoring and not self._closing and not self._session_error and self.preferences.startup_mode == "restore" and self.session_store:
            self.session_timer.start()

    def save_session(self):
        if self.preferences.startup_mode != "restore" or not self.session_store or self._session_error or not self.tabs.count(): return
        urls = []
        for index in range(self.tabs.count()):
            url = self.tabs.widget(index).session_url
            try:
                if url and validate_url(url) != url: url = None
            except ValueError: url = None
            urls.append(url)
        try:
            self.session_store.save(Session(tuple(urls), self.tabs.currentIndex()))
        except (ValueError, OSError) as exc:
            self.show_error(f"Could not save session: {exc}")

    def shutdown(self):
        """Close all native controllers before the Qt application is torn down."""
        if self._closing:
            return
        self.session_timer.stop()
        self.save_session()
        self._closing = True
        self.download_manager.shutdown()
        for index in range(self.tabs.count()):
            self.tabs.widget(index).shutdown()

    def download_history_error(self, message):
        if self._closing:
            message += " " + self.t("Close the window again to retry saving downloads.")
        self.show_error(message)

    def download_history_flushed(self):
        if self._closing:
            self._downloads_close_ready = True
            QTimer.singleShot(0, self.close)

    def closeEvent(self, event):
        if self._downloads_close_ready:
            super().closeEvent(event)
            return
        event.ignore()
        if not self._closing:
            self.shutdown()
        elif self.download_manager.writer.failure:
            result = QMessageBox.warning(
                self, self.t("Downloads"),
                self.t("Download history could not be saved. Retry, cancel closing, or discard unsaved changes?"),
                QMessageBox.StandardButton.Retry | QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Discard,
                QMessageBox.StandardButton.Retry,
            )
            if result == QMessageBox.StandardButton.Retry:
                self.download_manager.writer.retry()
            elif result == QMessageBox.StandardButton.Discard:
                self._downloads_close_ready = True
                QTimer.singleShot(0, self.close)
