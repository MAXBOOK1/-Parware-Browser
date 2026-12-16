"""Resolver/service contract tests, not a replacement for real WebView2 tests."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from parware.address import resolve_address


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in ('fastapi', 'bs4', 'httpx')), 'Search dependencies unavailable')
class SearchIntegrationTests(unittest.TestCase):
    def test_resolved_queries_reach_real_search_api(self):
        from fastapi.testclient import TestClient
        from search.api import create_app
        from search.index import Index
        from search.parser import parse_html
        with tempfile.TemporaryDirectory() as tmp:
            index = Index(Path(tmp) / 'index.sqlite3')
            index.add(parse_html('https://example.test/en', '<html lang="en"><title>Search guide</title><main>python telescope</main></html>'))
            index.add(parse_html('https://example.test/ar', '<html lang="ar"><title>دليل محرك البحث</title><main>محرك البحث بايثون</main></html>'))
            client = TestClient(create_app(index.path, admin_token=''))
            for text, language in (('python telescope', 'en'), ('محرك البحث', 'ar'), ('محرك python', 'ar')):
                with self.subTest(text=text):
                    resolved = urlsplit(resolve_address(text, 'parware', language))
                    self.assertEqual((resolved.scheme, resolved.netloc), ('http', '127.0.0.1:8000'))
                    query = parse_qs(resolved.query)
                    self.assertEqual(query['q'], [text]); self.assertEqual(query['lang'], [language])
                    page = client.get(resolved.path + '?' + resolved.query)
                    self.assertEqual(page.status_code, 200)
                    self.assertIn('/static/app.js', page.text)
                    response = client.get('/api/search', params={'q': query['q'][0]})
                    self.assertEqual(response.status_code, 200)
                    self.assertGreater(response.json()['total'], 0)
            self.assertEqual(client.get('/api/search', params={'q': 'unfindableword'}).json()['total'], 0)
            self.assertEqual(client.get('/api/admin/status').status_code, 503)
