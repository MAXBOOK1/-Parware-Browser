"""SQLite document store, positional-free inverted index and real graph PageRank."""
import hashlib
import math
import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path

from .text import normalize, tokens


class _ClosingConnection(sqlite3.Connection):
    """sqlite3's default context manager commits but does not close."""
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


class Index:
    def __init__(self, path):
        self.path = str(Path(path).resolve())
        with self.connect() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS documents (id INTEGER PRIMARY KEY, url TEXT UNIQUE NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, description TEXT NOT NULL, headings TEXT NOT NULL, language TEXT NOT NULL, published TEXT NOT NULL, digest TEXT NOT NULL, length INTEGER NOT NULL, pagerank REAL NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS documents_digest ON documents(digest);
            CREATE TABLE IF NOT EXISTS postings (term TEXT NOT NULL, doc_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE, body_tf INTEGER NOT NULL, title_tf INTEGER NOT NULL, heading_tf INTEGER NOT NULL, PRIMARY KEY(term, doc_id));
            CREATE TABLE IF NOT EXISTS links (source INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE, target_url TEXT NOT NULL, PRIMARY KEY(source,target_url));
            CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS seeds (url TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS crawl_queue (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT UNIQUE NOT NULL, depth INTEGER NOT NULL, state TEXT NOT NULL, priority INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS origin_schedule (origin TEXT PRIMARY KEY, next_allowed REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS crawl_status (url TEXT PRIMARY KEY, status TEXT NOT NULL, detail TEXT NOT NULL, depth INTEGER NOT NULL, updated TEXT DEFAULT CURRENT_TIMESTAMP);
            ''')
        self.rebuild_if_needed()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10, factory=_ClosingConnection)
        db.execute('PRAGMA foreign_keys=ON')
        return db

    def rebuild_if_needed(self, force=False):
        """Atomically migrate/rebuild postings without losing documents or links."""
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            version = db.execute("SELECT value FROM metadata WHERE key='index_version'").fetchone()
            if not force and version and version[0] == '4': return
            rows = db.execute('SELECT id, body, title, headings FROM documents').fetchall()
            db.execute('DELETE FROM postings')
            for ident, body_text, title_text, heading_text in rows:
                body, title, heading = (Counter(tokens(s)) for s in (body_text, title_text, heading_text))
                db.executemany('INSERT INTO postings VALUES(?,?,?,?,?)', [(word, ident, body[word], title[word], heading[word]) for word in body.keys() | title.keys() | heading.keys()])
                db.execute('UPDATE documents SET length=?, digest=? WHERE id=?', (sum(body.values()), content_digest(body_text), ident))
            db.execute("INSERT INTO metadata VALUES('index_version','4') ON CONFLICT(key) DO UPDATE SET value=excluded.value")

    def reserve_request(self, host, delay):
        """Serialize origin request slots across crawler processes and restarts."""
        import time
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT next_allowed FROM origin_schedule WHERE origin=?', (host,)).fetchone()
            now = time.time()
            scheduled = max(now, row[0] if row else now)
            db.execute('INSERT INTO origin_schedule VALUES(?,?) ON CONFLICT(origin) DO UPDATE SET next_allowed=excluded.next_allowed', (host, scheduled + delay))
            return max(0, scheduled - now)

    def defer_origin(self, host, extra):
        if extra > 0:
            with self.connect() as db:
                db.execute('UPDATE origin_schedule SET next_allowed=next_allowed+? WHERE origin=?', (extra, host))

    def status(self, url, status, detail, depth):
        with self.connect() as db:
            db.execute('INSERT INTO crawl_status(url,status,detail,depth) VALUES(?,?,?,?) ON CONFLICT(url) DO UPDATE SET status=excluded.status,detail=excluded.detail,depth=excluded.depth,updated=CURRENT_TIMESTAMP', (url,status,detail[:500],depth))

    def add(self, doc):
        body, title, heading = (Counter(tokens(s)) for s in (doc.text, doc.title, doc.headings))
        # Exact normalized text duplicate; URL aliases are not indexed twice.
        digest = content_digest(doc.text)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            duplicate = db.execute('SELECT url FROM documents WHERE digest=? AND url<>?', (digest, doc.url)).fetchone() if body else None
            if duplicate:
                db.execute('DELETE FROM documents WHERE url=?', (doc.url,))
                return False
            existing = db.execute('SELECT id,title,body,description,headings,language,published FROM documents WHERE url=?', (doc.url,)).fetchone()
            new_links = set(doc.links if not doc.nofollow else [])
            if existing and tuple(existing[1:]) == (doc.title, doc.text, doc.description, doc.headings, doc.language, doc.published):
                old_links = {row[0] for row in db.execute('SELECT target_url FROM links WHERE source=?', (existing[0],))}
                if old_links == new_links: return True
            db.execute('''INSERT INTO documents(url,title,body,description,headings,language,published,digest,length)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET title=excluded.title,body=excluded.body,description=excluded.description,headings=excluded.headings,language=excluded.language,published=excluded.published,digest=excluded.digest,length=excluded.length''',
                       (doc.url, doc.title, doc.text, doc.description, doc.headings, doc.language, doc.published, digest, sum(body.values())))
            ident = db.execute('SELECT id FROM documents WHERE url=?', (doc.url,)).fetchone()[0]
            db.execute('DELETE FROM postings WHERE doc_id=?', (ident,)); db.execute('DELETE FROM links WHERE source=?', (ident,))
            db.executemany('INSERT INTO postings VALUES(?,?,?,?,?)', [(word, ident, body[word], title[word], heading[word]) for word in body.keys() | title.keys() | heading.keys()])
            db.executemany('INSERT OR IGNORE INTO links VALUES(?,?)', [(ident, link) for link in doc.links if not doc.nofollow])
            return True

    def remove(self, url):
        with self.connect() as db:
            db.execute('DELETE FROM documents WHERE url=?', (url,))

    def pagerank(self, damping=.85, iterations=50, tolerance=1e-10):
        if not 0 <= damping < 1 or iterations < 1: raise ValueError('Invalid PageRank settings')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            ids = [r[0] for r in db.execute('SELECT id FROM documents ORDER BY id')]
            if not ids: return
            edges = {i: set() for i in ids}
            for source, target in db.execute('SELECT links.source, documents.id FROM links JOIN documents ON documents.url=links.target_url'):
                edges[source].add(target)
            n = len(ids); rank = {i: 1/n for i in ids}
            for _ in range(iterations):
                dangling = sum(rank[i] for i in ids if not edges[i])
                new = {i: (1-damping)/n + damping*dangling/n for i in ids}
                for i in ids:
                    if edges[i]:
                        for target in edges[i]: new[target] += damping*rank[i]/len(edges[i])
                diff = sum(abs(rank[i]-new[i]) for i in ids); rank = new
                if diff < tolerance: break
            db.executemany('UPDATE documents SET pagerank=? WHERE id=?', [(rank[i], i) for i in ids])

    def search(self, query, page=1, size=10, language='', title_boost=2.0, heading_boost=1.5, authority_weight=0.2, ranker='bm25', coverage_weight=0.5, legacy_tfidf=False):
        if ranker not in ('bm25', 'tfidf'): raise ValueError('Invalid ranking algorithm')
        terms = sorted(set(tokens(query)))[:20]
        if not terms: return [], 0
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            # Hold one read snapshot across corpus statistics, postings and
            # documents, even if an incremental crawl writes concurrently.
            db.execute('BEGIN')
            n, avg = db.execute('SELECT COUNT(*), AVG(length) FROM documents').fetchone()
            if not n: return [], 0
            if not 0 <= coverage_weight <= 1: raise ValueError('Invalid coverage weight')
            avg = avg or 1; scores = Counter(); matches = Counter()
            for term in terms:
                rows = db.execute('SELECT p.*, d.length FROM postings p JOIN documents d ON d.id=p.doc_id WHERE term=?', (term,)).fetchall()
                df = len(rows)
                if not df: continue
                idf = math.log(1 + (n - df + .5)/(df + .5))
                for r in rows:
                    matches[r['doc_id']] += 1
                    tf = r['body_tf'] + title_boost*r['title_tf'] + heading_boost*r['heading_tf']
                    scores[r['doc_id']] += (idf * tf * 2.2 / (tf + 1.2*(.25+.75*r['length']/avg))
                                            if ranker == 'bm25' else tfidf(tf if legacy_tfidf else 1 + math.log(tf), n, df))
            if not scores: return [], 0
            results = []
            for ident, score in scores.items():
                row = db.execute('SELECT * FROM documents WHERE id=?', (ident,)).fetchone()
                if language and row['language'] != language: continue
                # A partial match remains searchable but is down-weighted
                # relative to a document matching more of the query.
                score *= (1 - coverage_weight) + coverage_weight * matches[ident] / len(terms)
                score += authority_weight * row['pagerank']
                excerpt = best_snippet(row['description'], row['body'], terms)
                results.append({'url': row['url'], 'title': row['title'] or row['url'], 'snippet': excerpt,
                                'matches': match_spans(excerpt, terms), 'language': row['language'], 'score': round(score, 6)})
            results.sort(key=lambda x: (-x['score'], x['url']))
            return results[(page-1)*size:page*size], len(results)


def content_digest(text):
    # Preserve stop words and punctuation: token-only hashes conflate distinct pages.
    return hashlib.sha256(' '.join(unicodedata.normalize('NFKC', text).casefold().split()).encode()).hexdigest()


def snippet(text, terms, limit=220):
    # Compare normalized words but slice the original text, preserving Arabic marks.
    positions = [m.start() for m in re.finditer(r'(?:[^\W_]|[\u064b-\u065f\u0670\u06d6-\u06ed])+', text) if any(t in normalize(m.group()) for t in terms)]
    start = max(0, min(positions)-60) if positions else 0
    return ('…' if start else '') + text[start:start+limit] + ('…' if start+limit < len(text) else '')


def match_spans(text, terms):
    """Code-point offsets into the unescaped snippet, never HTML markup."""
    return [[m.start(), m.end()] for m in re.finditer(r'(?:[^\W_]|[\u064b-\u065f\u0670\u06d6-\u06ed])+', text)
            if any(term in normalize(m.group()) for term in terms)]


def best_snippet(description, body, terms):
    desc_tokens = set(tokens(description))
    selected = description if desc_tokens.intersection(terms) or not body else body
    return snippet(selected, terms)


def tfidf(tf, document_count, document_frequency):
    if tf <= 0 or document_count <= 0 or not 0 < document_frequency <= document_count: return 0.0
    return tf * (math.log((1+document_count)/(1+document_frequency)) + 1)
