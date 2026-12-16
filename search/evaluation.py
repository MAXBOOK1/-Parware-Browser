"""Evaluate a hand-judged, owned loopback corpus. Never requests external sites."""
import functools
import json
import math
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .crawler import CrawlConfig, Crawler
from .index import Index

FIXTURES = Path(__file__).parent / 'tests' / 'fixtures'


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args): pass


def evaluate():
    questions = json.loads((FIXTURES / 'evaluation_queries.json').read_text(encoding='utf-8'))
    handler = functools.partial(QuietHandler, directory=str(FIXTURES / 'evaluation'))
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            index = Index(Path(tmp) / 'index.db')
            root = f'http://127.0.0.1:{server.server_port}'
            count = Crawler(index, [root + '/index.html'], CrawlConfig(max_pages=20, max_per_origin=20, max_depth=1, delay=.1)).run()
            rows = []
            for item in questions:
                result = {'query': item['query'], 'kind': item['kind'], 'relevant': item['relevant']}
                for ranker, weight, label in (('bm25',0,'bm25_before'), ('tfidf',0,'tfidf_before'), ('bm25',.5,'bm25'), ('tfidf',.5,'tfidf')):
                    hits, _ = index.search(item['query'], size=5, ranker=ranker, authority_weight=0, coverage_weight=weight, legacy_tfidf=label.endswith('_before'))
                    paths = [hit['url'][len(root):] for hit in hits]
                    relevant = set(item['relevant'])
                    positions = [i for i, path in enumerate(paths, start=1) if path in relevant]
                    dcg = sum(1 / math.log2(position + 1) for position in positions)
                    ideal = sum(1 / math.log2(position + 1) for position in range(1, min(5, len(relevant)) + 1))
                    result[label] = {'results': paths, 'p5': len(positions) / 5, 'rr': 1 / positions[0] if positions else 0, 'ndcg': dcg / ideal if ideal else 0}
                rows.append(result)
            return count, rows
    finally:
        server.shutdown(); server.server_close(); thread.join()


def main():
    count, rows = evaluate()
    print('Pages:', count)
    for row in rows:
        print(f"{row['query']}: BM25={row['bm25']['results']} TF-IDF={row['tfidf']['results']}")
    for ranker in ('bm25_before', 'bm25', 'tfidf_before', 'tfidf'):
        print(f"{ranker}: mean P@5={sum(r[ranker]['p5'] for r in rows)/len(rows):.4f}, MRR={sum(r[ranker]['rr'] for r in rows)/len(rows):.4f}, NDCG@5={sum(r[ranker]['ndcg'] for r in rows)/len(rows):.4f}")


if __name__ == '__main__': main()
