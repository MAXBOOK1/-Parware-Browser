"""Collect diagnostics without assuming that Qt WebEngine can be imported."""

import importlib.metadata
import platform
import struct
import sys
from pathlib import Path

PACKAGES = ("PySide6", "PySide6-WebEngine", "PySide6-Addons", "PySide6-Essentials", "PySide6-Pdf", "shiboken6")


def collect_diagnostics():
    result = {
        "python": sys.version,
        "python_implementation": platform.python_implementation(),
        "python_bits": struct.calcsize("P") * 8,
        "gil_enabled": getattr(sys, "_is_gil_enabled", lambda: "unknown")(),
        "platform": platform.platform(),
        "packages": {},
        "qt": None,
        "webengine": None,
        "chromium": None,
        "chromium_security_patch": None,
        "qt_paths": {},
        "errors": [],
    }
    for name in PACKAGES:
        try:
            result["packages"][name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            result["packages"][name] = None
            result["errors"].append(f"Package not installed: {name}")
    try:
        from PySide6.QtCore import QLibraryInfo, qVersion
        result["qt"] = qVersion()
        for name in ("LibraryExecutablesPath", "DataPath", "TranslationsPath", "PluginsPath"):
            path = QLibraryInfo.path(getattr(QLibraryInfo.LibraryPath, name))
            result["qt_paths"][name] = {"path": path, "exists": Path(path).exists()}
    except (ImportError, OSError) as exc:
        result["errors"].append(f"QtCore import failed: {exc}")
    try:
        from PySide6.QtWebEngineCore import (
            qWebEngineVersion, qWebEngineChromiumVersion,
            qWebEngineChromiumSecurityPatchVersion,
        )
        result["webengine"] = qWebEngineVersion()
        result["chromium"] = qWebEngineChromiumVersion()
        result["chromium_security_patch"] = qWebEngineChromiumSecurityPatchVersion()
    except (ImportError, OSError) as exc:
        result["errors"].append(f"WebEngine import failed: {exc}")
    return result
