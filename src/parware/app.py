"""Minimal local-only WebEngine window, not a browser implementation."""

import sys
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox
from PySide6.QtWebEngineWidgets import QWebEngineView

FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "webengine_smoke.html"


class SmokeWindow(QMainWindow):
    def __init__(self, fixture: Path = FIXTURE):
        super().__init__()
        self.setWindowTitle("Parware Browser — Phase 1 compatibility probe")
        self.resize(1000, 700)
        self.view = QWebEngineView(self)
        self.setCentralWidget(self.view)
        self.fixture = fixture

    def load_fixture(self):
        if not self.fixture.is_file():
            raise FileNotFoundError(f"Local test fixture not found: {self.fixture}")
        self.view.load(QUrl.fromLocalFile(str(self.fixture.resolve())))


def run() -> int:
    application = QApplication.instance() or QApplication(sys.argv)
    window = SmokeWindow()
    failed = False
    loading = False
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
        if not failed:
            loading = True
            timer.start(30000)

    def on_load_finished(ok):
        nonlocal loading
        loading = False
        timer.stop()
        if not ok:
            report_failure("Load failed", "The local WebEngine test page could not be loaded.")

    def on_timeout():
        nonlocal loading
        if loading and not failed and window.view.page().isLoading():
            loading = False
            report_failure("Load timed out", "The local WebEngine test page did not finish loading.")

    timer.timeout.connect(on_timeout)
    window.view.loadStarted.connect(on_load_started)
    window.view.loadFinished.connect(on_load_finished)
    window.show()
    try:
        window.load_fixture()
    except FileNotFoundError as exc:
        report_failure("Local test page missing", str(exc))
        window.close()
        return 1

    if failed:
        window.close()
        return 1
    result = application.exec()
    timer.stop()
    return 1 if failed else result
