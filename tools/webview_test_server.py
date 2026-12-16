#!/usr/bin/env python3
"""Loopback-only manual WebView2 test fixture, never a browser backend."""
import io
import math
import struct
import wave

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

DOWNLOAD = b"Parware WebView2 integration test download.\n"


def make_test_audio():
    """A short, locally generated, unprotected PCM tone for manual playback."""
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, 8000, 8000, "NONE", "not compressed"))
        audio.writeframes(b"".join(struct.pack("<h", int(4000 * math.sin(2 * math.pi * 440 * i / 8000))) for i in range(8000)))
    return output.getvalue()


AUDIO = make_test_audio()
PAGE = b'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Parware WebView2 test fixture</title>
<h1>Local WebView2 integration fixture</h1><p>Use this page only for manual testing on this machine.</p>
<p><a href="/download">Download a test file</a> | <a href="/set-cookie">Set test cookie</a> |
<a href="/check-cookie">Check test cookie</a> | <a href="/">Home</a></p>
<p>Local unprotected test tone (one second): <audio controls preload="none" src="/tone.wav"></audio></p>
<button id="geo">Request geolocation</button><button id="media">Request camera and microphone</button>
<button id="notify">Request notifications</button><pre id="status" aria-live="polite"></pre>
<script>
const resultDisplay = document.querySelector('#status');
function result(text) { resultDisplay.textContent = text; }
document.querySelector('#geo').onclick = () => navigator.geolocation.getCurrentPosition(
  () => result('Geolocation granted'), e => result('Geolocation: ' + e.message));
document.querySelector('#media').onclick = async () => {
  try { const stream = await navigator.mediaDevices.getUserMedia({video:true,audio:true});
    stream.getTracks().forEach(track => track.stop()); result('Media granted; tracks stopped'); }
  catch (e) { result('Media: ' + e.name); }
};
document.querySelector('#notify').onclick = async () => {
  try { result('Notifications: ' + await Notification.requestPermission()); }
  catch (e) { result('Notifications: ' + e.name); }
};
</script></html>'''


class Handler(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        # Do not log URLs, query strings, request headers, or cookies.
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        headers = {}
        if path == "/":
            body, content_type = PAGE, "text/html; charset=utf-8"
        elif path == "/tone.wav":
            body, content_type = AUDIO, "audio/wav"
        elif path == "/download":
            body, content_type = DOWNLOAD, "application/octet-stream"
            headers["Content-Disposition"] = 'attachment; filename="parware-test.txt"'
        elif path == "/set-cookie":
            body, content_type = b"Test cookie set.\n", "text/plain; charset=utf-8"
            headers["Set-Cookie"] = "parware_fixture=present; Path=/; HttpOnly; SameSite=Lax"
        elif path == "/check-cookie":
            cookies = self.headers.get("Cookie", "").split(";")
            present = any(part.strip() == "parware_fixture=present" for part in cookies)
            body, content_type = (b"Test cookie present.\n" if present else b"Test cookie absent.\n"), "text/plain; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in headers.items(): self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    print("Manual test fixture: http://127.0.0.1:8765/ (Ctrl+C to stop)", flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == "__main__":
    main()
