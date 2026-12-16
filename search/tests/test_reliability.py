"""Controlled, owned loopback collection and crash/restart regression tests."""
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from search.crawler import CrawlConfig, Crawler
from search.index import Index
from search.queue import crawl_lock, stats

FIXTURES = Path(__file__).parent / 'fixtures'


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args): pass


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.site = self.root / 'site'; shutil.copytree(FIXTURES / 'collection', self.site)
        handler = functools.partial(QuietHandler, directory=str(self.site))
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.seed = f'http://127.0.0.1:{self.server.server_port}/index.html'
        self.db = Index(self.root / 'index.sqlite3')

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.temp.cleanup()

    def test_crash_recovery_lock_and_persistent_frontier(self):
        config = CrawlConfig(max_pages=1, max_per_origin=1, delay=.1)
        program = '''
import os, sys
from search.index import Index
from search.queue import Frontier, crawl_lock
from search.crawler import CrawlConfig
index = Index(sys.argv[1]); config = CrawlConfig(max_pages=1,max_per_origin=1,delay=.1)
with crawl_lock(index.path):
    frontier = Frontier(index, [sys.argv[2]], config)
    assert frontier.claim(set())
    os._exit(0)
'''
        subprocess.run([sys.executable, '-c', program, str(self.db.path), self.seed], check=True, timeout=10, env=os.environ.copy())
        self.assertEqual(stats(self.db)['processing'], 1)
        with crawl_lock(self.db.path), self.assertRaisesRegex(RuntimeError, 'Another crawl'):
            Crawler(self.db, [self.seed], config).run()
        self.assertEqual(Crawler(Index(self.db.path), [self.seed], config).run(), 1)
        self.assertEqual(stats(self.db), {'pending': 3, 'processing': 0, 'done': 1, 'failed': 0})
        with self.assertRaisesRegex(ValueError, 'different seeds or crawl settings'):
            Crawler(self.db, [self.seed], CrawlConfig(max_pages=2, max_per_origin=1, delay=.1)).run()
        for _ in range(3): Crawler(Index(self.db.path), [self.seed], config).run()
        self.assertEqual(stats(self.db), {'pending': 0, 'processing': 0, 'done': 4, 'failed': 0})
        self.assertEqual(self.db.search('محرك')[1], 1)

    def test_live_process_lock_and_release_after_termination(self):
        program = """
import sys, time
from search.queue import crawl_lock
with crawl_lock(sys.argv[1]):
    print('locked', flush=True)
    time.sleep(30)
"""
        process = subprocess.Popen([sys.executable, '-u', '-c', program, self.db.path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            self.assertEqual(process.stdout.readline().strip(), 'locked')
            with self.assertRaisesRegex(RuntimeError, 'Another crawl'), crawl_lock(self.db.path):
                pass
        finally:
            process.terminate(); process.communicate(timeout=5)
        with crawl_lock(self.db.path): pass

    def test_crash_after_index_before_queue_commit_replays_safely(self):
        program = """
import os, sys
from search.index import Index
from search.crawler import Crawler, CrawlConfig
from search.queue import Frontier
Frontier.complete = lambda *args, **kwargs: os._exit(0)
Crawler(Index(sys.argv[1]), [sys.argv[2]], CrawlConfig(max_pages=1,max_per_origin=1,delay=.1)).run()
"""
        subprocess.run([sys.executable, '-c', program, str(self.db.path), self.seed], check=True, timeout=10)
        self.assertEqual(self.db.search('research')[1], 1)
        self.assertEqual(stats(self.db)['processing'], 1)
        Crawler(Index(self.db.path), [self.seed], CrawlConfig(max_pages=1,max_per_origin=1,delay=.1)).run()
        self.assertEqual(stats(self.db), {'pending': 3, 'processing': 0, 'done': 1, 'failed': 0})
        self.assertEqual(self.db.search('research')[1], 1)

    def test_controlled_collection_ranking_updates_deletion(self):
        config = CrawlConfig(max_pages=10, max_per_origin=10, delay=.1)
        self.assertEqual(Crawler(self.db, [self.seed], config).run(), 4)
        queries = json.loads((FIXTURES / 'queries.json').read_text(encoding='utf-8'))
        for query in queries:
            for ranker in ('bm25', 'tfidf'):
                with self.subTest(query=query['query'], ranker=ranker):
                    results, _ = self.db.search(query['query'], ranker=ranker, authority_weight=0)
                    self.assertTrue(results[0]['url'].endswith(query['expected']))
        self.assertGreater(self.db.search('محرك')[0][0]['matches'][0][1], 0)
        (self.site / 'space.html').write_text('<title>Revised observatory</title><main>quantum satellites</main>', encoding='utf-8')
        (self.site / 'gardens.html').unlink()
        self.assertEqual(Crawler(Index(self.db.path), [self.seed], config).run(), 4)
        self.assertEqual(self.db.search('satellites')[1], 1)
        self.assertEqual(self.db.search('compost')[1], 0)
        with self.db.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM crawl_status WHERE url LIKE '%gardens.html'").fetchone()[0], 'error')

    def test_pagerank_known_two_node_graph(self):
        from search.parser import parse_html
        self.db.add(parse_html('https://test/a', '<main>alpha node</main><a href="/b">b</a>'))
        self.db.add(parse_html('https://test/b', '<main>beta node</main>'))
        self.db.pagerank(iterations=200)
        with self.db.connect() as db: ranks = dict(db.execute('SELECT url,pagerank FROM documents'))
        # A links to B; B is dangling: A=(1-d)/2+d*B/2.
        self.assertAlmostEqual(ranks['https://test/a'], 0.350877193, places=7)
        self.assertAlmostEqual(ranks['https://test/b'], 0.649122807, places=7)
