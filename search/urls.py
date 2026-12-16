"""Conservative URL normalization: do not reorder or strip meaningful queries."""
import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit


def normalize_url(url):
    if not isinstance(url, str) or len(url) > 8192 or '\\' in url or any(c.isspace() or ord(c) < 32 for c in url): return None
    try:
        p = urlsplit(url)
        if p.scheme.lower() not in ('http', 'https') or not p.hostname or p.username is not None or p.password is not None: return None
        host = p.hostname.encode('idna').decode('ascii').lower()
        if ':' in host:
            ipaddress.IPv6Address(host)
            host = '[' + host + ']'
        elif not re.fullmatch(r'[a-z0-9.-]+', host) or '..' in host or host.startswith('.'):
            return None
        port = p.port
        if port == 0: return None
        netloc = host + (f':{port}' if port and port != (443 if p.scheme.lower() == 'https' else 80) else '')
        return urlunsplit((p.scheme.lower(), netloc, p.path or '/', p.query, ''))
    except (ValueError, UnicodeError):
        return None


def origin(url):
    p = urlsplit(url)
    return f'{p.scheme}://{p.netloc}'
