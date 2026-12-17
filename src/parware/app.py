"""Minimal local-only WebEngine window, not a browser implementation."""

import logging
import sys
import threading
from pathlib import Path

import shiboken6

from PySide6.QtCore import QCoreApplication, QEvent, QThread, QTimer, QUrl
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

_LOG = logging.getLogger(__name__)
_EVENT_STATE = threading.local()


class LifecycleApplication(QApplication):
    """Track Qt notify calls so cleanup can reject active event delivery."""

    def notify(self, receiver, event):
        depth = getattr(_EVENT_STATE, "notify_depth", 0)
        _EVENT_STATE.notify_depth = depth + 1
        try:
            return super().notify(receiver, event)
        finally:
            _EVENT_STATE.notify_depth = depth


def _check_cleanup_context(window):
    app = QApplication.instance()
    current = QThread.currentThread()
    if app is None or current != app.thread() or current != window.thread():
        raise RuntimeError("WebEngine cleanup must run on the window's owning GUI thread")
    if not isinstance(app, LifecycleApplication):
        raise RuntimeError("WebEngine cleanup requires a LifecycleApplication to track event delivery")
    if current.loopLevel() != 0 or getattr(_EVENT_STATE, "notify_depth", 0) != 0:
        raise RuntimeError("WebEngine cleanup requires an inactive Qt event loop and no active event delivery")

FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "webengine_smoke.html"


class SmokeWindow(QMainWindow):
    def __init__(self, fixture: Path = FIXTURE):
        super().__init__()
        self.setWindowTitle("Parware Browser — Phase 1 compatibility probe")
        self.resize(1000, 700)
        self.view = QWebEngineView(self)
        self.setCentralWidget(self.view)
        # Keep the profile alive independently until its page has been destroyed.
        self.profile = QWebEngineProfile(QApplication.instance())
        self.web_page = QWebEnginePage(self.profile, self.view)
        self.view.setPage(self.web_page)
        self.fixture = fixture

    def load_fixture(self):
        if not self.fixture.is_file():
            raise FileNotFoundError(f"Local test fixture not found: {self.fixture}")
        self.view.load(QUrl.fromLocalFile(str(self.fixture.resolve())))


def _flush_deferred_deletes(obj):
    QCoreApplication.sendPostedEvents(obj, QEvent.Type.DeferredDelete)


def dispose_window(window):
    """Destroy the window's QObject tree before releasing its profile.

    Must run on the GUI thread after the event loop returns, or before it starts.
    If deferred deletion does not run, synchronously destroy the window, never
    the page directly. The profile is released only after all three wrappers are
    invalid. An unrecoverable native Qt failure cannot be safely repaired here.
    """
    _check_cleanup_context(window)
    profile, view, page = window.profile, window.view, window.web_page
    view.stop()
    window.close()
    window.deleteLater()
    try:
        _flush_deferred_deletes(window)
    except Exception as exc:
        _LOG.warning("Deferred window deletion failed: %s; using synchronous fallback", exc)

    if shiboken6.isValid(window):
        _check_cleanup_context(window)
        # Safe only here: on the GUI thread, outside a running Qt event callback.
        # QObject ownership deletes the view and its page as part of the window.
        _LOG.warning("Window deferred deletion did not complete; using synchronous fallback")
        shiboken6.delete(window)

    if any(shiboken6.isValid(obj) for obj in (window, view, page)):
        raise RuntimeError("WebEngine window, view, or page survived cleanup; profile not explicitly released")

    profile.deleteLater()
    try:
        _flush_deferred_deletes(profile)
    except Exception as exc:
        _LOG.warning("Deferred profile deletion failed: %s; using synchronous fallback", exc)
    if shiboken6.isValid(profile):
        _check_cleanup_context(profile)
        _LOG.warning("Profile deferred deletion did not complete; using synchronous fallback")
        shiboken6.delete(profile)
    if shiboken6.isValid(profile):
        raise RuntimeError("WebEngine profile survived cleanup")


def run() -> int:
    application = QApplication.instance()
    if application is not None and not isinstance(application, LifecycleApplication):
        raise RuntimeError("Parware requires a LifecycleApplication; an incompatible QApplication already exists")
    if application is None:
        application = LifecycleApplication(sys.argv)
    window = SmokeWindow()
    failed = False
    loading = False
    cleaning_up = False
    timer = QTimer(window)
    timer.setSingleShot(True)

    def report_failure(title, message):
        nonlocal failed
        if failed:
            return
        failed = True
        timer.stop()
        QMessageBox.critical(window, title, message)
        application.exit(1)

    def on_load_started():
        nonlocal loading
        if not failed and not cleaning_up:
            loading = True
            timer.start(30000)

    def on_load_finished(ok):
        nonlocal loading
        loading = False
        timer.stop()
        if not ok and not cleaning_up:
            report_failure("Load failed", "The local WebEngine test page could not be loaded.")

    def on_timeout():
        nonlocal loading
        if loading and not failed and window.view.page().isLoading():
            loading = False
            report_failure("Load timed out", "The local WebEngine test page did not finish loading.")

    timer.timeout.connect(on_timeout)
    window.view.loadStarted.connect(on_load_started)
    window.view.loadFinished.connect(on_load_finished)
    try:
        window.show()
        try:
            window.load_fixture()
        except FileNotFoundError as exc:
            report_failure("Local test page missing", str(exc))
            return 1
        if failed:
            return 1
        result = application.exec()
        return 1 if failed else result
    finally:
        cleaning_up = True
        timer.stop()
        dispose_window(window)
