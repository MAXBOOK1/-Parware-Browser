"""Durable single-owner crawl frontier backed by SQLite.

The OS lock remains held for the entire crawl, so an interrupted process cannot
continue writing after another process has reclaimed its tasks. A stopped or
crashed task is retried at least once, not exactly once.
"""
import json
import os
from contextlib import contextmanager
from dataclasses import asdict


@contextmanager
def crawl_lock(path):
    path = str(path) + '.crawl.lock'
    with open(path, 'a+b') as file:
        file.seek(0, os.SEEK_END)
        if file.tell() == 0:
            file.write(b'0'); file.flush()
        file.seek(0)
        if os.name == 'nt':
            import msvcrt
            try: msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc: raise RuntimeError('Another crawl owns this index') from exc
        else:
            import fcntl
            try: fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc: raise RuntimeError('Another crawl owns this index') from exc
        try:
            yield
        finally:
            if os.name == 'nt':
                file.seek(0); msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
            else: fcntl.flock(file.fileno(), fcntl.LOCK_UN)


class Frontier:
    def __init__(self, index, seeds, config):
        self.index = index
        self.signature = json.dumps({'seeds': sorted(set(seeds)), 'config': asdict(config)}, sort_keys=True)
        with index.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            count = db.execute("SELECT COUNT(*) FROM crawl_queue WHERE state IN ('pending','processing')").fetchone()[0]
            if count:
                saved = db.execute("SELECT value FROM metadata WHERE key='crawl_signature'").fetchone()
                if not saved or saved[0] != self.signature:
                    raise ValueError('Pending queue belongs to different seeds or crawl settings')
                db.execute("UPDATE crawl_queue SET state='pending' WHERE state='processing'")
            else:
                db.execute('DELETE FROM crawl_queue')
                db.execute("INSERT INTO metadata VALUES('crawl_signature',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (self.signature,))
                db.executemany("INSERT OR IGNORE INTO crawl_queue(url,depth,state) VALUES(?,0,'pending')", [(url,) for url in seeds])

    def claim(self, blocked_origins):
        from .urls import origin
        with self.index.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            for url, depth in db.execute("SELECT url,depth FROM crawl_queue WHERE state='pending' ORDER BY priority DESC, id"):
                if origin(url) in blocked_origins: continue
                db.execute("UPDATE crawl_queue SET state='processing' WHERE url=? AND state='pending'", (url,))
                return url, depth
        return None

    def complete(self, url, discovered=(), failed=False):
        with self.index.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            updated = db.execute("UPDATE crawl_queue SET state=? WHERE url=? AND state='processing'", ('failed' if failed else 'done', url))
            if updated.rowcount != 1:
                raise RuntimeError('Cannot complete an unclaimed crawl task')
            for target, depth, priority in discovered:
                db.execute("INSERT OR IGNORE INTO crawl_queue(url,depth,state,priority) VALUES(?,?,'pending',?)", (target, depth, priority))

    def release(self, url):
        with self.index.connect() as db:
            db.execute("UPDATE crawl_queue SET state='pending' WHERE url=? AND state='processing'", (url,))


def stats(index):
    with index.connect() as db:
        result = dict(db.execute('SELECT state,COUNT(*) FROM crawl_queue GROUP BY state'))
    return {state: result.get(state, 0) for state in ('pending', 'processing', 'done', 'failed')}
