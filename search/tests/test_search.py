import math
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from search.api import create_app
from search.crawler import CrawlConfig, Crawler
from search.index import Index, best_snippet, tfidf
from search.parser import parse_html
from search.robots import Robots
from search.text import tokens
from search.urls import normalize_url


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.db = Index(Path(self.tmp.name) / 'index.db')
    def tearDown(self): self.tmp.cleanup()

    def test_url_and_robots(self):
        self.assertEqual(normalize_url('HTTPS://Example.COM:443/a?q=1#x'), 'https://example.com/a?q=1')
        self.assertIsNone(normalize_url('https://u:p@example.com'))
        self.assertIsNone(normalize_url('javascript:alert(1)'))
        self.assertIsNone(normalize_url('http://example.com:0/'))
        r = Robots('User-agent: *\nDisallow: /private\nAllow: /private/public\nDisallow: /*.pdf$\nCrawl-delay: 2')
        self.assertFalse(r.can_fetch('https://x/private/a'))
        self.assertTrue(r.can_fetch('https://x/private/public'))
        self.assertFalse(r.can_fetch('https://x/test.pdf'))
        self.assertTrue(r.can_fetch('https://x/test.pdf?download=1'))
        self.assertEqual(r.delay, 2)
        self.assertFalse(Robots('User-agent: *\nDisallow: /café').can_fetch('https://x/caf%C3%A9'))
        self.assertFalse(Robots('User-agent: *\nDisallow: /%61').can_fetch('https://x/a'))
        specific = Robots('User-agent: *\nDisallow: /\nUser-agent: ParwareBot\nAllow: /')
        self.assertTrue(specific.can_fetch('https://x/a'))

    def test_parser_and_tokenization(self):
        doc = parse_html('https://example.com/a', '''<html lang="ar"><head><title>أهلاً بالعالم</title><meta name="description" content="وصف"><link rel="canonical" href="/canonical"></head><body><nav>ignore</nav><main><h1>عنوان</h1><p>مُحَرِّك البحث</p><a href="/x#top">x</a><a href="https://other.test/x">out</a></main></body></html>''')
        self.assertEqual(doc.url, 'https://example.com/canonical'); self.assertEqual(doc.language, 'ar')
        self.assertNotIn('ignore', doc.text); self.assertEqual(len(doc.links), 2)
        self.assertEqual(doc.internal_links, ['https://example.com/x']); self.assertEqual(doc.external_links, ['https://other.test/x'])
        self.assertEqual(tokens('The مُحَرِّك البحث and ENGINE'), ['محرك', 'البحث', 'engine'])
        self.assertEqual(tokens("NASA’s telescope can't"), ['nasa', 'telescope', 'cant'])
        self.assertTrue(parse_html('https://x/', '<form><input type="password"></form>').login)

    def test_index_bm25_updates_duplicates_pagerank_and_tfidf(self):
        a = parse_html('https://x/a', '<title>Space telescope</title><main>space stars galaxy</main><a href="/b">B</a>')
        b = parse_html('https://x/b', '<title>Other</title><main>space ocean ocean</main>')
        self.assertTrue(self.db.add(a)); self.assertTrue(self.db.add(b))
        self.assertFalse(self.db.add(parse_html('https://x/c', '<main>space stars galaxy</main>')))
        results, total = self.db.search('space telescope', authority_weight=0)
        self.assertEqual(total, 2); self.assertEqual(results[0]['url'], 'https://x/a')
        first, count = self.db.search('space', page=1, size=1, authority_weight=0)
        second, _ = self.db.search('space', page=2, size=1, authority_weight=0)
        self.assertEqual(count, 2); self.assertNotEqual(first[0]['url'], second[0]['url'])
        self.assertEqual(first[0]['score'], round(math.log(1 + .5/2.5) * 3 * 2.2 / (3 + 1.2), 6))
        self.db.pagerank()
        with self.db.connect() as db:
            ranks = dict(db.execute('SELECT url,pagerank FROM documents')); self.assertGreater(ranks['https://x/b'], ranks['https://x/a']); self.assertAlmostEqual(sum(ranks.values()), 1)
        self.assertAlmostEqual(tfidf(2, 3, 1), 2*(math.log(2)+1))
        self.db.add(parse_html('https://x/a', '<title>Updated</title><main>whales swim</main>'))
        self.assertEqual(self.db.search('telescope')[1], 0)
        with self.db.connect() as db: self.assertEqual(db.execute('SELECT count(*) FROM postings WHERE term=?', ('space',)).fetchone()[0], 1)

    def test_api(self):
        self.db.add(parse_html('https://x/a', '<html lang="en"><title>Stars</title><main>stars galaxy</main></html>'))
        client = TestClient(create_app(self.db.path))
        self.assertEqual(client.get('/api/health').json()['documents'], 1)
        result = client.get('/api/search', params={'q':'stars', 'language':'en'}).json()
        self.assertEqual(result['total'], 1); self.assertEqual(result['results'][0]['title'], 'Stars')
        excerpt = result['results'][0]
        self.assertTrue(excerpt['matches']); a,b = excerpt['matches'][0]
        self.assertEqual(excerpt['snippet'][a:b], 'stars')
        self.assertEqual(client.get('/api/search', params={'q':'stars','ranker':'tfidf'}).json()['total'], 1)
        self.assertEqual(client.get('/api/search', params={'q':'stars','language':'ar'}).json()['total'], 0)
        self.assertEqual(client.get('/api/search', params={'q':'stars','page':0}).status_code, 422)
        self.assertIn('stars', client.get('/api/suggest', params={'q':'sta'}).json()['suggestions'])
        self.assertEqual(client.get('/').status_code, 200)

    def test_local_crawl_respects_robots_scope_depth_and_duplicates(self):
        hits = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                hits.append(self.path)
                pages = {'/robots.txt': ('text/plain', 'User-agent: *\nDisallow: /private'),
                         '/': ('text/html', '<title>Root</title><main>root unique text</main><a href="/a">a</a><a href="/private">private</a><a href="/login">login</a><a href="https://outside.invalid/">external</a>'),
                         '/a': ('text/html', '<title>Alpha</title><main>galaxy planets</main><a href="/deep">deep</a>'),
                         '/deep': ('text/html', '<main>deep content</main>')}
                if self.path not in pages: self.send_error(404); return
                kind, text = pages[self.path]; self.send_response(200); self.send_header('Content-Type',kind); self.end_headers(); self.wfile.write(text.encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler); thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/'
            crawler = Crawler(self.db, [url], CrawlConfig(max_pages=5,max_per_origin=5,max_depth=1,delay=.1))
            self.assertEqual(crawler.run(), 2)
            self.assertNotIn('/private', hits); self.assertNotIn('/login', hits); self.assertNotIn('/deep', hits)
            self.assertEqual(self.db.search('galaxy')[1], 1)
            with self.db.connect() as db: self.assertEqual(db.execute("SELECT status FROM crawl_status WHERE url=?", (url+'private',)).fetchone()[0], 'disallowed')
        finally: server.shutdown(); server.server_close(); thread.join()


    def test_robots_failure_fails_closed_and_noindex_removes_old_entry(self):
        state = {'robots': 503}
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                if self.path == '/robots.txt':
                    self.send_response(state['robots']); self.end_headers(); return
                self.send_response(200); self.send_header('Content-Type', 'text/html'); self.end_headers()
                self.wfile.write(b'<meta name="robots" content="noindex"><main>private words</main>')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/'
            config = CrawlConfig(max_pages=1, max_per_origin=1, delay=.1, retries=0)
            self.assertEqual(Crawler(self.db, [url], config).run(), 0)
            with self.db.connect() as db:
                self.assertEqual(db.execute('SELECT status FROM crawl_status WHERE url=?', (url,)).fetchone()[0], 'error')
            self.db.add(parse_html(url, '<main>old indexed content</main>'))
            state['robots'] = 404
            self.assertEqual(Crawler(self.db, [url], config).run(), 1)
            self.assertEqual(self.db.search('indexed')[1], 0)
        finally:
            server.shutdown(); server.server_close(); thread.join()


    def test_incremental_rebuild_duplicate_and_delete(self):
        first = parse_html('https://x/one', '<main>the stars and moons</main>')
        second = parse_html('https://x/two', '<main>stars moons</main>')
        self.assertTrue(self.db.add(first)); self.assertTrue(self.db.add(second))
        self.assertFalse(self.db.add(parse_html('https://x/three', '<main>THE stars and moons</main>')))
        self.db.add(first)
        self.db.rebuild_if_needed(force=True)
        reopened = Index(self.db.path)
        self.assertEqual(reopened.search('stars')[1], 2)
        reopened.remove('https://x/one')
        self.assertEqual(Index(self.db.path).search('stars')[1], 1)
        with reopened.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM postings WHERE doc_id NOT IN (SELECT id FROM documents)').fetchone()[0], 0)
        self.assertEqual(tokens('إلى ٱلْعَرَبِيَّة English ENGLISH'), ['العربية', 'english', 'english'])
        self.assertIn('مُحَرِّك', best_snippet('other', 'a ' * 180 + 'مُحَرِّك البحث', ['محرك']))

    def test_old_index_migration_and_rate_reservation(self):
        self.db.add(parse_html('https://x/old', '<main>مُحَرِّك البحث engine</main>'))
        with self.db.connect() as db:
            db.execute('DELETE FROM postings')
            db.execute("UPDATE metadata SET value='1' WHERE key='index_version'")
        self.assertEqual(self.db.search('engine')[1], 0)
        migrated = Index(self.db.path)
        self.assertEqual(migrated.search('محرك')[1], 1)
        self.assertEqual(migrated.reserve_request('https://test.invalid', .5), 0)
        self.assertGreater(Index(self.db.path).reserve_request('https://test.invalid', .5), .3)

    def test_admin_auth_seeds_rebuild_and_crawl(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                self.send_response(404 if self.path == '/robots.txt' else 200)
                self.send_header('Content-Type', 'text/html'); self.end_headers()
                if self.path != '/robots.txt': self.wfile.write(b'<title>Admin star</title><main>star galaxy</main>')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/'
            client = TestClient(create_app(self.db.path, admin_token='a-secure-test-token'))
            self.assertEqual(client.get('/api/admin/status').status_code, 401)
            self.assertEqual(client.get('/api/admin/status', headers={'X-Parware-Admin-Token':'wrong'}).status_code, 401)
            self.assertEqual(client.post('/api/admin/crawl/start', json={}).status_code, 401)
            self.assertEqual(client.post('/api/admin/queue/discard').status_code, 401)
            headers = {'X-Parware-Admin-Token': 'a-secure-test-token'}
            self.assertEqual(client.post('/api/admin/seeds', headers=headers, json={'url': 'https://name:secret@x/'}).status_code, 400)
            self.assertEqual(client.post('/api/admin/seeds', headers=headers, json={'url':url}).status_code, 200)
            self.assertEqual(client.post('/api/admin/crawl/start', headers=headers, json={'max_pages': 1,'max_per_origin':1,'delay':.1}).status_code, 202)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                status = client.get('/api/admin/status', headers=headers).json()
                if status['state'] not in ('running', 'stopping'): break
                time.sleep(.01)
            self.assertEqual(status['state'], 'completed'); self.assertEqual(status['documents'], 1)
            self.assertEqual(client.get('/api/search', params={'q':'galaxy','result_type':'page'}).json()['total'], 1)
            self.assertEqual(client.get('/api/search', params={'q':'galaxy','result_type':'image'}).status_code, 422)
            self.assertEqual(client.post('/api/admin/index/rebuild', headers=headers).status_code, 200)
            self.assertEqual(client.post('/api/admin/queue/discard', headers=headers).status_code, 200)
            self.assertEqual(client.request('DELETE', '/api/admin/seeds', headers=headers, json={'url':url}).status_code, 200)
            self.assertEqual(client.get('/api/admin/seeds', headers=headers).json()['seeds'], [])
            self.assertEqual(TestClient(create_app(self.db.path, admin_token='')).get('/api/admin/status').status_code, 503)
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_canonical_target_fetched_independently_and_noindex_honored(self):
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                seen.append(self.path)
                if self.path == '/robots.txt': self.send_response(404); self.end_headers(); return
                self.send_response(200); self.send_header('Content-Type', 'text/html'); self.end_headers()
                if self.path == '/alias': self.wfile.write(b'<link rel="canonical" href="/target"><main>misattributed words</main>')
                else: self.wfile.write(b'<meta name="robots" content="noindex"><main>hidden words</main>')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/alias'
            self.assertEqual(Crawler(self.db, [url], CrawlConfig(max_pages=2,max_per_origin=2,delay=.1)).run(), 2)
            self.assertIn('/target', seen); self.assertEqual(self.db.search('misattributed')[1], 0); self.assertEqual(self.db.search('hidden')[1], 0)
        finally: server.shutdown(); server.server_close(); thread.join()


    def test_stop_interrupts_rate_limit_wait(self):
        requested = threading.Event()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                if self.path == '/robots.txt':
                    self.send_response(404); self.end_headers(); requested.set(); return
                self.send_response(200); self.end_headers(); self.wfile.write(b'<main>unwanted page</main>')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/'
            client = TestClient(create_app(self.db.path, admin_token='a-secure-test-token'))
            headers = {'X-Parware-Admin-Token': 'a-secure-test-token'}
            client.post('/api/admin/seeds', headers=headers, json={'url': url})
            self.assertEqual(client.post('/api/admin/crawl/start', headers=headers, json={'max_pages': 1, 'max_per_origin': 1, 'delay': 3}).status_code, 202)
            self.assertTrue(requested.wait(2))
            self.assertIn(client.post('/api/admin/crawl/stop', headers=headers).json()['state'], ('stopping', 'stopped'))
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                state = client.get('/api/admin/status', headers=headers).json()['state']
                if state == 'stopped': break
                time.sleep(.01)
            self.assertEqual(state, 'stopped'); self.assertEqual(self.db.search('unwanted')[1], 0)
            self.assertEqual(client.get('/api/admin/status', headers=headers).json()['queue']['pending'], 1)
        finally: server.shutdown(); server.server_close(); thread.join()


if __name__ == '__main__': unittest.main()
