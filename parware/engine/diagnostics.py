"""Best-effort, read-only WebView2 Evergreen installation diagnostics.

A registry record is not proof that a runtime can be loaded. Fixed-version
runtimes are not found by this probe. No process, filesystem or network scan.
"""
from dataclasses import dataclass
import re
import sys

_CLIENT = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){3}\Z", re.ASCII)


@dataclass(frozen=True)
class RuntimeStatus:
    state: str  # registered, not_registered, or unknown; not a runtime health test
    version: str | None
    detail: str


def probe_evergreen(*, platform=None, registry=None) -> RuntimeStatus:
    if platform is None:
        platform = sys.platform
    if platform != "win32":
        return RuntimeStatus("unknown", None, "Registry probe requires Windows.")
    if registry is None:
        import winreg as registry
    incomplete = False
    for hive in (registry.HKEY_CURRENT_USER, registry.HKEY_LOCAL_MACHINE):
        for view in (registry.KEY_WOW64_32KEY, registry.KEY_WOW64_64KEY):
            try:
                with registry.OpenKey(hive, _CLIENT, 0, registry.KEY_READ | view) as key:
                    value, _ = registry.QueryValueEx(key, "pv")
                if isinstance(value, str) and _VERSION.fullmatch(value) and value != "0.0.0.0":
                    return RuntimeStatus("registered", value, "Evergreen registration found; runtime load not tested.")
                incomplete = True
            except FileNotFoundError:
                continue
            except OSError:
                incomplete = True
    if incomplete:
        return RuntimeStatus("unknown", None, "Registry probe incomplete or registration invalid; runtime load not tested.")
    return RuntimeStatus("not_registered", None, "Evergreen registration not found; fixed-version runtimes are not detected.")
