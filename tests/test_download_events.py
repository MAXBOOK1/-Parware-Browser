import unittest
from parware.download_events import parse_download_snapshot, observed_status, unverified_persisted_status


class DownloadEventsTests(unittest.TestCase):
    def test_valid_snapshot_unknown_total(self):
        snapshot = parse_download_snapshot(8, '0\n0\n42\n-1\n0\nhttps://example.com/file\nC:\\Downloads\\file.txt')
        self.assertEqual(snapshot.received, 42)
        self.assertIsNone(snapshot.total)
        self.assertFalse(snapshot.can_resume)

    def test_interruption_is_never_completion(self):
        for state, reason, expected in ((0, 0, "downloading"), (2, 0, "completed"),
                                        (1, 26, "cancelled"), (1, 28, "paused"),
                                        (1, 14, "unknown"), (1, 29, "unknown")):
            payload = f"{state}\n{reason}\n42\n100\n0\nhttps://example.com/file\nC:/file"
            self.assertEqual(observed_status(parse_download_snapshot(1, payload)), expected)

    def test_unverified_native_completion_is_not_persisted_as_completed(self):
        completed = parse_download_snapshot(1, "2\n0\n10\n10\n0\nhttps://example.com/file\nC:/file")
        self.assertEqual(observed_status(completed), "completed")
        self.assertEqual(unverified_persisted_status(completed), "unknown")
        paused = parse_download_snapshot(1, "1\n28\n5\n10\n1\nhttps://example.com/file\nC:/file")
        self.assertEqual(unverified_persisted_status(paused), "paused")

    def test_reject_malformed_data(self):
        valid = '1\n2\n42\n100\n1\nhttps://example.com/file\nC:\\file'
        for ident, payload in ((0, valid), (True, valid), (1, ''), (1, valid + '\nextra'),
                               (1, valid.replace('42', '-1')), (1, valid.replace('\n1\nhttps', '\n3\nhttps'))):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                parse_download_snapshot(ident, payload)
