import sqlite3
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from search.crawler import CrawlConfig, Crawler
from search.index import Index
from search.parser import parse_html
from search.queue import stats


class StabilizationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.db = Index(Path(self.temp.name) / 'index.sqlite3')
    def tearDown(self): self.temp.cleanup()

    def test_connection_context_closes_and_rolls_back_on_failure(self):
        with self.assertRaisesRegex(ValueError, 'forced'), self.db.connect() as connection:
            connection.execute("INSERT INTO seeds VALUES ('https://example.com/')")
            raise ValueError('forced')
        with self.assertRaises(sqlite3.ProgrammingError): connection.execute('SELECT 1')
        with self.db.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM seeds').fetchone()[0], 0)

    def test_search_reads_one_sqlite_snapshot_during_index_update(self):
        self.db.add(parse_html('https://example.test/one', '<main>alpha original</main>'))
        with self.db.connect() as db: db.execute('PRAGMA journal_mode=WAL')
        writer_index = Index(self.db.path)
        original_connect = self.db.connect; written = []; threads = []
        def connect_with_interleaving():
            db = original_connect()
            def trace(statement):
                if statement.startswith('SELECT p.*') and not threads:
                    def update():
                        try:
                            writer_index.add(parse_html('https://example.test/two', '<main>alpha new content</main>'))
                            written.append('ok')
                        except Exception as exc: written.append(str(exc))  # noqa: BLE001 - surface worker failure
                    thread = threading.Thread(target=update); threads.append(thread); thread.start(); thread.join(5)
            db.set_trace_callback(trace)
            return db
        with patch.object(self.db, 'connect', side_effect=connect_with_interleaving):
            results, count = self.db.search('alpha')
        self.assertEqual(written, ['ok']); self.assertEqual(count, 1)
        self.assertEqual(results[0]['url'], 'https://example.test/one')
        self.assertEqual(self.db.search('alpha')[1], 2)

    def test_malformed_link_does_not_discard_valid_document(self):
        doc = parse_html('https://example.test/', '<link rel="canonical" href="http://[bad"><main>safe text</main><a href="http://[bad">broken</a><a href="/ok">ok</a>')
        self.assertEqual(doc.url, 'https://example.test/')
        self.assertIn('safe text', doc.text)
        self.assertEqual(doc.links, ['https://example.test/ok'])

    def test_excessive_robots_delay_does_not_poison_origin_schedule(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                self.send_response(200); self.end_headers()
                self.wfile.write(b'User-agent: *\nCrawl-delay: 1e300')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/'
            Crawler(self.db, [url], CrawlConfig(max_pages=1, max_per_origin=1, delay=.1, retries=0)).run()
            self.assertEqual(stats(self.db)['failed'], 1)
            with self.db.connect() as db:
                next_allowed = db.execute('SELECT next_allowed FROM origin_schedule').fetchone()[0]
            self.assertLess(next_allowed, time.time() + 5)
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_robots_failure_keeps_index_and_marks_task_failed(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                self.send_response(503 if self.path == '/robots.txt' else 200)
                self.end_headers()
        server = ThreadingHTTPServer(('127.0.0.1',0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/'
            self.db.add(parse_html(url, '<main>preserved indexed record</main>'))
            config = CrawlConfig(max_pages=1, max_per_origin=1, delay=.1, retries=0)
            self.assertEqual(Crawler(self.db, [url], config).run(), 0)
            self.assertEqual(self.db.search('preserved')[1], 1)
            self.assertEqual(stats(self.db)['failed'], 1)
            with self.db.connect() as db:
                self.assertEqual(db.execute('SELECT status FROM crawl_status WHERE url=?', (url,)).fetchone()[0], 'error')
        finally:
            server.shutdown(); server.server_close(); thread.join()


if __name__ == '__main__': unittest.main()
