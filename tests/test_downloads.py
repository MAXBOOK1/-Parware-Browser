import sqlite3
import tempfile
import unittest
from pathlib import Path
from parware.downloads import Download, DownloadStore


class DownloadStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = DownloadStore(Path(self.temp.name) / 'downloads.sqlite3')

    def tearDown(self):
        self.temp.cleanup()

    def item(self, ident='1', **kwargs):
        values = dict(id=ident, source_url='https://example.com/file', path='C:/Downloads/file.txt', status='downloading')
        values.update(kwargs)
        return Download(**values)

    def test_round_trip_transitions_and_restart(self):
        self.store.add(self.item())
        paused = self.store.update('1', status='paused', received_bytes=40, total_bytes=100)
        self.assertEqual(paused.percent, 40)
        self.store.update('1', status='downloading', received_bytes=60, total_bytes=100)
        reopened = DownloadStore(self.store.path)
        self.assertEqual(reopened.mark_active_unknown(), 1)
        self.assertEqual(reopened.history()[0].status, 'unknown')
        self.store.update('1', status='completed', received_bytes=100, total_bytes=100)
        with self.assertRaises(ValueError):
            self.store.update('1', status='downloading', received_bytes=100, total_bytes=100)
        self.assertEqual(self.store.history()[0].status, 'completed')

    def test_recovery_keeps_completed_and_does_not_promote_interrupted(self):
        self.store.add(self.item('active'))
        self.store.add(self.item('done', status='completed', received_bytes=10, total_bytes=10))
        self.store.add(self.item('interrupted', status='unknown', received_bytes=3, total_bytes=10))
        reopened = DownloadStore(self.store.path)
        self.assertEqual(reopened.mark_active_unknown(), 1)
        states = {item.id: item.status for item in reopened.history()}
        self.assertEqual(states, {'active': 'unknown', 'done': 'completed', 'interrupted': 'unknown'})

    def test_startup_recovery_preserves_but_downgrades_unverified_legacy_completion(self):
        self.store.add(self.item('active'))
        self.store.add(self.item('done', status='completed', received_bytes=10, total_bytes=10))
        self.store.add(self.item('cancelled', status='cancelled'))
        self.assertEqual(self.store.recover_unverified_history(), (1, 1))
        items = {item.id: item for item in self.store.history()}
        self.assertEqual(items['active'].status, 'unknown')
        self.assertEqual(items['done'].status, 'unknown')
        self.assertIn('no recorded file verification', items['done'].error)
        self.assertEqual(items['cancelled'].status, 'cancelled')
        self.assertEqual(self.store.recover_unverified_history(), (0, 0))

    def test_save_many_is_atomic_and_preserves_terminal_states(self):
        self.store.add(self.item('finished', status='completed', received_bytes=10, total_bytes=10))
        with self.assertRaises(ValueError):
            self.store.save_many([self.item('new'), self.item('finished', status='downloading')])
        self.assertEqual([(item.id, item.status) for item in self.store.history()], [('finished', 'completed')])
        self.store.save_many([self.item('new'), self.item('other', status='paused')])
        recovered = {item.id: item.status for item in DownloadStore(self.store.path).history()}
        self.assertEqual(recovered, {'finished': 'completed', 'new': 'downloading', 'other': 'paused'})

    def test_batch_failure_does_not_partially_change_existing_rows(self):
        self.store.add(self.item('first'))
        self.store.add(self.item('second'))
        good = self.item('first', status='paused', received_bytes=4)
        invalid = self.item('second', status='paused', received_bytes=-1)
        with self.assertRaises(ValueError): self.store.save_many([good, invalid])
        states = {item.id: (item.status, item.received_bytes) for item in self.store.history()}
        self.assertEqual(states, {'first': ('downloading', 0), 'second': ('downloading', 0)})

    def test_updated_result_path_is_persisted(self):
        self.store.add(self.item())
        self.store.update('1', status='downloading', received_bytes=1, total_bytes=10,
                          path='C:/Downloads/renamed.txt', source_url='https://example.com/redirect')
        record = self.store.history()[0]
        self.assertEqual(record.path, 'C:/Downloads/renamed.txt')
        self.assertEqual(record.source_url, 'https://example.com/redirect')

    def test_distinct_ids_allow_duplicate_filenames_without_touching_files(self):
        path = Path(self.temp.name) / 'file.txt'
        path.write_text('keep', encoding='utf-8')
        self.store.add(self.item(path=str(path)))
        self.store.add(self.item('2', path=str(path)))
        self.assertEqual(len(self.store.history()), 2)
        self.assertFalse(self.store.remove('1'))
        self.store.update('1', status='cancelled', received_bytes=0, total_bytes=None)
        self.assertTrue(self.store.remove('1'))
        self.assertEqual(path.read_text(encoding='utf-8'), 'keep')

    def test_failure_unknown_sizes_and_clear_active_protection(self):
        self.store.add(self.item())
        self.store.add(self.item('2'))
        result = self.store.update('2', status='failed', received_bytes=50, total_bytes=None, error='network')
        self.assertIsNone(result.percent)
        self.assertEqual(self.store.clear_history(), 1)
        self.assertEqual([item.id for item in self.store.history()], ['1'])
        self.assertEqual(self.item(total_bytes=0).percent, None)
        self.assertEqual(self.item(received_bytes=200, total_bytes=100).percent, 100)

    def test_rejects_bad_records_and_does_not_partially_update(self):
        for item in (self.item(source_url='file:///private'), self.item(source_url='https://user:password@example.com/'),
                     self.item(path=''), self.item(status='imaginary'), self.item(received_bytes=True),
                     self.item(total_bytes=-1), self.item(id='x\0y')):
            with self.subTest(item=item), self.assertRaises(ValueError): self.store.add(item)
        self.store.add(self.item())
        with self.assertRaises(ValueError):
            self.store.update('1', status='completed', received_bytes=-1, total_bytes=5)
        self.assertEqual(self.store.history()[0].status, 'downloading')
        with self.assertRaises(KeyError):
            self.store.update('missing', status='failed', received_bytes=0, total_bytes=None)
        with self.assertRaises(sqlite3.IntegrityError): self.store.add(self.item())
        with self.assertRaises(ValueError): self.store.history(True)


if __name__ == '__main__': unittest.main()
