"""Exercise the cleanup fallback with real QtCore QObjects, not WebEngine."""

import os
import subprocess
import sys
import unittest
from pathlib import Path


class QtCoreCleanupTests(unittest.TestCase):
    def test_deferred_window_failure_uses_real_qobject_ownership(self):
        # Isolate QCoreApplication so it cannot prevent the GUI tests from
        # creating a QApplication in the main test process.
        script = r'''
import importlib.util, sys, types
from unittest.mock import patch
import shiboken6
from PySide6.QtCore import QCoreApplication, QObject, QEvent

widgets = types.ModuleType("PySide6.QtWidgets")
widgets.QApplication = QCoreApplication
widgets.QMainWindow = type("QMainWindow", (), {})
widgets.QMessageBox = type("QMessageBox", (), {})
engine = types.ModuleType("PySide6.QtWebEngineCore")
engine.QWebEnginePage = type("QWebEnginePage", (), {})
engine.QWebEngineProfile = type("QWebEngineProfile", (), {})
web = types.ModuleType("PySide6.QtWebEngineWidgets")
web.QWebEngineView = type("QWebEngineView", (), {})
modules = {"PySide6.QtWidgets": widgets, "PySide6.QtWebEngineCore": engine,
           "PySide6.QtWebEngineWidgets": web}
with patch.dict(sys.modules, modules):
    spec = importlib.util.spec_from_file_location("cleanup_under_test", sys.argv[1])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

app = module.LifecycleApplication([])

class View(QObject):
    def stop(self):
        pass
class Window(QObject):
    def close(self):
        pass

window = Window()
window.profile = QObject(app)
window.view = View(window)
window.web_page = QObject(window.view)
page, view, profile = window.web_page, window.view, window.profile
assert page.parent() is view
# A manually delivered event can run at loopLevel zero: notify-depth must
# still block cleanup while the handler is executing.
blocked = []
class Receiver(QObject):
    def event(self, event):
        if event.type() == QEvent.Type.User:
            try:
                module._check_cleanup_context(window)
            except RuntimeError as exc:
                blocked.append(str(exc))
            return True
        return super().event(event)
receiver = Receiver()
QCoreApplication.postEvent(receiver, QEvent(QEvent.Type.User))
QCoreApplication.sendPostedEvents(receiver, QEvent.Type.User)
assert blocked and "no active event delivery" in blocked[0], blocked
observed = []
for name, obj in (("window", window), ("view", view), ("page", page), ("profile", profile)):
    obj.destroyed.connect(lambda *args, name=name: observed.append(name))
flush = module._flush_deferred_deletes
calls = []
def suppress_first_flush(obj):
    calls.append(obj)
    if len(calls) > 1:
        flush(obj)
with patch.object(module._LOG, "warning") as warning:
    with patch.object(module, "_flush_deferred_deletes", side_effect=suppress_first_flush):
        module.dispose_window(window)
assert len(calls) == 2
assert warning.called
assert not any(shiboken6.isValid(obj) for obj in (window, view, page, profile))
assert set(observed) == {"window", "view", "page", "profile"}
assert observed.index("page") < observed.index("profile")
'''
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        app_path = Path(__file__).resolve().parents[1] / "src" / "parware" / "app.py"
        result = subprocess.run([sys.executable, "-c", script, str(app_path)],
                                capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(result.returncode, 0, result.stdout + "\n" + result.stderr)
