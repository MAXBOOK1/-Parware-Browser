import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from parware.download_verify import inspect_destination


class DestinationObservationTests(unittest.TestCase):
    def test_present_matching_and_mismatching_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.bin'
            path.write_bytes(b'abc')
            self.assertEqual(inspect_destination(str(path), 3).outcome, 'size-match')
            mismatch = inspect_destination(str(path), 4)
            self.assertEqual((mismatch.outcome, mismatch.size), ('size-mismatch', 3))
            self.assertEqual(inspect_destination(str(path / 'missing'), 0).outcome, 'inaccessible')
            self.assertEqual(inspect_destination(str(Path(tmp) / 'missing'), 0).outcome, 'missing')
            self.assertEqual(inspect_destination(tmp, 0).outcome, 'not-regular-file')

    def test_untrusted_and_inaccessible_paths(self):
        self.assertEqual(inspect_destination('relative', 0).outcome, 'invalid-path')
        self.assertEqual(inspect_destination('//server/share', 0).outcome, 'unsupported-path')
        self.assertEqual(inspect_destination(os.path.abspath('x'), True).outcome, 'invalid-size')
        with patch('parware.download_verify.os.lstat', side_effect=PermissionError()):
            self.assertEqual(inspect_destination(os.path.abspath('x'), 0).outcome, 'inaccessible')

    @unittest.skipUnless(hasattr(os, 'symlink'), 'symlinks unavailable')
    def test_rejects_final_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root / 'target').write_bytes(b'abc')
            try: (root / 'link').symlink_to(root / 'target')
            except OSError: self.skipTest('symlink privilege unavailable')
            self.assertEqual(inspect_destination(str(root / 'link'), 3).outcome, 'not-regular-file')


class DestinationProbeTests(unittest.TestCase):
    def test_probe_reports_real_local_file_off_main_thread(self):
        import subprocess
        import sys
        script = r'''
import tempfile, time
from pathlib import Path
from PySide6.QtCore import QCoreApplication, QThreadPool
from parware.download_verify import DestinationProbe
app = QCoreApplication([])
with tempfile.TemporaryDirectory() as tmp:
    target = Path(tmp) / 'file'; target.write_bytes(b'abc')
    pool = QThreadPool(); pool.setMaxThreadCount(1)
    job = DestinationProbe('id', str(target), 3); seen = []
    job.signals.finished.connect(lambda source, result: seen.append((source.ident, result.outcome)))
    pool.start(job)
    end = time.monotonic() + 10
    while not seen and time.monotonic() < end:
        app.processEvents(); time.sleep(.005)
    assert seen == [('id', 'size-match')], seen
    pool.waitForDone()
'''
        result = subprocess.run([sys.executable, '-c', script], text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
