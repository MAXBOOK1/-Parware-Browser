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
        self.assertEqual(resolve_address("hello world"), "https://www.bing.com/search?q=hello+world")
        self.assertEqual(resolve_address("parware"), "https://www.bing.com/search?q=parware")

    def test_reject_invalid_inputs(self):
        for text in ("", " \t", "javascript:alert(1)", "file:///etc/passwd", "https://", "https://user:pass@example.com", "http://example.com:99999", "https://@example.com", "https://example.com/a b", "abc\nxyz"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                resolve_address(text)

    def test_blank(self):
        self.assertEqual(resolve_address("about:blank"), "about:blank")
