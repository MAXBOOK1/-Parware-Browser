"""Tests HTTP fixture behavior, not WebView2 or its events."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import threading
import unittest

from tools.webview_test_server import AUDIO, DOWNLOAD, Handler


class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()

    def request(self, path, headers=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            connection.request("GET", path, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_download_is_real_attachment(self):
        status, headers, body = self.request("/download")
        self.assertEqual(status, 200)
        self.assertEqual(body, DOWNLOAD)
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertEqual(int(headers["Content-Length"]), len(body))

    def test_cookie_fixture_does_not_echo_cookie(self):
        _, headers, _ = self.request("/set-cookie")
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn(b"absent", self.request("/check-cookie")[2])
        status, _, body = self.request("/check-cookie", {"Cookie": "secret=x; parware_fixture=present"})
        self.assertEqual(status, 200)
        self.assertIn(b"present", body)
        self.assertNotIn(b"secret", body)

    def test_audio_fixture_is_a_real_wave_file(self):
        import io
        import wave
        status, headers, body = self.request("/tone.wav")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "audio/wav")
        self.assertEqual(body, AUDIO)
        with wave.open(io.BytesIO(body), "rb") as audio:
            self.assertEqual((audio.getnchannels(), audio.getframerate(), audio.getnframes()), (1, 8000, 8000))

    def test_home_and_missing_path(self):
        status, _, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn(b"getUserMedia", body)
        self.assertEqual(self.request("/does-not-exist")[0], 404)
