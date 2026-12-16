#!/usr/bin/env python3
"""Check Windows prerequisites and inspect build artifacts without loading them.

Default mode permits a not-yet-configured build and missing DLL. Use
--require-built after compiling/copying to make those artifact checks required.
Neither mode compiles code or proves DLL/runtime compatibility.
"""
from __future__ import annotations

import argparse
import importlib
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[1]
SDK_INTERFACES = ("ICoreWebView2_9", "ICoreWebView2_13", "ICoreWebView2Profile2",
                  "ICoreWebView2PermissionRequestedEventArgs3")
MIN_CMAKE = (3, 21)


def check_sdk(root: str | None, architecture: str) -> tuple[bool, str]:
    if not root:
        return False, "Set WEBVIEW2_SDK_DIR to the extracted Microsoft.Web.WebView2 NuGet package root."
    base = Path(root)
    include = base / "build" / "native" / "include" / "WebView2.h"
    loader = base / "build" / "native" / architecture / "WebView2LoaderStatic.lib"
    missing = [str(p) for p in (include, loader) if not p.is_file()]
    if missing:
        return False, "Missing: " + ", ".join(missing) + "; extract the official SDK package and point to its root."
    try:
        header = include.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return False, f"Cannot read SDK header: {exc}"
    missing_interfaces = [name for name in SDK_INTERFACES if name not in header]
    if missing_interfaces:
        return False, "SDK header lacks required interfaces: " + ", ".join(missing_interfaces) + "; install a newer stable SDK."
    return True, f"Header and {architecture} static loader found at {base}; compatibility/linking not verified."


def runtime_installed() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Requires Windows; runtime detection was not performed."
    import winreg
    client = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    incomplete = False
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(hive, client, 0, winreg.KEY_READ | view) as key:
                    version, _ = winreg.QueryValueEx(key, "pv")
                    if isinstance(version, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", version, re.ASCII) and any(int(part) for part in version.split(".")):
                        return True, f"Evergreen registration {version}; runtime loading not tested."
                    incomplete = True
            except FileNotFoundError:
                pass
            except OSError:
                incomplete = True
    reason = "Registry access incomplete" if incomplete else "Evergreen registration not found"
    return False, reason + "; install/check the WebView2 Evergreen Runtime. Fixed-version runtimes are not detected."


def check_cmake() -> tuple[bool, str]:
    path = shutil.which("cmake")
    if not path:
        return False, "cmake not found on PATH; activate the environment or install CMake 3.21+ and add it to PATH."
    try:
        result = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=5, check=True)
        first = result.stdout.splitlines()[0]
        match = re.search(r"\b(\d+)\.(\d+)(?:\.\d+)?", first)
        if not match:
            raise ValueError("unrecognized version output")
        version = tuple(int(part) for part in match.groups())
    except (OSError, subprocess.SubprocessError, IndexError, ValueError) as exc:
        return False, f"Cannot determine CMake version at {path}: {exc}"
    if version < MIN_CMAKE:
        return False, f"{first}; install CMake 3.21 or newer."
    return True, f"{first} ({path}); this does not configure or compile the project."


def check_qt() -> tuple[bool, str]:
    try:
        pyside = importlib.import_module("PySide6")
        importlib.import_module("shiboken6")
        for module in ("PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets"):
            importlib.import_module(module)
        version = pyside.__version__
        parts = version.split(".")
        if len(parts) < 2 or (int(parts[0]), int(parts[1])) < (6, 8) or int(parts[0]) >= 7:
            return False, f"PySide6 {version} does not satisfy >=6.8,<7; run python -m pip install -r requirements.txt."
        return True, f"PySide6 {version}, Qt Core/Gui/Widgets and shiboken6 import successfully."
    except (ImportError, OSError, AttributeError, ValueError) as exc:
        return False, f"Qt dependency import failed: {exc}; activate the venv and run python -m pip install -r requirements.txt; if installed, check OS/VC++ runtime dependencies."


def check_compiler() -> tuple[bool, str]:
    path = shutil.which("cl")
    if not path:
        return False, "cl not found on PATH; install VS 2022 Desktop development with C++ and use its x64 Native Tools Command Prompt."
    target = os.environ.get("VSCMD_ARG_TGT_ARCH", "")
    if target and target.lower() != "x64":
        return False, f"cl found at {path}, but VSCMD_ARG_TGT_ARCH={target}; open the x64 Native Tools prompt."
    return True, f"cl found at {path}; target={target or 'not reported'}. Compiler functionality is not tested."


def collect_checks() -> list[tuple[str, bool, str]]:
    tag = sysconfig.get_platform().lower()
    pointer_bits = struct.calcsize("P") * 8
    checks = [
        ("Windows", sys.platform == "win32", f"{platform.platform()}; Windows 10/11 x64 required."),
        ("Python 3.13", sys.version_info[:2] == (3, 13), f"{sys.version.split()[0]}; install x64 Python 3.13 and recreate the venv if needed."),
        ("Windows x64 Python", sys.platform == "win32" and tag == "win-amd64" and pointer_bits == 64,
         f"platform={tag}, pointer bits={pointer_bits}; use x64 Python 3.13."),
    ]
    for name, result in (("PySide6 Qt Widgets", check_qt()), ("CMake", check_cmake()),
                         ("MSVC compiler", check_compiler()),
                         ("WebView2 SDK", check_sdk(os.environ.get("WEBVIEW2_SDK_DIR"), "x64")),
                         ("WebView2 Runtime", runtime_installed())):
        checks.append((name, *result))
    return checks


def inspect_cache(build_dir: Path, source_dir: Path) -> tuple[bool, str]:
    cache = build_dir / "CMakeCache.txt"
    if not cache.is_file():
        return False, f"No CMake cache at {cache}; configure with cmake -S native -B build\\native -G \"Visual Studio 17 2022\" -A x64."
    try:
        lines = cache.read_text(encoding="utf-8", errors="replace").splitlines()
        values = dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith(("#", "//")))
        generator = values.get("CMAKE_GENERATOR:INTERNAL", "")
        architecture = values.get("CMAKE_GENERATOR_PLATFORM:INTERNAL", "")
        source = values.get("CMAKE_HOME_DIRECTORY:INTERNAL", "")
        if generator != "Visual Studio 17 2022" or architecture.lower() != "x64" or not source:
            return False, f"Unexpected cache generator={generator!r}, platform={architecture!r}, source={source!r}; use a fresh build directory."
        if os.path.normcase(os.path.abspath(source)) != os.path.normcase(os.path.abspath(str(source_dir))):
            return False, f"CMake cache points to {source}, not {source_dir}; use a fresh build directory."
        return True, f"CMake cache uses {generator}, {architecture}, source {source}; configuration is not compilation."
    except (OSError, ValueError) as exc:
        return False, f"Cannot inspect CMake cache: {exc}"


def inspect_dll(path: Path) -> tuple[bool, str]:
    if not path.is_file():
        return False, f"{path} not found; after building Release, copy build\\native\\Release\\parware_webview2.dll to parware\\."
    try:
        with path.open("rb") as file:
            head = file.read(64)
            if len(head) != 64 or head[:2] != b"MZ":
                raise ValueError("not a PE file")
            offset = struct.unpack_from("<I", head, 0x3c)[0]
            if offset < 64 or offset > 16 * 1024 * 1024:
                raise ValueError("invalid PE header offset")
            file.seek(offset)
            pe = file.read(24)
            if len(pe) != 24 or pe[:4] != b"PE\0\0":
                raise ValueError("invalid PE signature")
            machine, = struct.unpack_from("<H", pe, 4)
            characteristics, = struct.unpack_from("<H", pe, 22)
            if machine != 0x8664 or not characteristics & 0x2000:
                raise ValueError(f"expected x64 DLL (machine=0x{machine:04X}, characteristics=0x{characteristics:04X})")
    except (OSError, ValueError, struct.error) as exc:
        return False, f"Cannot verify DLL header at {path}: {exc}; rebuild and copy the x64 DLL."
    return True, f"x64 PE DLL header found at {path}; exports, dependencies, freshness and loading are not verified."


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-built", action="store_true", help="Require a matching CMake cache and an x64 DLL header after building.")
    args = parser.parse_args(argv)
    checks = collect_checks()
    for name, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    artifacts = [("Native CMake cache", *inspect_cache(ROOT / "build" / "native", ROOT / "native")),
                 ("Native DLL", *inspect_dll(ROOT / "parware" / "parware_webview2.dll"))]
    for name, ok, detail in artifacts:
        label = "PASS" if ok else ("FAIL" if args.require_built else "INFO")
        print(f"[{label}] {name}: {detail}")
    sdk = os.environ.get("WindowsSdkDir")
    print(f"[INFO] Windows SDK: WindowsSdkDir={sdk or 'not set'}; SDK header/linker availability is not verified.")
    print("\nNo native build, DLL load, WebView2 initialization or navigation was performed by this checker.")
    return 0 if all(ok for _, ok, _ in checks) and (not args.require_built or all(ok for _, ok, _ in artifacts)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
