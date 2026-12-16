import unittest
from parware.theme import Theme, stylesheet

class ThemeTests(unittest.TestCase):
    def test_default_dark_and_bold(self):
        css = stylesheet(Theme())
        self.assertIn("#101117", css)
        self.assertIn("font-weight: 700", css)
        self.assertIn(":focus", css)
        self.assertIn(":disabled", css)

    def test_tokens_are_used(self):
        css = stylesheet(Theme(accent="#123456", font_size=12))
        self.assertIn("#123456", css)
        self.assertIn("12pt", css)
