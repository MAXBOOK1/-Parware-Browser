import argparse

from .crawler import CrawlConfig, Crawler
from .index import Index


def main():
    parser = argparse.ArgumentParser(description='Crawl explicitly authorized origins into a Parware Search SQLite index')
    parser.add_argument('seeds', nargs='+', help='Explicit seed URLs; each grants crawl scope only for its exact origin')
    parser.add_argument('--db', default='parware-search.sqlite3')
    parser.add_argument('--max-pages', type=int, default=50)
    parser.add_argument('--per-origin', type=int, default=25)
    parser.add_argument('--depth', type=int, default=2)
    parser.add_argument('--delay', type=float, default=1.0)
    args = parser.parse_args()
    config = CrawlConfig(max_pages=args.max_pages, max_per_origin=args.per_origin, max_depth=args.depth, delay=args.delay)
    print(f'Fetched {Crawler(Index(args.db), args.seeds, config).run()} pages; database: {args.db}')


if __name__ == '__main__': main()
