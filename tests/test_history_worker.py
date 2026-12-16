"""Exercise history worker ordering and GUI-thread delivery without Qt Widgets."""
import importlib.util
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 Essentials not installed")
class HistoryWorkerTests(unittest.TestCase):
    def test_worker_order_and_queued_signal_delivery(self):
        code = r'''
import tempfile
from pathlib import Path
from PySide6.QtCore import QCoreApplication, QObject, QThread, QThreadPool, QTimer, Slot
from parware.storage import Store
from parware.history_worker import HistoryJob
app = QCoreApplication([])
results = []
class Receiver(QObject):
    @Slot(object, object, str)
    def done(self, token, rows, error):
        assert QThread.currentThread() == app.thread()
        results.append((len(rows) if rows is not None else -1, error))
        if len(results) == 2: app.quit()
receiver = Receiver()
with tempfile.TemporaryDirectory() as directory:
    store = Store(Path(directory) / 'data.sqlite3')
    store.add_history('One', 'https://example.org/')
    pool = QThreadPool(); pool.setMaxThreadCount(1)
    first = HistoryJob(store, 'list'); second = HistoryJob(store, 'clear', None)
    for job in (first, second):
        job.signals.completed.connect(receiver.done)
        pool.start(job)
    QTimer.singleShot(5000, app.quit)
    app.exec()
    pool.waitForDone()
    assert results == [(1, ''), (0, '')], results
    assert store.history() == []
'''
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
