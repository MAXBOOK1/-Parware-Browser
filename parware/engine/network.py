"""Interpret WebView2 top-level navigation errors without probing the network.

These are runtime-reported statuses, not a general connectivity or security
assessment. Unknown future values remain visible numerically.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class NavigationFailure:
    category: str
    description: str


_ERRORS = {
    1: NavigationFailure("certificate", "Certificate does not match the address"),
    2: NavigationFailure("certificate", "Certificate expired"),
    3: NavigationFailure("certificate", "Client certificate contains errors"),
    4: NavigationFailure("certificate", "Certificate revoked"),
    5: NavigationFailure("certificate", "Certificate is invalid"),
    6: NavigationFailure("network", "Server unreachable"),
    7: NavigationFailure("network", "Connection timed out"),
    8: NavigationFailure("network", "Invalid server response"),
    9: NavigationFailure("network", "Connection aborted"),
    10: NavigationFailure("network", "Connection reset"),
    11: NavigationFailure("network", "Connection lost"),
    12: NavigationFailure("network", "Cannot connect"),
    13: NavigationFailure("network", "Host name could not be resolved"),
    14: NavigationFailure("canceled", "Navigation canceled"),
    15: NavigationFailure("redirect", "Redirect failed"),
    16: NavigationFailure("unknown", "Unexpected error"),
    17: NavigationFailure("authentication", "Authentication required"),
    18: NavigationFailure("authentication", "Proxy authentication required"),
}


def navigation_failure(code: int) -> NavigationFailure:
    return _ERRORS.get(code, NavigationFailure("unknown", "Unknown navigation error"))
