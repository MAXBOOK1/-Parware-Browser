"""Minimal local-only WebEngine window, not a browser implementation."""

import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QTimer, QUrl
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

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


def dispose_window(window):
    """Destroy the window and its children before releasing their profile.

    Run on the GUI thread while QApplication is alive. The page is a child of
    the view and must be destroyed by Qt's QObject ownership, not directly.
    """
    profile = window.profile
    destroyed = {"page": False, "view": False, "window": False, "profile": False}

    def mark(name):
        def on_destroyed(*_args):
            destroyed[name] = True
        return on_destroyed

    window.web_page.destroyed.connect(mark("page"))
    window.view.destroyed.connect(mark("view"))
    window.destroyed.connect(mark("window"))
    profile.destroyed.connect(mark("profile"))
    window.view.stop()
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(window, QEvent.Type.DeferredDelete)
    if not all(destroyed[name] for name in ("window", "view", "page")):
        raise RuntimeError("WebEngine window, view, or page was not destroyed; profile retained")
    profile.deleteLater()
    QCoreApplication.sendPostedEvents(profile, QEvent.Type.DeferredDelete)
    if not destroyed["profile"]:
        raise RuntimeError("WebEngine profile was not destroyed")


def run() -> int:
    application = QApplication.instance() or QApplication(sys.argv)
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
