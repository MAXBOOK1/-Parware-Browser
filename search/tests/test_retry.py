import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from search.api import create_app


class RetryTests(unittest.TestCase):
    def test_failed_task_requeue_without_repeating_completed_task(self):
        hits = []; healthy = threading.Event()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                hits.append(self.path)
                if self.path == '/robots.txt': self.send_response(404); self.end_headers(); return
                if self.path == '/broken' and not healthy.is_set(): self.send_response(503); self.end_headers(); return
                self.send_response(200); self.send_header('Content-Type', 'text/html'); self.end_headers()
                self.wfile.write(b'<main>root content</main><a href="/broken">broken</a>' if self.path == '/' else b'<main>recovered detail</main>')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / 'test.sqlite3'; client = TestClient(create_app(path, admin_token='long-local-test-token'))
                headers = {'X-Parware-Admin-Token':'long-local-test-token'}
                seed = f'http://127.0.0.1:{server.server_port}/'
                self.assertEqual(client.post('/api/admin/queue/retry-failed').status_code, 401)
                self.assertNotIn('long-local-test-token', client.post('/api/admin/queue/retry-failed').text)
                client.post('/api/admin/seeds', headers=headers, json={'url':seed})
                opts = {'max_pages':5,'max_per_origin':5,'delay':.1,'retries':1}
                def run():
                    self.assertEqual(client.post('/api/admin/crawl/start',headers=headers,json=opts).status_code,202)
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        status = client.get('/api/admin/status',headers=headers).json()
                        if status['state'] not in ('running','stopping'): return status
                        time.sleep(.02)
                    self.fail('crawl timed out')
                first = run()
                self.assertEqual(first['queue']['failed'],1)
                self.assertEqual(hits.count('/broken'),2)  # one retry within the run
                healthy.set()
                self.assertEqual(client.post('/api/admin/queue/retry-failed',headers=headers).json()['requeued'],1)
                self.assertEqual(client.get('/api/admin/status',headers=headers).json()['queue']['pending'],1)
                second = run()
                self.assertEqual(second['queue']['failed'],0); self.assertEqual(second['queue']['done'],2)
                self.assertEqual(hits.count('/'),1); self.assertEqual(hits.count('/broken'),3)
                self.assertEqual(client.get('/api/search',params={'q':'recovered'}).json()['total'],1)
        finally:
            server.shutdown(); server.server_close(); thread.join()
