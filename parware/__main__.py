import logging
from pathlib import Path
import sys


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if sys.platform != "win32":
        print("Parware requires Windows and Microsoft Edge WebView2.", file=sys.stderr)
        return 1
    from PySide6.QtWidgets import QApplication
    from .window import BrowserWindow
    app = QApplication(sys.argv)
    app.setOrganizationName("Parware")
    app.setApplicationName("Parware")
    dll = Path(__file__).resolve().parent / "parware_webview2.dll"
    window = BrowserWindow(dll)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
