import json
import unittest
from parware.media import media_script, parse_media_result


class MediaTests(unittest.TestCase):
    def data(self):
        return dict(status="ok", href="https://example.test/", clock=1234, title="Song", paused=False,
                    position=3.5, duration=100, volume=0.5, muted=False, source="https://example.test/media")

    def test_snapshot_validates_untrusted_data(self):
        data = self.data()
        state = parse_media_result(json.dumps(data), data["href"])
        self.assertEqual((state.title, state.position, state.duration, state.volume), ("Song", 3.5, 100, .5))
        for key, value in (("volume", 2), ("paused", 1), ("muted", None), ("clock", float("nan")), ("position", -1), ("title", "x" * 257), ("href", "https://other.test/")):
            bad = self.data(); bad[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                parse_media_result(json.dumps(bad), data["href"])
        with self.assertRaisesRegex(ValueError, "Multiple"):
            parse_media_result('{"status":"multiple"}', data["href"])
        with self.assertRaises(ValueError): parse_media_result("x" * 8193, data["href"])
        with self.assertRaises(ValueError): parse_media_result('{"status": []}', data["href"])
        data["source"] = "x" * 2049
        with self.assertRaises(ValueError): parse_media_result(json.dumps(data), data["href"])

    def test_script_is_allowlisted_and_guards_document(self):
        url = 'https://example.test/";evil()//'
        script = media_script("pause", url, 10, "https://example.test/media")
        self.assertIn(json.dumps(url), script)
        self.assertIn("performance.timeOrigin !== stamp", script)
        self.assertIn("items.length !== 1", script)
        with self.assertRaises(ValueError): media_script("injected", url, 10)
        with self.assertRaises(ValueError): media_script("play", url, None)
        with self.assertRaises(ValueError): media_script("pause", url, float("inf"))
