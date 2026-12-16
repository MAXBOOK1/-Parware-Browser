"""Interpret address-bar input without executing arbitrary URL schemes."""
import ipaddress
from urllib.parse import quote_plus, urlsplit, urlencode


PARWARE_SEARCH_ORIGIN = "http://127.0.0.1:8000/"


def search_url(text: str, provider: str, language: str) -> str:
    if provider == "parware":
        if len(text) > 500:
            raise ValueError("Search terms must be 500 characters or fewer.")
        if language not in ("en", "ar"):
            raise ValueError("Invalid search language.")
        return PARWARE_SEARCH_ORIGIN + "?" + urlencode({"q": text, "lang": language})
    if provider == "bing":
        return "https://www.bing.com/search?q=" + quote_plus(text)
    raise ValueError("Invalid search provider.")


def is_parware_search_url(value: str) -> bool:
    try:
        parts = urlsplit(value)
        return (parts.scheme == "http" and parts.hostname == "127.0.0.1" and parts.port == 8000
                and parts.username is None and parts.password is None and parts.path in ("", "/"))
    except (ValueError, TypeError):
        return False


def resolve_address(value: str, provider: str = "parware", language: str = "en") -> str:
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
        return search_url(text, provider, language)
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
    return search_url(text, provider, language)
