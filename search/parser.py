"""Extract public HTML documents; scripts, navigation and login forms are excluded."""
from dataclasses import dataclass
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .urls import normalize_url, origin


@dataclass
class Document:
    url: str
    title: str
    text: str
    description: str
    headings: str
    language: str
    published: str
    links: list[str]
    noindex: bool = False
    nofollow: bool = False
    login: bool = False

    @property
    def internal_links(self):
        return [link for link in self.links if origin(link) == origin(self.url)]

    @property
    def external_links(self):
        return [link for link in self.links if origin(link) != origin(self.url)]


def _safe_resolve(base, href):
    try:
        return normalize_url(urljoin(base, href))
    except (ValueError, TypeError):
        return None


def parse_html(url, html):
    soup = BeautifulSoup(html, 'html.parser')
    meta = {str(x.get('name') or x.get('property') or '').lower(): str(x.get('content') or '').strip()
            for x in soup.find_all('meta')}
    directives = (meta.get('robots', '') + ',' + meta.get('parwarebot', '')).lower().split(',')
    directives = {x.strip() for x in directives}
    canonical = soup.find('link', rel=lambda r: r and 'canonical' in r)
    candidate = _safe_resolve(url, canonical.get('href', '')) if canonical else None
    # A publisher cannot assign a document to another origin or a non-HTTP URL.
    canonical_url = candidate if candidate and origin(candidate) == origin(url) else url
    links = []; seen_links = set()
    for a in soup.find_all('a', href=True):
        rel = a.get('rel', [])
        if any(r.lower() in ('nofollow', 'ugc', 'sponsored') for r in rel):
            continue
        link = _safe_resolve(url, a['href'])
        if link and link not in seen_links:
            seen_links.add(link); links.append(link)
    login = bool(soup.select('input[type="password" i]'))
    title = soup.title.get_text(' ', strip=True) if soup.title else ''
    description = meta.get('description', '') or meta.get('og:description', '')
    headings = ' '.join(h.get_text(' ', strip=True) for h in soup.select('h1,h2,h3'))
    language = str(soup.html.get('lang', '') if soup.html else '').lower().split('-')[0]
    if language not in ('ar', 'en'): language = ''
    published = meta.get('article:published_time', '') or meta.get('date', '')
    for node in soup.select('script,style,noscript,nav,header,footer,aside,form,svg'):
        node.decompose()
    main = soup.find('main') or soup.find('article') or soup.body or soup
    text = ' '.join(main.stripped_strings)
    return Document(canonical_url, title[:500], text[:500000], description[:2000], headings[:10000],
                    language, published[:100], links, 'noindex' in directives or 'none' in directives,
                    'nofollow' in directives or 'none' in directives, login)
