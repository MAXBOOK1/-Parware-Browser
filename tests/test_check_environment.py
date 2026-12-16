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


    def test_checker_requires_x64_python_and_x64_sdk(self):
        from types import SimpleNamespace
        from tools import check_environment as checker
        with patch.object(checker.sys, "platform", "win32"), \
             patch.object(checker.sysconfig, "get_platform", return_value="win-arm64"), \
             patch.object(checker.struct, "calcsize", return_value=8), \
             patch.object(checker.platform, "platform", return_value="Windows ARM64"), \
             patch.object(checker.importlib, "import_module", return_value=SimpleNamespace(__version__="6.8")), \
             patch.object(checker, "runtime_installed", return_value=(True, "test")), \
             patch.object(checker, "check_sdk", return_value=(True, "test")) as sdk:
            results = {name: ok for name, ok, _ in checker.collect_checks()}
        self.assertFalse(results["Windows x64 Python"])
        self.assertEqual(sdk.call_args.args[1], "x64")


if __name__ == "__main__":
    unittest.main()
