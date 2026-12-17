"""Unit-test Phase 1 lifecycle logic with Qt stand-ins, not a real WebEngine."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class Signal:
    def __init__(self):
        self.callbacks = []

    def connect(self, callback):
        self.callbacks.append(callback)

    def emit(self, *args):
        for callback in self.callbacks:
            callback(*args)


class FakeTimer:
    instances = []

    def __init__(self, parent):
        self.parent = parent
        self.timeout = Signal()
        self.active = False
        self.started = []
        self.single_shot = False
        self.__class__.instances.append(self)

    def setSingleShot(self, value):
        self.single_shot = value

    def start(self, interval):
        self.active = True
        self.started.append(interval)

    def stop(self):
        self.active = False

    def fire(self):
        # The caller may deliberately fire a queued callback after cancellation.
        self.active = False
        self.timeout.emit()


class FakeThread:
    level = 0
    @classmethod
    def currentThread(cls):
        return cls
    @classmethod
    def loopLevel(cls):
        return cls.level


class FakeApplication:
    current = None
    hook = None

    def __init__(self, args):
        self.exits = []
        self.executed = False
        FakeApplication.current = self

    @classmethod
    def instance(cls):
        return cls.current

    def thread(self):
        return FakeThread

    def exit(self, code):
        self.exits.append(code)

    def exec(self):
        self.executed = True
        if self.hook:
            type(self).hook()
        return self.exits[-1] if self.exits else 0


class FakeObject:
    scheduled = []
    suppress_page_destruction = False
    skip_window_deferred = False
    synchronously_deleted = []

    def __init__(self, parent=None):
        self.parent = parent
        self.destroyed = Signal()
        self.children = []
        self.pending_deletion = False
        self.valid = True
        if isinstance(parent, FakeObject):
            parent.children.append(self)

    def thread(self):
        return FakeThread

    def deleteLater(self):
        self.pending_deletion = True
        FakeObject.scheduled.append(type(self).__name__)

    def destroy_tree(self):
        # Models the calls needed by the controller, not actual QObject timing.
        self.destroyed.emit()
        self.valid = False
        for child in self.children:
            if isinstance(child, FakePage) and FakeObject.suppress_page_destruction:
                continue
            child.destroy_tree()


class FakeProfile(FakeObject):
    pass


class FakePage(FakeObject):
    def __init__(self, profile, parent):
        super().__init__(parent)
        self.profile = profile

    def isLoading(self):
        return self.parent.loading


class FakeWindow(FakeObject):
    instances = []

    def __init__(self):
        super().__init__()
        self.closed = False
        self.__class__.instances.append(self)

    def setWindowTitle(self, title):
        pass

    def resize(self, width, height):
        pass

    def setCentralWidget(self, widget):
        pass

    def show(self):
        pass

    def close(self):
        self.closed = True


class FakeView(FakeObject):
    def __init__(self, parent):
        super().__init__(parent)
        self.loadStarted = Signal()
        self.loadFinished = Signal()
        self.loading = False

    def load(self, url):
        self.loading = True
        self.loadStarted.emit()

    def setPage(self, page):
        self.web_page = page

    def page(self):
        return self.web_page

    def stop(self):
        self.loading = False

    def finish(self, ok):
        self.loading = False
        self.loadFinished.emit(ok)


class FakeMessageBox:
    messages = []

    @classmethod
    def critical(cls, parent, title, message):
        cls.messages.append((title, message))


class AppLifecycleTests(unittest.TestCase):
    def setUp(self):
        FakeApplication.current = None
        FakeApplication.hook = None
        FakeThread.level = 0
        FakeTimer.instances = []
        FakeWindow.instances = []
        FakeMessageBox.messages = []
        FakeObject.scheduled = []
        FakeObject.suppress_page_destruction = False
        FakeObject.skip_window_deferred = False
        FakeObject.synchronously_deleted = []
        core = types.ModuleType("PySide6.QtCore")
        core.QTimer = FakeTimer
        core.QThread = FakeThread
        core.QEvent = types.SimpleNamespace(Type=types.SimpleNamespace(DeferredDelete=52))
        def send_posted_events(obj, event_type):
            assert event_type == 52 and obj.pending_deletion
            if isinstance(obj, FakeWindow) and FakeObject.skip_window_deferred:
                return
            obj.destroy_tree()
        core.QCoreApplication = types.SimpleNamespace(sendPostedEvents=send_posted_events)
        core.QUrl = types.SimpleNamespace(fromLocalFile=lambda path: path)
        widgets = types.ModuleType("PySide6.QtWidgets")
        widgets.QApplication = FakeApplication
        widgets.QMainWindow = FakeWindow
        widgets.QMessageBox = FakeMessageBox
        web = types.ModuleType("PySide6.QtWebEngineWidgets")
        web.QWebEngineView = FakeView
        engine = types.ModuleType("PySide6.QtWebEngineCore")
        engine.QWebEnginePage = FakePage
        engine.QWebEngineProfile = FakeProfile
        shiboken = types.ModuleType("shiboken6")
        shiboken.isValid = lambda obj: obj.valid
        def delete(obj):
            FakeObject.synchronously_deleted.append(type(obj).__name__)
            obj.destroy_tree()
        shiboken.delete = delete
        modules = {"shiboken6": shiboken, "PySide6": types.ModuleType("PySide6"), "PySide6.QtCore": core,
                   "PySide6.QtWidgets": widgets, "PySide6.QtWebEngineWidgets": web,
                   "PySide6.QtWebEngineCore": engine}
        self.modules_patch = patch.dict(sys.modules, modules)
        self.modules_patch.start()
        self.addCleanup(self.modules_patch.stop)
        path = Path(__file__).resolve().parents[1] / "src" / "parware" / "app.py"
        spec = importlib.util.spec_from_file_location("parware_app_test", path)
        self.app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.app)

    def test_existing_ordinary_application_is_rejected_before_window_or_timer(self):
        FakeApplication([])
        with self.assertRaisesRegex(RuntimeError, "requires a LifecycleApplication.*incompatible QApplication"):
            self.app.run()
        self.assertEqual(FakeWindow.instances, [])
        self.assertEqual(FakeTimer.instances, [])

    def test_cleanup_rejects_active_event_loop(self):
        application = self.app.LifecycleApplication([])
        window = self.app.SmokeWindow()
        FakeThread.level = 1
        with self.assertRaisesRegex(RuntimeError, "inactive Qt event loop"):
            self.app.dispose_window(window)
        self.assertEqual(FakeObject.scheduled, [])

    def test_cleanup_rejects_active_notify(self):
        application = self.app.LifecycleApplication([])
        window = self.app.SmokeWindow()
        self.app._EVENT_STATE.notify_depth = 1
        try:
            with self.assertRaisesRegex(RuntimeError, "no active event delivery"):
                self.app.dispose_window(window)
        finally:
            self.app._EVENT_STATE.notify_depth = 0
        self.assertEqual(FakeObject.scheduled, [])

    def test_cleanup_rejects_wrong_thread(self):
        application = self.app.LifecycleApplication([])
        window = self.app.SmokeWindow()
        with patch.object(window, "thread", return_value=object()):
            with self.assertRaisesRegex(RuntimeError, "owning GUI thread"):
                self.app.dispose_window(window)
        self.assertEqual(FakeObject.scheduled, [])

    def test_loading_starts_single_shot_timer(self):
        def check():
            timer = FakeTimer.instances[0]
            self.assertTrue(timer.single_shot)
            self.assertTrue(timer.active)
            self.assertEqual(timer.started, [30000])
        FakeApplication.hook = check
        self.assertEqual(self.app.run(), 0)
        self.assertFalse(FakeTimer.instances[0].active)

    def test_success_cancels_timer_and_queued_timeout_is_harmless(self):
        def check():
            timer = FakeTimer.instances[0]
            window = FakeWindow.instances[0]
            window.view.finish(True)
            self.assertFalse(timer.active)
            # Even a stale callback cannot report an error after success.
            window.view.loading = True
            timer.fire()
        FakeApplication.hook = check
        self.assertEqual(self.app.run(), 0)
        self.assertEqual(FakeMessageBox.messages, [])
        self.assertEqual(FakeApplication.current.exits, [])

    def test_timeout_reports_only_once(self):
        def check():
            timer = FakeTimer.instances[0]
            window = FakeWindow.instances[0]
            timer.fire()
            timer.fire()
            window.view.finish(False)
        FakeApplication.hook = check
        self.assertEqual(self.app.run(), 1)
        self.assertEqual([title for title, _ in FakeMessageBox.messages], ["Load timed out"])
        self.assertEqual(FakeApplication.current.exits, [1])

    def test_timeout_checks_page_loading(self):
        def check():
            FakeWindow.instances[0].view.loading = False
            FakeTimer.instances[0].fire()
        FakeApplication.hook = check
        self.assertEqual(self.app.run(), 0)
        self.assertEqual(FakeMessageBox.messages, [])

    def test_missing_fixture_shows_error_and_exits_without_event_loop(self):
        original = self.app.SmokeWindow.load_fixture

        def load_missing(window):
            window.fixture = Path(__file__).parent / "nonexistent-phase1-fixture.html"
            return original(window)

        with patch.object(self.app.SmokeWindow, "load_fixture", load_missing):
            self.assertEqual(self.app.run(), 1)
        self.assertEqual(FakeMessageBox.messages[0][0], "Local test page missing")
        self.assertIn("nonexistent-phase1-fixture.html", FakeMessageBox.messages[0][1])
        self.assertTrue(FakeWindow.instances[0].closed)
        self.assertFalse(FakeApplication.current.executed)
        self.assertFalse(FakeTimer.instances[0].active)

    def test_shutdown_schedules_only_window_then_profile(self):
        # A stand-in verifies control flow only; real QObject tests are separate.
        self.assertEqual(self.app.run(), 0)
        self.assertEqual(FakeObject.scheduled, ["SmokeWindow", "FakeProfile"])

    def test_failed_deferred_window_deletion_uses_window_fallback(self):
        FakeObject.skip_window_deferred = True
        with patch.object(self.app._LOG, "warning") as warning:
            self.assertEqual(self.app.run(), 0)
        warning.assert_called()
        self.assertEqual(FakeObject.synchronously_deleted, ["SmokeWindow"])
        self.assertEqual(FakeObject.scheduled, ["SmokeWindow", "FakeProfile"])

    def test_profile_not_scheduled_if_page_destruction_not_observed(self):
        FakeObject.suppress_page_destruction = True
        with self.assertRaisesRegex(RuntimeError, "profile not explicitly released"):
            self.app.run()
        self.assertEqual(FakeObject.scheduled, ["SmokeWindow"])

    def test_failed_load_stops_timer_and_reports_once(self):
        def check():
            FakeWindow.instances[0].view.finish(False)
            self.assertFalse(FakeTimer.instances[0].active)
            FakeTimer.instances[0].fire()
        FakeApplication.hook = check
        self.assertEqual(self.app.run(), 1)
        self.assertEqual([title for title, _ in FakeMessageBox.messages], ["Load failed"])
