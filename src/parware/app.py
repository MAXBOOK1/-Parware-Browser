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

    def on_load_finished(ok):
        nonlocal failed
        if not ok:
            failed = True
            QMessageBox.critical(window, "Load failed", "The local WebEngine test page could not be loaded.")
            application.exit(1)

    window.view.loadFinished.connect(on_load_finished)
    window.show()
    window.load_fixture()
    # A load that never completes must not appear successful.
    def check_timeout():
        if window.view.page().isLoading():
            on_load_finished(False)
    QTimer.singleShot(30000, check_timeout)
    result = application.exec()
    return 1 if failed else result
