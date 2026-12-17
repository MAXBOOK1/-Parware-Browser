"""Exercise a real visible WebEngine page on the target operating system."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


@unittest.skipUnless(sys.platform == "win32", "Requires an interactive Windows desktop")
class WebEngineSmokeTests(unittest.TestCase):
    def test_webengine_wheel_resources_present(self):
        import PySide6
        root = Path(PySide6.__file__).resolve().parent
        for relative in ("QtWebEngineProcess.exe", "resources/qtwebengine_resources.pak",
                         "resources/qtwebengine_resources_100p.pak",
                         "resources/qtwebengine_resources_200p.pak",
                         "resources/icudtl.dat", "translations/qtwebengine_locales/en-US.pak"):
            with self.subTest(resource=relative):
                self.assertTrue((root / relative).is_file(), f"Missing: {root / relative}")

    def test_local_fixture_loads_and_renders(self):
        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtWidgets import QApplication
        from parware.app import SmokeWindow

        app = QApplication.instance() or QApplication([])
        window = SmokeWindow()
        loop = QEventLoop()
        result = {"loaded": None, "text": None}
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)

        def loaded(ok):
            result["loaded"] = ok
            if not ok:
                loop.quit()
            else:
                window.view.page().runJavaScript(
                    "document.querySelector('#probe').textContent", got_text)

        def got_text(value):
            result["text"] = value
            loop.quit()

        try:
            window.view.loadFinished.connect(loaded)
            window.show()
            window.load_fixture()
            timer.start(30000)
            loop.exec()
            self.assertTrue(result["loaded"], "Local WebEngine page failed or timed out")
            self.assertEqual(window.view.title(), "Parware WebEngine Smoke Test")
            self.assertEqual(result["text"], "Local test page rendered successfully.")
            self.assertTrue(window.isVisible())
            # Confirm a WebEngine process belongs to this application process tree.
            command = ("$p=Get-CimInstance Win32_Process; "
                       "$ids=@(" + str(os.getpid()) + "); "
                       "do { $old=$ids.Count; "
                       "$ids+=@($p | Where-Object { $ids -contains $_.ParentProcessId } | "
                       "ForEach-Object { $_.ProcessId } | Where-Object { $ids -notcontains $_ }); "
                       "} while ($ids.Count -gt $old); "
                       "$p | Where-Object { $ids -contains $_.ProcessId -and "
                       "$_.Name -eq 'QtWebEngineProcess.exe' } | Select-Object -ExpandProperty ProcessId")
            processes = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                                       capture_output=True, text=True, timeout=15, check=True)
            self.assertTrue(processes.stdout.strip(), "No WebEngine subprocess observed")
        finally:
            timer.stop()
            window.close()
            window.deleteLater()
            app.processEvents()
