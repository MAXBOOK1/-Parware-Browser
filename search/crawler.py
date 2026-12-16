"""Polite, explicitly scoped crawler. No discovery or crawl endpoint is exposed."""
import threading
from collections import defaultdict
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .parser import parse_html
from .queue import Frontier, crawl_lock
from .robots import Robots
from .urls import normalize_url, origin

USER_AGENT = 'ParwareBot/0.6'


class CrawlStopped(Exception):
    pass


class RobotsUnavailable(Exception):
    """Fail closed without treating a transient policy failure as denial."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None


@dataclass(frozen=True)
class CrawlConfig:
    max_pages: int = 50
    max_depth: int = 2
    max_per_origin: int = 25
    delay: float = 1.0
    timeout: float = 10.0
    retries: int = 1
    max_bytes: int = 2_000_000

    def __post_init__(self):
        if not (1 <= self.max_pages <= 10000 and 0 <= self.max_depth <= 10 and 1 <= self.max_per_origin <= self.max_pages and
                .1 <= self.delay <= 3600 and .1 <= self.timeout <= 120 and 0 <= self.retries <= 3 and 1024 <= self.max_bytes <= 10_000_000):
            raise ValueError('Invalid crawl limits')


class Crawler:
    def __init__(self, index, seeds, config=CrawlConfig(), stop_event=None, on_progress=None):
        self.index, self.config = index, config
        self.stop_event = stop_event or threading.Event()
        self.on_progress = on_progress
        self.seeds = [normalize_url(url) for url in seeds]
        if not self.seeds or any(url is None for url in self.seeds): raise ValueError('Valid explicit seeds required')
        self.allowed = {origin(url) for url in self.seeds}
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        self.robots = {}; self.counts = defaultdict(int); self.request_counts = defaultdict(int)

    def fetch(self, url, delay):
        host = origin(url)
        for attempt in range(self.config.retries + 1):
            # Includes robots fetches and retries, not just successful pages.
            if self.request_counts[host] >= (self.config.max_per_origin + 1) * (self.config.retries + 1):
                raise ValueError('Per-origin HTTP request limit reached')
            self.request_counts[host] += 1
            if self.stop_event.is_set(): raise CrawlStopped()
            wait = self.index.reserve_request(host, delay)
            if self.stop_event.wait(wait): raise CrawlStopped()
            try:
                with self.opener.open(Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'text/html,text/plain;q=0.8'}), timeout=self.config.timeout) as response:
                    data = response.read(self.config.max_bytes + 1)
                    if len(data) > self.config.max_bytes: raise ValueError('Response exceeds size limit')
                    return response.status, response.headers, data
            except HTTPError as exc:
                if exc.code >= 500 and attempt < self.config.retries: continue
                raise
            except (URLError, TimeoutError, OSError):
                if attempt == self.config.retries: raise

    def permitted(self, url):
        host = origin(url)
        if host not in self.allowed: return False, self.config.delay
        if host not in self.robots:
            try:
                _, _, data = self.fetch(host + '/robots.txt', self.config.delay)
                parser = Robots(data.decode('utf-8', 'replace'))
            except HTTPError as exc:
                if exc.code in (404, 410): parser = Robots('')
                else: self.robots[host] = None; raise RobotsUnavailable('robots.txt unavailable') from exc
            except (URLError, TimeoutError, OSError, ValueError) as exc:
                self.robots[host] = None
                raise RobotsUnavailable('robots.txt unavailable') from exc
            self.robots[host] = parser
            # Do not persist an unsupported/infinite wait before rejecting it.
            if parser.delay > 3600:
                raise RobotsUnavailable('robots.txt delay exceeds supported limit')
            # Apply the new delay to the immediately preceding robots request.
            self.index.defer_origin(host, max(0, parser.delay - self.config.delay))
        parser = self.robots[host]
        if parser is None: raise RobotsUnavailable('robots.txt unavailable')
        # Never shorten a publisher's requested delay; implausibly long delays
        # are skipped instead of blocking the process for an unbounded time.
        if parser.delay > 3600: raise RobotsUnavailable('robots.txt delay exceeds supported limit')
        return parser.can_fetch(url), max(self.config.delay, parser.delay)

    def run(self):
        # A process-level lock prevents live workers and recovered jobs from
        # processing the same URL concurrently; OS releases it after a crash.
        with crawl_lock(self.index.path):
            frontier = Frontier(self.index, self.seeds, self.config)
            fetched = 0
            while fetched < self.config.max_pages and not self.stop_event.is_set():
                blocked = {host for host, count in self.counts.items() if count >= self.config.max_per_origin}
                task = frontier.claim(blocked)
                if not task: break
                url, depth = task
                try:
                    allowed, delay = self.permitted(url)
                    if not allowed:
                        self.index.remove(url)
                        self.index.status(url, 'disallowed', 'robots.txt or scope', depth)
                        frontier.complete(url); continue
                    host = origin(url)
                    self.counts[host] += 1; fetched += 1
                    if self.on_progress: self.on_progress(fetched)
                    discovered, failed = self.process(url, depth, delay)
                    frontier.complete(url, discovered, failed=failed)
                except CrawlStopped:
                    frontier.release(url); break
                except RobotsUnavailable as exc:
                    # Retain existing indexed content and allow explicit retry.
                    self.index.status(url, 'error', str(exc), depth)
                    frontier.complete(url, failed=True)
                except BaseException:
                    frontier.release(url)
                    raise
            self.index.pagerank()
            return fetched

    def process(self, url, depth, delay):
        try:
            _, headers, data = self.fetch(url, delay)
            if headers.get_content_type() not in ('text/html', 'application/xhtml+xml'):
                self.index.status(url, 'skipped', 'Not HTML', depth); return [], False
            robot_header = headers.get('X-Robots-Tag', '').lower()
            if 'noindex' in robot_header or 'none' in robot_header:
                self.index.remove(url)
                self.index.status(url, 'skipped', 'X-Robots-Tag', depth); return [], False
            charset = headers.get_content_charset() or 'utf-8'
            try: html = data.decode(charset, 'replace')
            except LookupError: html = data.decode('utf-8', 'replace')
            doc = parse_html(url, html)
            if doc.login or doc.noindex:
                self.index.remove(url)
                self.index.status(url, 'skipped', 'Login form or noindex', depth); return [], False
            if doc.url != url:
                self.index.remove(url)
                self.index.status(url, 'canonical', doc.url, depth)
                return [(doc.url, depth, 1)], False
            if 'nofollow' in robot_header: doc.nofollow = True
            inserted = self.index.add(doc)
            self.index.status(url, 'indexed' if inserted else 'duplicate', doc.url, depth)
            if depth >= self.config.max_depth or doc.nofollow: return [], False
            discovered = []
            for link in doc.links:
                path = urlsplit(link).path.lower().rstrip('/')
                if origin(link) in self.allowed and not path.endswith(('/login', '/signin', '/sign-in', '/logout')):
                    discovered.append((link, depth + 1, 0))
            return discovered, False
        except HTTPError as exc:
            if exc.code in (401, 403, 404, 410): self.index.remove(url)
            self.index.status(url, 'error', str(exc), depth)
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            self.index.status(url, 'error', str(exc), depth)
        return [], True
