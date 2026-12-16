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
            from tools.check_environment import SDK_INTERFACES
            (native / "include" / "WebView2.h").write_text("\n".join(SDK_INTERFACES), encoding="utf-8")
            self.assertFalse(check_sdk(directory, "x64")[0])
            (native / "x64").mkdir()
            (native / "x64" / "WebView2LoaderStatic.lib").touch()
            self.assertTrue(check_sdk(directory, "x64")[0])
            self.assertFalse(check_sdk(directory, "arm64")[0])

    def test_sdk_rejects_old_header_even_with_loader(self):
        from tools.check_environment import SDK_INTERFACES
        with tempfile.TemporaryDirectory() as directory:
            native = Path(directory) / "build" / "native"
            (native / "include").mkdir(parents=True)
            (native / "x64").mkdir()
            (native / "include" / "WebView2.h").write_text(SDK_INTERFACES[0], encoding="utf-8")
            (native / "x64" / "WebView2LoaderStatic.lib").touch()
            ok, detail = check_sdk(directory, "x64")
            self.assertFalse(ok)
            self.assertIn("ICoreWebView2PermissionRequestedEventArgs3", detail)

    def test_build_cache_requires_expected_generator_architecture_and_source(self):
        from tools.check_environment import inspect_cache
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "native"; build = root / "build"
            build.mkdir(); source.mkdir()
            self.assertFalse(inspect_cache(build, source)[0])
            cache = build / "CMakeCache.txt"
            def write(platform):
                cache.write_text(f"CMAKE_GENERATOR:INTERNAL=Visual Studio 17 2022\nCMAKE_GENERATOR_PLATFORM:INTERNAL={platform}\nCMAKE_HOME_DIRECTORY:INTERNAL={source}\n", encoding="utf-8")
            write("ARM64")
            self.assertFalse(inspect_cache(build, source)[0])
            write("x64")
            self.assertTrue(inspect_cache(build, source)[0])
            self.assertFalse(inspect_cache(build, root / "other")[0])

    def test_pe_header_check_does_not_treat_arbitrary_file_as_dll(self):
        import struct
        from tools.check_environment import inspect_dll
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "parware_webview2.dll"
            self.assertFalse(inspect_dll(path)[0])
            path.write_bytes(b"not a dll")
            self.assertFalse(inspect_dll(path)[0])
            image = bytearray(88); image[0:2] = b"MZ"
            struct.pack_into("<I", image, 0x3c, 64)
            image[64:68] = b"PE\0\0"
            struct.pack_into("<H", image, 68, 0x8664)
            struct.pack_into("<H", image, 86, 0x2000)
            path.write_bytes(image)
            ok, detail = inspect_dll(path)
            self.assertTrue(ok)
            self.assertIn("loading are not verified", detail)
            struct.pack_into("<H", image, 68, 0xAA64)
            path.write_bytes(image)
            self.assertFalse(inspect_dll(path)[0])

    def test_require_built_is_separate_from_prerequisite_mode(self):
        import contextlib
        import io
        from tools import check_environment as checker
        with patch.object(checker, "collect_checks", return_value=[("prerequisite", True, "ok")]), \
             patch.object(checker, "inspect_cache", return_value=(False, "not configured")), \
             patch.object(checker, "inspect_dll", return_value=(False, "not built")), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(checker.main([]), 0)
            self.assertIn("[INFO] Native DLL", out.getvalue())
            self.assertEqual(checker.main(["--require-built"]), 1)
            self.assertIn("[FAIL] Native DLL", out.getvalue())

    def test_runtime_probe_uses_documented_client_id(self):
        import sys
        import types
        from tools import check_environment as checker
        paths = []
        fake = types.SimpleNamespace(HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=2,
            KEY_WOW64_32KEY=4, KEY_WOW64_64KEY=8, KEY_READ=16)
        def open_key(_hive, path, *_args):
            paths.append(path)
            raise FileNotFoundError()
        fake.OpenKey = open_key
        with patch.object(checker.sys, "platform", "win32"), patch.dict(sys.modules, {"winreg": fake}):
            ok, _ = checker.runtime_installed()
        self.assertFalse(ok)
        self.assertEqual(len(paths), 4)
        self.assertTrue(all("{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" in path for path in paths))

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
