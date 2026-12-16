"""Offscreen Qt tests use a fake bridge, never a substitute browser engine."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from PySide6.QtCore import QObject, Signal, Qt
    from PySide6.QtWidgets import QApplication
except ImportError as exc:
    QT_IMPORT_ERROR = str(exc)
    QApplication = None

if QApplication:
    from parware.window import BrowserWindow, HOME
    from parware.customization import CustomizationDialog
    from parware.library import LibraryDialog
    class FakeBridge(QObject):
        ready = Signal()
        source_changed = Signal(str)
        title_changed = Signal(str)
        navigation_started = Signal(str)
        navigation_completed = Signal(str, bool)
        navigation_error = Signal(str, int)
        history_changed = Signal(bool, bool)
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
        def __init__(self, *_args):
            super().__init__(); self.calls = []; self.closed = False; self.media_id = 0
        @property
        def supports_download_actions(self): return True
        def activate(self): pass
        def has_pending_download_events(self): return False
        def navigate(self, url): self.calls.append(("navigate", url))
        def back(self): self.calls.append(("back",))
        def forward(self): self.calls.append(("forward",))
        def reload(self): self.calls.append(("reload",))
        def stop(self): self.calls.append(("stop",))
        def open_downloads(self): self.calls.append(("open_downloads",))
        def release_download(self, ident): self.calls.append(("release_download", ident)); return True
        def new_media_request_id(self): self.media_id += 1; return self.media_id
        def execute_media_script(self, ident, script): self.calls.append(("media_script", ident, script))
        def set_audio_muted(self, value): self.calls.append(("set_audio_muted", value))
        def permission_response(self, ident, allow): self.calls.append(("permission_response", ident, allow))
        def clear_website_data(self, kind): self.calls.append(("clear_website_data", kind))
        def resize(self, width, height): self.calls.append(("resize", width, height))
        def close(self): self.closed = True


@unittest.skipIf(QApplication is None, "Qt Widgets unavailable: " + (QT_IMPORT_ERROR if QApplication is None else ""))
class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setApplicationName("ParwareTest")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [patch("parware.tab.WebViewBridge", FakeBridge),
                        patch("parware.window.QStandardPaths.writableLocation", return_value=self.tmp.name)]
        for p in self.patches: p.start()
        self.window = BrowserWindow(Path("unused.dll"))
        self.app.processEvents()
        self.tab = self.window.current()
        self.bridge = self.tab.bridge

    def tearDown(self):
        self.window.close()
        self.window.pool.waitForDone()
        for p in reversed(self.patches): p.stop()
        self.tmp.cleanup()

    def test_search_provider_applies_to_address_and_home_page(self):
        from urllib.parse import parse_qs, urlsplit
        self.bridge.ready.emit(); self.app.processEvents()
        self.window.address.setText("محرك Python")
        self.window.navigate_input()
        url = self.bridge.calls[-1][1]
        self.assertEqual(parse_qs(urlsplit(url).query)["q"], ["محرك Python"])
        self.assertTrue(url.startswith("http://127.0.0.1:8000/"))
        self.assertTrue(self.window.update_preferences(search_provider="bing"))
        self.tab.home_page.search.setText("hello world")
        self.tab.home_page.search_input()
        self.assertEqual(self.bridge.calls[-1], ("navigate", "https://www.bing.com/search?q=hello+world"))
        self.window.address.setText("https://example.com/")
        self.window.navigate_input()
        self.assertEqual(self.bridge.calls[-1], ("navigate", "https://example.com/"))

    def test_local_search_connection_failure_is_reported(self):
        self.bridge.ready.emit(); self.app.processEvents()
        self.window.address.setText("a query"); self.window.navigate_input()
        self.bridge.navigation_started.emit("100")
        self.bridge.navigation_error.emit("100", 12)
        self.bridge.navigation_completed.emit("100", False)
        self.assertIn("Parware Search is unavailable", self.tab.message)

    def test_rejected_navigation_does_not_replace_snapshot(self):
        from parware.bridge import BridgeError
        self.bridge.ready.emit()
        self.tab.run("navigate", "https://old.example/")
        self.bridge.source_changed.emit("https://old.example/")
        with patch.object(self.bridge, "navigate", side_effect=BridgeError("navigation rejected")):
            self.tab.run("navigate", "https://new.example/")
        self.assertEqual(self.tab.session_url, "https://old.example/")

    def test_duplicate_pending_navigation_and_reopen_failure(self):
        self.bridge.ready.emit()
        self.tab.run("navigate", "https://old.example/")
        self.bridge.source_changed.emit("https://old.example/")
        self.tab.run("navigate", "https://new.example/")
        self.assertEqual(self.tab.session_url, "https://new.example/")
        self.window.duplicate_tab(self.tab)
        self.assertEqual(self.window.current().initial_url, "https://new.example/")
        self.window.close_current_tab()
        pending = list(self.window._recently_closed)
        with patch.object(self.window, "profile", None):
            self.window.reopen_tab()
        self.assertEqual(self.window._recently_closed, pending)
        self.window.reopen_tab()
        self.assertEqual(self.window.current().initial_url, "https://new.example/")

    def test_download_panel_observes_real_bridge_snapshot_and_controls(self):
        from parware.download_events import parse_download_snapshot
        self.bridge.ready.emit()
        snapshot = parse_download_snapshot(1, "0\n0\n50\n100\n0\nhttps://example.com/file\nC:/file.txt")
        self.bridge.download_snapshot.emit(snapshot)
        self.window.open_downloads()
        panel = self.window._downloads_dialog
        self.assertEqual(panel.list.count(), 1)
        panel.list.setCurrentRow(0)
        self.assertEqual(panel.progress.value(), 50)
        self.assertTrue(panel.buttons["Pause"].isEnabled())
        self.assertFalse(panel.buttons["Resume"].isEnabled())
        self.window.close_current_tab()
        self.assertIsNot(self.window.current(), self.tab)
        self.assertIn(self.tab, self.window.download_manager.background_tabs)
        self.assertFalse(self.bridge.closed)
        completed = parse_download_snapshot(1, "2\n0\n100\n100\n0\nhttps://example.com/file\nC:/file.txt")
        self.bridge.download_snapshot.emit(completed)
        self.app.processEvents()
        self.assertTrue(self.bridge.closed)
        self.assertNotIn(self.tab, self.window.download_manager.background_tabs)
        panel.close()

    def test_queued_download_event_retains_tab_until_delivered(self):
        from parware.download_events import parse_download_snapshot
        self.bridge.ready.emit()
        with patch.object(self.bridge, "has_pending_download_events", return_value=True):
            self.window.close_current_tab()
            self.assertIn(self.tab, self.window.download_manager.background_tabs)
            self.assertFalse(self.bridge.closed)
        self.bridge.download_snapshot.emit(parse_download_snapshot(1, "0\n0\n1\n10\n0\nhttps://example.com/a\nC:/a"))
        self.bridge.download_events_drained.emit()
        self.app.processEvents()
        self.assertFalse(self.bridge.closed)
        self.bridge.download_snapshot.emit(parse_download_snapshot(1, "2\n0\n10\n10\n0\nhttps://example.com/a\nC:/a"))
        self.bridge.download_events_drained.emit()
        self.app.processEvents()
        self.assertTrue(self.bridge.closed)

    def test_two_downloads_keep_background_tab_until_both_finish(self):
        from parware.download_events import parse_download_snapshot
        self.bridge.ready.emit()
        def snapshot(ident, state, reason=0):
            return parse_download_snapshot(ident, f"{state}\n{reason}\n5\n10\n0\nhttps://example.com/{ident}\nC:/file{ident}")
        self.bridge.download_snapshot.emit(snapshot(1, 0))
        self.bridge.download_snapshot.emit(snapshot(2, 0))
        self.window.close_current_tab()
        self.assertIn(self.tab, self.window.download_manager.background_tabs)
        self.bridge.download_snapshot.emit(snapshot(1, 2))
        self.app.processEvents()
        self.assertFalse(self.bridge.closed)
        self.bridge.download_snapshot.emit(snapshot(2, 1, 26))
        self.app.processEvents()
        self.assertTrue(self.bridge.closed)

    def test_shutdown_closes_background_download_controller(self):
        from parware.download_events import parse_download_snapshot
        self.bridge.ready.emit()
        self.bridge.download_snapshot.emit(parse_download_snapshot(1, "0\n0\n1\n10\n0\nhttps://example.com/a\nC:/a"))
        self.window.close_current_tab()
        self.assertFalse(self.bridge.closed)
        self.window.shutdown()
        self.assertTrue(self.bridge.closed)

    def test_popup_requests_and_new_tab_action(self):
        self.bridge.ready.emit()
        before = self.window.tabs.count()
        self.bridge.new_window_requested.emit("javascript:alert(1)")
        self.assertEqual(self.window.tabs.count(), before)
        self.bridge.new_window_requested.emit("https://example.com/popup")
        self.assertEqual(self.window.tabs.count(), before + 1)
        self.assertEqual(self.window.current().initial_url, "https://example.com/popup")
        self.assertIn(self.window.new_action, self.window.actions())
        self.window.new_action.trigger()
        self.assertEqual(self.window.tabs.count(), before + 2)

    def test_media_dialog_requires_real_results_and_ignores_stale(self):
        import json
        self.bridge.ready.emit()
        self.tab.run("navigate", "https://example.com/")
        self.bridge.source_changed.emit("https://example.com/")
        self.window.open_media()
        dialog = self.window._media_dialog
        try:
            self.assertFalse(dialog.buttons["play"].isEnabled())
            dialog.request("refresh")
            self.bridge.media_result.emit(999, "null")
            self.assertIsNone(dialog.snapshot)
            result = dict(status="ok", href="https://example.com/", clock=1, title="Example", paused=True,
                          position=2, duration=10, volume=.5, muted=False, source="https://example.com/audio")
            self.bridge.media_result.emit(1, json.dumps(result))
            self.assertTrue(dialog.buttons["play"].isEnabled())
            dialog.request("play")
            self.assertEqual(self.bridge.calls[-1][0:2], ("media_script", 2))
            self.bridge.navigation_started.emit("2")
            self.bridge.media_result.emit(2, json.dumps(result))
            self.assertIsNone(dialog.snapshot)
        finally:
            dialog.close()

    def test_audio_state_and_mute_are_driven_by_runtime(self):
        self.bridge.ready.emit()
        self.assertIsNone(self.tab.audio_muted)
        self.tab.set_muted(True)
        self.assertNotIn(("set_audio_muted", True), self.bridge.calls)
        self.bridge.audio_state_changed.emit(True, False)
        self.assertTrue(self.tab.audio_playing)
        self.assertIn("♪", self.window.tabs.tabText(self.window.tabs.indexOf(self.tab)))
        self.tab.set_muted(True)
        self.assertIn(("set_audio_muted", True), self.bridge.calls)
        self.assertFalse(self.tab.audio_muted)  # No optimistic state.
        self.bridge.audio_state_changed.emit(True, True)
        self.assertTrue(self.tab.audio_muted)
        self.bridge.process_failed.emit(0)
        self.assertIsNone(self.tab.audio_muted)

    def test_permission_prompt_canceled_on_navigation_and_never_auto_allows(self):
        self.bridge.ready.emit()
        self.tab.run("navigate", "https://example.com/")
        self.bridge.permission_requested.emit(7, 2, "https://example.com/path", True)
        self.window.permission_coordinator.pool.waitForDone()
        self.app.processEvents()
        self.assertIn((self.tab, 7), self.window.permission_coordinator.pending)
        self.assertNotIn(("permission_response", 7, True), self.bridge.calls)
        self.bridge.permission_canceled.emit(7)
        self.assertNotIn((self.tab, 7), self.window.permission_coordinator.pending)
        self.assertNotIn(("permission_response", 7, True), self.bridge.calls)

    def test_website_data_clearing_completion_failure_and_abandoned(self):
        self.bridge.ready.emit()
        messages = []
        self.window.website_data_status.connect(messages.append)
        self.assertTrue(self.window.clear_website_data(1))
        self.assertIn(("clear_website_data", 1), self.bridge.calls)
        self.assertFalse(self.window.clear_website_data(2))
        self.bridge.website_data_cleared.emit(-1)
        self.assertIn("failed", messages[-1])
        self.assertTrue(self.window.clear_website_data(3))
        self.bridge.website_data_cleared.emit(0)
        self.assertIn("cleared", messages[-1])
        self.assertTrue(self.window.clear_website_data(2))
        self.window.close_current_tab()
        self.assertIn("unknown", messages[-1])

    def test_download_dialog_uses_active_controller_and_reveals_host(self):
        self.bridge.ready.emit()
        self.bridge.download_started.emit()
        self.assertIn("Download started", self.tab.message)
        self.assertTrue(self.tab.at_home)
        self.window.open_webview_downloads()
        self.assertFalse(self.tab.at_home)
        self.assertIn(("open_downloads",), self.bridge.calls)

    def test_navigation_and_isolated_tabs(self):
        self.assertFalse(self.window.address.isEnabled())
        self.bridge.ready.emit()
        self.assertTrue(self.tab.at_home)
        self.assertNotIn(("navigate", HOME), self.bridge.calls)
        self.window.address.setText("example.com")
        self.window.navigate_input()
        self.assertIn(("navigate", "https://example.com"), self.bridge.calls)
        self.bridge.navigation_started.emit("1")
        self.bridge.source_changed.emit("https://example.com/")
        self.bridge.history_changed.emit(True, False)
        self.assertTrue(self.window.back_action.isEnabled())
        self.window.back_action.trigger()
        self.assertIn(("back",), self.bridge.calls)
        self.window.new_tab()
        self.app.processEvents()
        second = self.window.current()
        self.assertIsNot(second, self.tab)
        second.bridge.ready.emit()
        self.assertFalse(self.window.back_action.isEnabled())
        self.window.tabs.setCurrentWidget(self.tab)
        self.assertTrue(self.window.back_action.isEnabled())
        self.window.close_current_tab()
        self.assertTrue(self.bridge.closed)
        self.assertIs(self.window.current(), second)

    def test_overlapping_navigation_and_history(self):
        self.bridge.ready.emit()
        self.bridge.navigation_started.emit("1")
        self.bridge.navigation_started.emit("2")
        self.tab.run("navigate", "https://example.org/")
        self.bridge.navigation_completed.emit("1", True)
        self.assertTrue(self.tab.loading)
        self.bridge.source_changed.emit("https://example.org/")
        self.bridge.title_changed.emit("Example")
        self.bridge.navigation_completed.emit("2", True)
        self.assertFalse(self.tab.loading)
        self.window.pool.waitForDone()
        self.assertEqual(self.window.store.history()[0][1:3], ("Example", "https://example.org/"))
        self.window.bookmark_current()
        self.assertEqual(self.window.store.bookmarks()[0][1:], ("Example", "https://example.org/"))

    def test_failed_navigation_and_last_tab(self):
        self.bridge.ready.emit()
        self.bridge.navigation_started.emit("3")
        self.bridge.navigation_error.emit("3", 7)
        self.bridge.navigation_completed.emit("3", False)
        self.assertIn("error 7", self.tab.message)
        self.window.close_current_tab()
        self.assertTrue(self.bridge.closed)
        self.assertEqual(self.window.tabs.count(), 1)

    def test_missing_app_data_disables_navigation(self):
        with patch("parware.window.QStandardPaths.writableLocation", return_value=""):
            window = BrowserWindow(Path("unused.dll"))
            try:
                self.assertEqual(window.tabs.count(), 0)
                self.assertFalse(window.address.isEnabled())
                self.assertFalse(window.reload_action.isEnabled())
                self.assertFalse(window.library_action.isEnabled())
            finally:
                window.close()

    def test_preferences_change_ui_and_persist(self):
        window = self.window
        self.assertTrue(window.update_preferences(theme="light", language="ar", toolbar_position="bottom", tab_position="bottom", tab_shape="square", show_home=False, font_size=13))
        self.assertEqual(window.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        self.assertEqual(window.address.layoutDirection(), Qt.LayoutDirection.LeftToRight)
        self.assertEqual(window.toolBarArea(window.bar), Qt.ToolBarArea.BottomToolBarArea)
        self.assertEqual(window.tabs.tabPosition(), window.tabs.TabPosition.South)
        self.assertFalse(window.home_action.isVisible())
        self.assertIn("#f4f5fa", window.styleSheet())
        self.assertEqual(window.preference_store.load(), window.preferences)
        other = BrowserWindow(Path("unused.dll"))
        try:
            self.assertEqual(other.preferences, window.preferences)
            self.assertEqual(other.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        finally:
            other.close()

    def test_engine_page_reports_controller_and_probe_without_claiming_health(self):
        dialog = CustomizationDialog(self.window)
        try:
            dialog.on_runtime_probe("Version: 130.0.1.2\nRegistration found; runtime load not tested.")
            text = dialog.descriptions["engine"].text()
            self.assertIn("130.0.1.2", text)
            self.assertIn("not tested", text)
            self.assertIn("not ready", text)
            self.bridge.ready.emit()
            self.assertIn("controller ready", dialog.engine_description())
        finally:
            dialog.close()

    def test_customization_controls_and_failed_save(self):
        dialog = CustomizationDialog(self.window)
        try:
            dialog.combos["theme"].setCurrentIndex(dialog.combos["theme"].findData("light"))
            self.assertEqual(self.window.preferences.theme, "light")
            dialog.checks["back"].setChecked(False)
            self.assertFalse(self.window.back_action.isVisible())
            previous = self.window.preferences
            with patch.object(self.window.preference_store, "save", side_effect=OSError("failure")):
                dialog.size.setValue(14)
            self.assertEqual(self.window.preferences, previous)
            self.assertEqual(dialog.size.value(), previous.font_size)
        finally:
            dialog.close()

    def test_home_shortcut_and_tab_reopen(self):
        self.bridge.ready.emit()
        self.assertTrue(self.tab.at_home)
        self.tab.home_page.search.setText("example.com")
        self.tab.home_page.search_input()
        self.assertIn(("navigate", "https://example.com"), self.bridge.calls)
        self.bridge.source_changed.emit("https://example.com/")
        self.window.home()
        self.assertTrue(self.tab.at_home)
        self.window.back()
        self.assertFalse(self.tab.at_home)
        self.window.forward()
        self.assertTrue(self.tab.at_home)
        self.window.close_current_tab()
        self.window.reopen_tab()
        self.assertEqual(self.window.tabs.count(), 2)

    def test_specific_startup_page(self):
        self.window.update_preferences(startup_mode="specific", startup_url="https://example.org/")
        other = BrowserWindow(Path("unused.dll"))
        try:
            self.app.processEvents()
            other.current().bridge.ready.emit()
            self.assertIn(("navigate", "https://example.org/"), other.current().bridge.calls)
        finally:
            other.close()

    def test_bookmark_search_filters_list(self):
        self.window.store.add_bookmark("Alpha", "https://alpha.example/")
        self.window.store.add_bookmark("Beta", "https://beta.example/")
        dialog = LibraryDialog(self.window.store, "bookmarks", self.window)
        try:
            dialog.search.setText("beta")
            visible = [dialog.items.item(i).text() for i in range(dialog.items.count()) if not dialog.items.item(i).isHidden()]
            self.assertEqual(len(visible), 1)
            self.assertIn("Beta", visible[0])
        finally:
            dialog.close()

    def test_session_save_and_restore_tabs(self):
        self.assertTrue(self.window.update_preferences(startup_mode="restore"))
        self.bridge.ready.emit()
        self.tab.run("navigate", "https://example.org/")
        self.bridge.source_changed.emit("https://example.org/")
        self.window.new_tab()
        self.window.save_session()
        saved = self.window.session_store.load()
        self.assertEqual(saved.tabs, ("https://example.org/", None))
        self.assertEqual(saved.selected, 1)
        other = BrowserWindow(Path("unused.dll"))
        try:
            self.assertEqual(other.tabs.count(), 2)
            self.assertEqual(other.tabs.currentIndex(), 1)
        finally:
            other.close()

    def test_settings_navigation_and_search(self):
        dialog = CustomizationDialog(self.window)
        try:
            self.assertGreaterEqual(dialog.sidebar.count(), 14)
            dialog.search.setText("privacy")
            self.assertFalse(dialog.items["privacy"].isHidden())
            self.assertTrue(dialog.items["appearance"].isHidden())
            dialog.search.clear()
            dialog.sidebar.setCurrentItem(dialog.items["fonts"])
            self.assertTrue(dialog.reset_section.isEnabled())
        finally:
            dialog.close()

    def test_bookmark_folder_filter_and_toolbar(self):
        folder = self.window.store.add_folder("Research")
        bookmark = self.window.store.add_bookmark("Docs", "https://example.org/")
        self.window.store.move_bookmark(bookmark, folder)
        dialog = LibraryDialog(self.window.store, "bookmarks", self.window)
        try:
            dialog.folder_filter.setCurrentIndex(dialog.folder_filter.findData(folder))
            self.assertEqual(dialog.items.count(), 1)
            self.assertIn("Docs", dialog.items.item(0).text())
            dialog.folder_filter.setCurrentIndex(dialog.folder_filter.findData(None))
            self.assertEqual(dialog.items.count(), 0)
        finally:
            dialog.close()
        self.window.update_preferences(show_bookmark_bar=True)
        self.assertTrue(self.window.preferences.show_bookmark_bar)
        self.assertTrue(any(action.text() == "Docs" for action in self.window.bookmarks_bar.actions()))

    def test_reopen_tab_while_initialization_is_pending(self):
        self.window.new_tab("https://pending.example/")
        pending = self.window.current()
        self.assertFalse(pending.ready)
        self.window.close_current_tab()
        self.window.reopen_tab()
        self.assertEqual(self.window.current().initial_url, "https://pending.example/")
