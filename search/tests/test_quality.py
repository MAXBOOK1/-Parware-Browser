"""Security, corpus evaluation and deterministic ranking regression tests."""
import json
import logging
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from search.api import create_app
from search.crawler import CrawlConfig, Crawler
from search.evaluation import evaluate
from search.index import Index
from search.parser import parse_html
from search.queue import Frontier, crawl_lock, stats
from search.text import tokens
from search.urls import normalize_url


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.index = Index(Path(self.tmp.name) / 'index.db')
    def tearDown(self): self.tmp.cleanup()

    def test_frontier_atomic_completion_and_signature(self):
        config = CrawlConfig(max_pages=2,max_per_origin=2,delay=.1)
        with crawl_lock(self.index.path):
            queue = Frontier(self.index, ['https://example.com/'], config)
            self.assertEqual(stats(self.index)['pending'], 1)
            self.assertEqual(queue.claim(set())[0], 'https://example.com/')
            with self.index.connect() as db:
                db.execute("CREATE TRIGGER fail_enqueue BEFORE INSERT ON crawl_queue BEGIN SELECT RAISE(ABORT,'injected'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                queue.complete('https://example.com/', [('https://example.com/next',1,0)])
            self.assertEqual(stats(self.index)['processing'], 1)
            with self.index.connect() as db: db.execute('DROP TRIGGER fail_enqueue')
            queue.complete('https://example.com/', [('https://example.com/next',1,0),('https://example.com/next',1,0)])
            with self.assertRaises(RuntimeError): queue.complete('https://example.com/')
            self.assertEqual(stats(self.index), {'pending':1,'processing':0,'done':1,'failed':0})
            self.assertEqual(queue.claim(set())[0], 'https://example.com/next')
            queue.release('https://example.com/next')
            with self.assertRaises(ValueError): Frontier(self.index, ['https://another.example/'], config)
            with self.assertRaises(ValueError): Frontier(self.index, ['https://example.com/'], CrawlConfig(max_pages=2,max_per_origin=2,delay=.2))
            queue.claim(set()); queue.complete('https://example.com/next', failed=True)
            self.assertEqual(stats(self.index)['failed'], 1)

    def test_queries_unicode_empty_repeated_and_deterministic(self):
        self.index.add(parse_html('https://example.com/a', '<title>Alpha telescope</title><main>محرك telescope البحث</main>'))
        self.index.add(parse_html('https://example.com/b', '<title>Beta telescope</title><main>محرك telescope البحث different</main>'))
        self.assertEqual(tokens('مُحَ\u200dرِّك أَبْحَاث NASA’s'), ['محرك','ابحاث','nasa'])
        for query in ('', '؟! …', 'the and', '\u200d\ufeff'):
            self.assertEqual(self.index.search(query), ([], 0))
        a = self.index.search('محرك telescope')[0]
        self.assertEqual(a, self.index.search('telescope محرك محرك')[0])
        self.assertGreater(len(a), 0)
        self.assertEqual(self.index.search('𝚝𝚎𝚕𝚎𝚜𝚌𝚘𝚙𝚎')[1], 2)

    def test_malformed_urls_auth_responses_and_disabled_admin(self):
        for url in ('http://good.test\\@bad.test/', 'https://evil%2etest/', 'http://a..b/', 'http://host:99999/', 'http://host/\nX'):
            self.assertIsNone(normalize_url(url), url)
        secret = 'a-very-long-secret-for-test'
        client = TestClient(create_app(self.index.path, admin_token=secret))
        captured = []
        class Capture(logging.Handler):
            def emit(self, record): captured.append(record.getMessage())
        handler = Capture(); logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)
        for headers in ({}, {'X-Parware-Admin-Token':'incorrect'}):
            response = client.get('/api/admin/status', headers=headers)
            self.assertEqual(response.status_code,401); self.assertNotIn(secret, response.text)
        response = client.get('/api/admin/status', headers={'X-Parware-Admin-Token':secret})
        self.assertEqual(response.status_code,200); self.assertNotIn(secret, response.text)
        self.assertNotIn(secret, ' '.join(captured))
        disabled = TestClient(create_app(self.index.path, admin_token=''))
        self.assertEqual(disabled.get('/api/admin/status',headers={'X-Parware-Admin-Token':secret}).status_code,503)
        self.assertEqual(client.get('/api/search', params={'q':'test','ranker':'bad'}).status_code,422)

    def test_scope_robots_redirect_and_duplicate_canonical(self):
        internal_hits, external_hits = [], []
        class External(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                external_hits.append(self.path); self.send_response(200); self.end_headers()
        external = ThreadingHTTPServer(('127.0.0.1', 0), External)
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                internal_hits.append(self.path)
                if self.path == '/robots.txt':
                    self.send_response(200); self.end_headers(); self.wfile.write(b'User-agent: *\nDisallow: /private'); return
                if self.path == '/redirect':
                    self.send_response(302); self.send_header('Location', f'http://127.0.0.1:{external.server_port}/unsafe'); self.end_headers(); return
                self.send_response(200); self.send_header('Content-Type','text/html'); self.end_headers()
                if self.path == '/':
                    self.wfile.write(b'<main>public collection</main><a href="/one">1</a><a href="/two">2</a><a href="/redirect">r</a><a href="/private">p</a>')
                elif self.path in ('/one', '/two'):
                    self.wfile.write(b'<link rel="canonical" href="/target"><main>alias content</main>')
                else: self.wfile.write(b'<main>unique target content</main>')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threads = [threading.Thread(target=x.serve_forever,daemon=True) for x in (external,server)]
        for thread in threads: thread.start()
        try:
            seed = f'http://127.0.0.1:{server.server_port}/'
            Crawler(self.index, [seed], CrawlConfig(max_pages=10,max_per_origin=10,delay=.1,retries=0)).run()
            self.assertNotIn('/private', internal_hits); self.assertEqual(external_hits, [])
            self.assertEqual(internal_hits.count('/target'),1)
            self.assertEqual(self.index.search('unique target')[1],1)
            self.assertEqual(stats(self.index)['failed'],1)
        finally:
            for item in (server,external): item.shutdown(); item.server_close()
            for thread in threads: thread.join()

    def test_evaluation_corpus_and_metrics(self):
        count, rows = evaluate()
        self.assertEqual(count,12); self.assertEqual(len(rows),22)
        before = sum(r['tfidf_before']['ndcg'] for r in rows) / len(rows)
        after = sum(r['tfidf']['ndcg'] for r in rows) / len(rows)
        self.assertGreater(after, before)
        for ranker in ('bm25','tfidf'):
            self.assertAlmostEqual(sum(r[ranker]['p5'] for r in rows)/len(rows), 0.2636363636)
            self.assertGreater(sum(r[ranker]['rr'] for r in rows), 0)
            for row in rows:
                if not row['relevant']: self.assertEqual(row[ranker]['results'], [])

    @unittest.skipUnless(shutil.which('node'), 'Node.js required for JavaScript DOM safety test')
    def test_highlighting_uses_text_nodes_not_html(self):
        script = Path('search/static/app.js').read_text(encoding='utf-8')
        code = script[script.index('function highlight('):]
        js = '''const document={createTextNode:t=>({kind:'text',text:t}),createElement:t=>({kind:t,textContent:''})};
const root={children:[],append(x){this.children.push(x)}};\n''' + code + '''
highlight(root,'<img src=x> cats',[[0,3],[12,16]]);
console.log(JSON.stringify(root.children));'''
        result = subprocess.run(['node','-e',js], text=True, capture_output=True, check=True, timeout=5)
        children = json.loads(result.stdout)
        self.assertEqual(''.join(c.get('text',c.get('textContent','')) for c in children), '<img src=x> cats')
        self.assertEqual({c['kind'] for c in children}, {'text','mark'})


if __name__ == '__main__': unittest.main()
