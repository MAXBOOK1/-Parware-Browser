#!/usr/bin/env python3
"""Check prerequisites for the Windows WebView2 development milestones.

WEBVIEW2_SDK_DIR must point to an extracted Microsoft.Web.WebView2 NuGet
package, not to the WebView2 runtime installation directory.
"""
from __future__ import annotations

import importlib
import os
from pathlib import Path
import platform
import shutil
import struct
import sys


def check_sdk(root: str | None, architecture: str) -> tuple[bool, str]:
    if not root:
        return False, "Set WEBVIEW2_SDK_DIR to the extracted Microsoft.Web.WebView2 NuGet package"
    base = Path(root)
    include = base / "build" / "native" / "include" / "WebView2.h"
    loader = base / "build" / "native" / architecture / "WebView2LoaderStatic.lib"
    missing = [str(p) for p in (include, loader) if not p.is_file()]
    return (False, "Missing: " + ", ".join(missing)) if missing else (True, str(base))


def runtime_installed() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Requires Windows; runtime detection was not performed"
    import winreg
    # Evergreen runtime client ID. Check both user and machine installations.
    client = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F1E7E747-6E0D-43D6-AF28-561729154AD1}"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(hive, client, 0, winreg.KEY_READ | view) as key:
                    version, _ = winreg.QueryValueEx(key, "pv")
                    if version and version != "0.0.0.0":
                        return True, "Evergreen runtime " + str(version)
            except OSError:
                pass
    return False, "Evergreen WebView2 Runtime not found in registry (fixed-version runtimes are not detected)"


def collect_checks() -> list[tuple[str, bool, str]]:
    checks = []
    checks.append(("Windows", sys.platform == "win32", platform.platform()))
    checks.append(("Python 3.13", sys.version_info[:2] == (3, 13), sys.version.split()[0]))
    try:
        pyside = importlib.import_module("PySide6")
        importlib.import_module("PySide6.QtWidgets")
        checks.append(("PySide6 Qt Widgets", True, pyside.__version__))
    except (ImportError, OSError) as exc:
        checks.append(("PySide6 Qt Widgets", False, str(exc)))
    for label, executable in (("CMake", "cmake"), ("MSVC compiler", "cl")):
        path = shutil.which(executable)
        checks.append((label, bool(path), path or f"{executable} not found on PATH"))
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else ("x64" if struct.calcsize("P") == 8 else "x86")
    ok, detail = check_sdk(os.environ.get("WEBVIEW2_SDK_DIR"), arch)
    checks.append(("WebView2 SDK", ok, detail))
    ok, detail = runtime_installed()
    checks.append(("WebView2 Runtime", ok, detail))
    return checks


def main() -> int:
    checks = collect_checks()
    for name, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    print("\nThis check does not build the bridge or verify WebView2 initialization or navigation.")
    return 0 if all(ok for _, ok, _ in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
