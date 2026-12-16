import logging
from pathlib import Path
import sys

from .platform_support import supports_native_bridge
from .engine.core import Engine


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if sys.platform != "win32":
        print("Parware requires Windows and Microsoft Edge WebView2.", file=sys.stderr)
        return 1
    if not supports_native_bridge():
        print("Parware requires an x64 Python process and x64 native bridge.", file=sys.stderr)
        return 1
    from PySide6.QtWidgets import QApplication
    from .window import BrowserWindow
    app = QApplication(sys.argv)
    app.setOrganizationName("Parware")
    app.setApplicationName("Parware")
    dll = Path(__file__).resolve().parent / "parware_webview2.dll"
    window = BrowserWindow(dll)
    engine = Engine()
    engine.own(window.shutdown)
    try:
        window.show()
        return app.exec()
    finally:
        # QApplication can exit without a window close event (e.g. quit()).
        engine.shutdown()


if __name__ == "__main__":
    sys.exit(main())
