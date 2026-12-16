"""Enforce the STA GUI-thread contract at the Python/native boundary."""
from PySide6.QtCore import QCoreApplication, QThread


def require_gui_thread():
    app = QCoreApplication.instance()
    if app is None or QThread.currentThread() != app.thread():
        raise RuntimeError("WebView2 must be used on the Qt application GUI thread.")
