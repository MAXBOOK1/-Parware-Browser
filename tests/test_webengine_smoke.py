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
        from parware.app import LifecycleApplication, SmokeWindow, dispose_window

        app = QApplication.instance() or LifecycleApplication([])
        window = SmokeWindow()
        loop = QEventLoop()
        result = {"loaded": None, "text": None}
        destroyed = []
        window.web_page.destroyed.connect(lambda: destroyed.append("page"))
        window.view.destroyed.connect(lambda: destroyed.append("view"))
        window.destroyed.connect(lambda: destroyed.append("window"))
        window.profile.destroyed.connect(lambda: destroyed.append("profile"))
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
            self.assertIs(window.web_page.parent(), window.view)
            self.assertIs(window.profile.parent(), app)
            self.assertIs(window.view.page(), window.web_page)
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
            dispose_window(window)
        self.assertCountEqual(destroyed, ["page", "view", "window", "profile"],
                              "Expected all WebEngine objects to be destroyed")
        self.assertLess(destroyed.index("page"), destroyed.index("profile"),
                        "Profile was destroyed before its page")

    def test_webengine_cleanup_fallback_when_deferred_window_delete_is_skipped(self):
        """Exercise the failure fallback with real WebEngine QObject ownership."""
        from unittest.mock import patch
        import shiboken6
        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtWidgets import QApplication
        import parware.app as browser

        app = QApplication.instance() or browser.LifecycleApplication([])
        window = browser.SmokeWindow()
        view, page, profile = window.view, window.web_page, window.profile
        destroyed = []
        for name, obj in (("window", window), ("view", view), ("page", page), ("profile", profile)):
            obj.destroyed.connect(lambda *args, name=name: destroyed.append(name))
        loop = QEventLoop()
        loaded = []
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        def on_loaded(ok):
            loaded.append(ok)
            loop.quit()
        view.loadFinished.connect(on_loaded)
        try:
            window.show()
            window.load_fixture()
            timer.start(30000)
            loop.exec()
            self.assertEqual(loaded, [True], "Local fixture failed or timed out")
        finally:
            timer.stop()
            flush = browser._flush_deferred_deletes
            calls = []
            def skip_window_flush(obj):
                calls.append(obj)
                if len(calls) > 1:
                    flush(obj)
            with patch.object(browser._LOG, "warning") as warning:
                with patch.object(browser, "_flush_deferred_deletes", side_effect=skip_window_flush):
                    browser.dispose_window(window)
        self.assertEqual(len(calls), 2)
        warning.assert_called()
        self.assertFalse(any(shiboken6.isValid(obj) for obj in (window, view, page, profile)))
        self.assertCountEqual(destroyed, ["window", "view", "page", "profile"])
        self.assertLess(destroyed.index("page"), destroyed.index("profile"))

    def test_application_shutdown_releases_webengine_processes(self):
        self._check_application_shutdown(force_fallback=False)

    def test_fallback_shutdown_releases_webengine_processes(self):
        self._check_application_shutdown(force_fallback=True)

    def _check_application_shutdown(self, force_fallback):
        """Exercise actual window and process shutdown in an isolated worker."""
        import time

        worker = r'''
import os, subprocess, sys, traceback, types
sys.path.insert(0, sys.argv[1])
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import parware.app as app

# Replace only this worker's application dialog with a non-modal diagnostic.
# Qt warnings remain untouched and are captured by the parent process.
def report_dialog(_parent, title, message):
    print("APP_ERROR: " + str(title) + ": " + str(message), file=sys.stderr, flush=True)

app.QMessageBox = types.SimpleNamespace(critical=report_dialog)
worker_failed = False
force_fallback = sys.argv[2] == "fallback"
destroyed = []
flush_calls = []
if force_fallback:
    real_flush = app._flush_deferred_deletes
    def skip_first_flush(obj):
        flush_calls.append(1)
        if len(flush_calls) > 1:
            real_flush(obj)
    app._flush_deferred_deletes = skip_first_flush
Original = app.SmokeWindow
class Window(Original):
    def __init__(self):
        super().__init__()
        for name, obj in (("window", self), ("view", self.view),
                          ("page", self.web_page), ("profile", self.profile)):
            obj.destroyed.connect(lambda *args, name=name: destroyed.append(name))

    def load_fixture(self):
        def fail_worker(message):
            global worker_failed
            worker_failed = True
            print("WORKER_ERROR: " + message, file=sys.stderr, flush=True)
            QApplication.instance().exit(1)
            QTimer.singleShot(0, self.close)

        def loaded(ok):
            if not ok:
                print("LOAD_FAILED", flush=True)
                fail_worker("Local WebEngine page failed to load")
                return
            try:
                command = ("$ErrorActionPreference='Stop'; $p=Get-CimInstance Win32_Process; $ids=@(" + str(os.getpid()) + "); "
                           "do { $old=$ids.Count; $ids+=@($p | Where-Object { $ids -contains $_.ParentProcessId } | "
                           "ForEach-Object { $_.ProcessId } | Where-Object { $ids -notcontains $_ }); "
                           "} while ($ids.Count -gt $old); "
                           "$p | Where-Object { $ids -contains $_.ProcessId -and "
                           "$_.Name -eq 'QtWebEngineProcess.exe' } | Select-Object -ExpandProperty ProcessId")
                result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                                        capture_output=True, text=True, timeout=15, check=True)
                print("WEBENGINE_PIDS=" + ",".join(result.stdout.split()), flush=True)
            except Exception as exc:
                traceback.print_exc(file=sys.stderr)
                print("PowerShell stdout: " + repr(getattr(exc, "stdout", None)), file=sys.stderr, flush=True)
                print("PowerShell stderr: " + repr(getattr(exc, "stderr", None)), file=sys.stderr, flush=True)
                fail_worker("Could not query WebEngine subprocesses")
                return
            QTimer.singleShot(0, self.close)

        def watchdog():
            fail_worker("Timed out waiting for WebEngine load/shutdown")

        self.view.loadFinished.connect(loaded)
        QTimer.singleShot(40000, watchdog)
        super().load_fixture()
app.SmokeWindow = Window
result = app.run()
print("DESTROYED=" + ",".join(destroyed), flush=True)
if force_fallback:
    print("FLUSH_CALLS=" + str(len(flush_calls)), flush=True)
sys.exit(1 if worker_failed else result)
'''
        try:
            completed = subprocess.run([sys.executable, "-c", worker, str(ROOT / "src"),
                                        "fallback" if force_fallback else "normal"],
                                       capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired as exc:
            self.fail(f"WebEngine shutdown worker timed out after {exc.timeout}s; "
                      f"stdout={exc.stdout!r}; stderr={exc.stderr!r}")
        output = completed.stdout + "\n" + completed.stderr
        self.assertEqual(completed.returncode, 0, output)
        self.assertNotIn("LOAD_FAILED", output)
        self.assertNotIn("Release of profile requested but WebEnginePage still not deleted", output)
        destroyed_lines = [line for line in completed.stdout.splitlines() if line.startswith("DESTROYED=")]
        self.assertEqual(len(destroyed_lines), 1, output)
        destroyed = destroyed_lines[0].partition("=")[2].split(",")
        self.assertCountEqual(destroyed, ["window", "view", "page", "profile"], output)
        self.assertLess(destroyed.index("page"), destroyed.index("profile"), output)
        if force_fallback:
            self.assertIn("FLUSH_CALLS=2", completed.stdout, output)
            self.assertIn("Window deferred deletion did not complete; using synchronous fallback", output)
        lines = [line for line in completed.stdout.splitlines() if line.startswith("WEBENGINE_PIDS=")]
        self.assertEqual(len(lines), 1, output)
        pids = [int(pid) for pid in lines[0].partition("=")[2].split(",") if pid]
        self.assertTrue(pids, "No WebEngine subprocess observed: " + output)

        # A WebEngine process can exit shortly after its parent. Wait a bounded
        # period, and fail rather than silently ignoring a remaining PID.
        deadline = time.monotonic() + 15
        remaining = pids
        while remaining and time.monotonic() < deadline:
            pid_filter = " OR ".join(f"ProcessId = {pid}" for pid in remaining)
            command = ("$ErrorActionPreference='Stop'; try { "
                       f"$processes = @(Get-CimInstance -ClassName Win32_Process -Filter '{pid_filter}' -ErrorAction Stop); "
                       "$processes | Where-Object { $_.Name -eq 'QtWebEngineProcess.exe' } | "
                       "ForEach-Object { $_.ProcessId }; exit 0 "
                       "} catch { [Console]::Error.WriteLine($_.Exception.ToString()); exit 1 }")
            try:
                result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                                        capture_output=True, text=True,
                                        timeout=min(10, max(0.001, deadline - time.monotonic())))
            except subprocess.TimeoutExpired as exc:
                self.fail(f"WebEngine process query timed out; stdout={exc.stdout!r}; stderr={exc.stderr!r}")
            if result.returncode != 0:
                self.fail(f"WebEngine process query failed (exit {result.returncode}); "
                          f"stdout={result.stdout!r}; stderr={result.stderr!r}")
            try:
                remaining = [int(pid) for pid in result.stdout.split()]
            except ValueError:
                self.fail(f"WebEngine process query returned invalid PIDs: {result.stdout!r}; "
                          f"stderr={result.stderr!r}")
            if remaining:
                time.sleep(min(0.2, max(0, deadline - time.monotonic())))
        self.assertEqual(remaining, [], f"WebEngine subprocesses still running: {remaining}")
