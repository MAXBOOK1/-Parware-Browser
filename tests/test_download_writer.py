"""Exercise the real QtCore worker queue; no WebView2 is simulated here."""
import importlib.util
import os
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 unavailable")
class DownloadWriterTests(unittest.TestCase):
    def test_order_retry_shutdown_and_recovery(self):
        script = r'''
import tempfile
import time
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from parware.download_jobs import DownloadWriter
from parware.downloads import Download, DownloadStore

app = QCoreApplication([])
def wait(predicate):
    deadline = time.monotonic() + 10
    while not predicate() and time.monotonic() < deadline:
        app.processEvents(); time.sleep(.005)
    assert predicate(), 'timed out'

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    existing_path = root / 'downloads.sqlite3'
    existing = DownloadStore(existing_path)
    existing.add(Download('legacy', 'https://example.com/old', 'C:/old', 'completed', 5, 5))
    writer = DownloadWriter(root)  # Directory is not a SQLite database.
    errors, drains = [], []
    writer.error.connect(errors.append); writer.drained.connect(lambda: drains.append(True))
    item = Download('one', 'https://example.com/a', 'C:/a', 'downloading', 4, 10)
    writer.submit('load'); writer.submit('save', (item,))
    writer.seal()
    wait(lambda: bool(errors))
    assert len(writer.queue) == 2 and not drains
    assert writer.failure and writer.active is None
    try: writer.submit('clear')
    except RuntimeError: pass
    else: raise AssertionError('sealed writer accepted work')
    writer.path = existing_path
    writer.retry()
    wait(lambda: bool(drains))
    assert not writer.queue and writer.active is None and not writer.failure
    store = DownloadStore(writer.path)
    states = {row.id: row.status for row in store.history()}
    assert states == {'one': 'downloading', 'legacy': 'unknown'}, states
    assert store.mark_active_unknown() == 1
    assert all(row.status == 'unknown' for row in store.history())
    writer.pool.waitForDone()
'''
        env = dict(os.environ)
        result = subprocess.run([sys.executable, '-c', script], text=True, capture_output=True, env=env, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
