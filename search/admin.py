"""Single-process local crawl controller. No crawl is launched without seeds."""
import threading

from .crawler import Crawler
from .queue import crawl_lock, stats
from .urls import normalize_url


class CrawlController:
    def __init__(self, index):
        self.index = index
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.state = 'idle'
        self.error = ''
        self.fetched = 0
        self.thread = None

    def seeds(self):
        with self.index.connect() as db:
            return [row[0] for row in db.execute('SELECT url FROM seeds ORDER BY url')]

    def add_seed(self, value):
        url = normalize_url(value)
        if not url: raise ValueError('A valid HTTP(S) seed without credentials is required')
        with self.lock:
            if self.state in ('running', 'stopping'): raise RuntimeError('Crawl is active')
            with self.index.connect() as db: db.execute('INSERT OR IGNORE INTO seeds VALUES(?)', (url,))
        return url

    def remove_seed(self, value):
        url = normalize_url(value)
        if not url: raise ValueError('Invalid seed')
        with self.lock:
            if self.state in ('running', 'stopping'): raise RuntimeError('Crawl is active')
            with self.index.connect() as db: db.execute('DELETE FROM seeds WHERE url=?', (url,))

    def start(self, config):
        with self.lock:
            if self.state in ('running', 'stopping'): raise RuntimeError('Crawl is active')
            seeds = self.seeds()
            if not seeds: raise ValueError('Add at least one authorized seed')
            def progress(count):
                with self.lock: self.fetched = count
            crawler = Crawler(self.index, seeds, config, self.stop_event, progress)
            self.stop_event.clear(); self.state = 'running'; self.error = ''; self.fetched = 0
            def run():
                try:
                    fetched = crawler.run()
                    with self.lock:
                        self.fetched = fetched
                        self.state = 'stopped' if self.stop_event.is_set() else ('paused' if stats(self.index)['pending'] else 'completed')
                except Exception as exc:  # noqa: BLE001 - report unexpected worker failures
                    with self.lock:
                        self.error = str(exc)[:500]; self.state = 'failed'
            self.thread = threading.Thread(target=run, name='parware-crawler', daemon=True)
            self.thread.start()

    def stop(self):
        with self.lock:
            if self.state == 'running':
                self.state = 'stopping'; self.stop_event.set()
            return self.state

    def rebuild(self):
        with self.lock:
            if self.state in ('running', 'stopping'): raise RuntimeError('Crawl is active')
            self.index.rebuild_if_needed(force=True)
            self.index.pagerank()

    def retry_failed(self):
        """Requeue failed URLs, preserving completed tasks and saved scope."""
        with self.lock:
            if self.state in ('running', 'stopping'): raise RuntimeError('Crawl is active')
            with crawl_lock(self.index.path), self.index.connect() as db:
                return db.execute("UPDATE crawl_queue SET state='pending' WHERE state='failed'").rowcount

    def discard_queue(self):
        """Explicitly abandon pending work; does not delete indexed documents."""
        with self.lock:
            if self.state in ('running', 'stopping'): raise RuntimeError('Crawl is active')
            with crawl_lock(self.index.path), self.index.connect() as db:
                db.execute('DELETE FROM crawl_queue')
                db.execute("DELETE FROM metadata WHERE key='crawl_signature'")

    def status(self):
        with self.lock:
            state, error, fetched = self.state, self.error, self.fetched
        with self.index.connect() as db:
            count = db.execute('SELECT COUNT(*) FROM documents').fetchone()[0]
            failures = [{'url': r[0], 'detail': r[1], 'updated': r[2]} for r in db.execute("SELECT url,detail,updated FROM crawl_status WHERE status='error' ORDER BY updated DESC LIMIT 50")]
            statuses = dict(db.execute('SELECT status, COUNT(*) FROM crawl_status GROUP BY status'))
        return {'state': state, 'error': error, 'fetched': fetched, 'documents': count, 'queue': stats(self.index), 'statuses': statuses, 'failures': failures}
