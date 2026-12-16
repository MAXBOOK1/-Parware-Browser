import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from parware.i18n import tr
from parware.preferences import PreferenceStore, Preferences
from parware.theme import from_preferences, stylesheet


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "nested" / "preferences.json"
        self.store = PreferenceStore(self.path)

    def tearDown(self): self.temp.cleanup()

    def test_defaults_and_roundtrip(self):
        self.assertEqual(self.store.load(), Preferences())
        expected = Preferences().updated(search_provider="bing", theme="light", accent="#03aaff", language="ar", startup_mode="specific", startup_url="https://example.com/", toolbar_position="bottom", tab_position="bottom", tab_shape="square", density="compact", font_size=15, show_back=False, show_history=False)
        self.store.save(expected)
        self.assertEqual(PreferenceStore(self.path).load(), expected)

    def test_legacy_preferences_default_to_local_search(self):
        self.path.parent.mkdir()
        self.path.write_text('{"language":"ar"}', encoding="utf-8")
        self.assertEqual(self.store.load().search_provider, "parware")

    def test_preferences_load_in_fresh_python_process(self):
        expected = Preferences().updated(language="ar", theme="light", show_home=False)
        self.store.save(expected)
        code = "from pathlib import Path; import sys; from parware.preferences import PreferenceStore; p=PreferenceStore(Path(sys.argv[1])).load(); print(p.language, p.theme, p.show_home)"
        result = subprocess.run([sys.executable, "-c", code, str(self.path)], text=True, capture_output=True, timeout=15, check=True)
        self.assertEqual(result.stdout.strip(), "ar light False")

    def test_all_visibility_fields_persist(self):
        names = ("back", "forward", "reload", "home", "bookmark", "bookmarks", "bookmark_bar", "history")
        p = Preferences().updated(**{"show_" + key: False for key in names})
        self.store.save(p)
        self.assertEqual(self.store.load(), p)

    def test_invalid_values_and_unknown_fields_rejected(self):
        for changes in ({"search_provider": "unknown"}, {"font_size": 8}, {"font_size": True}, {"accent": "red"}, {"theme": "blue"}, {"show_home": 1}, {"language": "xx"}, {"startup_mode": "resume"}, {"startup_url": "file:///secret"}, {"font_family": "x'; color: red"}, {"font_weight": 401}, {"font_weight": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError): Preferences().updated(**changes)
        self.path.parent.mkdir()
        for data in ({"theme": "dark", "future": 1}, {"font_size": 100}, ["dark"]):
            with self.subTest(data=data):
                self.path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(ValueError): self.store.load()

    def test_failed_replace_preserves_original_and_cleans_temp(self):
        self.store.save(Preferences())
        original = self.path.read_bytes()
        with patch("parware.preferences.os.replace", side_effect=OSError("disk failure")):
            with self.assertRaises(OSError): self.store.save(Preferences(theme="light"))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.glob(".preferences-*.tmp")), [])

    def test_corrupt_data_not_overwritten_by_load(self):
        self.path.parent.mkdir()
        self.path.write_text("{bad", encoding="utf-8")
        with self.assertRaises(ValueError): self.store.load()
        self.assertEqual(self.path.read_text(), "{bad")

    def test_theme_tokens_density_and_shape(self):
        p = Preferences(theme="light", accent="#123456", density="compact", tab_shape="square", font_size=14)
        css = stylesheet(from_preferences(p.validate()))
        for token in ("#f4f5fa", "#123456", "14pt", "font-weight: 700", "border-radius: 0px", "padding: 5px 16px"):
            self.assertIn(token, css)
        self.assertIn("padding: 13px 16px", stylesheet(from_preferences(Preferences(density="spacious"))))

    def test_localization_and_arbitrary_status_text(self):
        self.assertEqual(tr("ar", "Back"), "رجوع")
        self.assertEqual(tr("en", "Back"), "Back")
        self.assertEqual(tr("ar", "{untrusted}"), "{untrusted}")
        self.assertIn("hello", tr("ar", "Preferences could not be saved: {error}", error="hello"))

    def test_system_theme_and_font_preferences(self):
        p = Preferences().updated(theme="system", font_family="Arial", font_weight=400)
        self.store.save(p)
        self.assertEqual(self.store.load(), p)
        self.assertIn("#f4f5fa", stylesheet(from_preferences(p, system_dark=False)))
        self.assertIn("#101117", stylesheet(from_preferences(p, system_dark=True)))
        self.assertIn("font-family: 'Arial'", stylesheet(from_preferences(p)))
        self.assertIn("font-weight: 400", stylesheet(from_preferences(p)))
