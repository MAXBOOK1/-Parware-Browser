import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.check_environment import check_sdk, runtime_installed


class EnvironmentChecksTests(unittest.TestCase):
    def test_sdk_requires_directory(self):
        self.assertFalse(check_sdk(None, "x64")[0])

    def test_sdk_requires_header_and_architecture_specific_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            native = Path(directory) / "build" / "native"
            (native / "include").mkdir(parents=True)
            (native / "include" / "WebView2.h").touch()
            self.assertFalse(check_sdk(directory, "x64")[0])
            (native / "x64").mkdir()
            (native / "x64" / "WebView2LoaderStatic.lib").touch()
            self.assertTrue(check_sdk(directory, "x64")[0])
            self.assertFalse(check_sdk(directory, "arm64")[0])

    def test_runtime_detection_is_not_claimed_on_linux(self):
        with patch("sys.platform", "linux"):
            ok, detail = runtime_installed()
        self.assertFalse(ok)
        self.assertIn("not performed", detail)


if __name__ == "__main__":
    unittest.main()
