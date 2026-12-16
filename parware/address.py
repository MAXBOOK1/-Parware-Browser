"""Interpret address-bar input without executing arbitrary URL schemes."""
import ipaddress
from urllib.parse import quote_plus, urlsplit


def resolve_address(value: str) -> str:
    text = value.strip()
    if not text:
        raise ValueError("Enter a web address or search term.")
    if any(ord(c) < 32 for c in text):
        raise ValueError("Control characters are not allowed.")
    if text == "about:blank":
        return text
    if "://" in text:
        try:
            parts = urlsplit(text)
            if (parts.scheme.lower() not in ("http", "https") or not parts.hostname
                    or parts.username is not None or parts.password is not None
                    or any(c.isspace() for c in text)):
                raise ValueError("Only HTTP and HTTPS addresses are supported.")
            _ = parts.port
        except ValueError as exc:
            raise ValueError("Invalid or unsupported web address.") from exc
        return text
    if any(c.isspace() for c in text):
        return "https://www.bing.com/search?q=" + quote_plus(text)
    # A colon in a bare address may be a port, but never an arbitrary scheme.
    if ":" in text and not (text.startswith("[") or text.rsplit(":", 1)[-1].split("/", 1)[0].isdigit()):
        raise ValueError("Unsupported address scheme.")
    try:
        candidate = urlsplit("https://" + text)
        host = candidate.hostname or ""
        _ = candidate.port
        is_ip = False
        try:
            ipaddress.ip_address(host)
            is_ip = True
        except ValueError:
            pass
        if host and candidate.username is None and candidate.password is None and ("." in host or host.lower() == "localhost" or is_ip):
            return "https://" + text
    except ValueError as exc:
        raise ValueError("Invalid web address.") from exc
    return "https://www.bing.com/search?q=" + quote_plus(text)
