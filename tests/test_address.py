import unittest
from parware.address import resolve_address


class AddressTests(unittest.TestCase):
    def test_http_url(self):
        self.assertEqual(resolve_address(" https://example.com/a?q=1 "), "https://example.com/a?q=1")

    def test_bare_hosts_and_ip(self):
        for text in ("example.org/path", "localhost:8080", "127.0.0.1:8000", "[::1]:8000"):
            with self.subTest(text=text):
                self.assertEqual(resolve_address(text), "https://" + text)

    def test_search(self):
        self.assertEqual(resolve_address("hello world"), "http://127.0.0.1:8000/?q=hello+world&lang=en")
        self.assertEqual(resolve_address("parware"), "http://127.0.0.1:8000/?q=parware&lang=en")
        self.assertEqual(resolve_address("hello world", "bing"), "https://www.bing.com/search?q=hello+world")
        from urllib.parse import parse_qs, urlsplit
        query = "محرك Python & more"
        self.assertEqual(parse_qs(urlsplit(resolve_address(query, "parware", "ar")).query), {"q": [query], "lang": ["ar"]})
        with self.assertRaises(ValueError): resolve_address("a" * 501)
        with self.assertRaises(ValueError): resolve_address("a query", "unknown")

    def test_reject_invalid_inputs(self):
        for text in ("", " \t", "javascript:alert(1)", "file:///etc/passwd", "https://", "https://user:pass@example.com", "http://example.com:99999", "https://@example.com", "https://example.com/a b", "abc\nxyz"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                resolve_address(text)

    def test_local_service_error_identification(self):
        from parware.address import is_parware_search_url
        self.assertTrue(is_parware_search_url("http://127.0.0.1:8000/?q=test"))
        for value in ("http://127.0.0.1:8001/", "https://127.0.0.1:8000/", "http://user@127.0.0.1:8000/", "http://127.0.0.1:8000/other", "not a url"):
            self.assertFalse(is_parware_search_url(value))

    def test_blank(self):
        self.assertEqual(resolve_address("about:blank"), "about:blank")
