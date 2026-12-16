"""robots.txt group matching, longest path rule, wildcard and end anchor."""
import math
import re
from urllib.parse import quote, urlsplit


class Robots:
    def __init__(self, text, agent='ParwareBot'):
        groups = []; agents = []; rules = []; delay = None; rate = None; rules_started = False
        def finish():
            if agents: groups.append((agents[:], rules[:], delay, rate))
        for line in text.lstrip('\ufeff').splitlines():
            line = line.split('#', 1)[0].strip()
            if ':' not in line: continue
            key, value = (x.strip() for x in line.split(':', 1)); key = key.lower()
            if key == 'user-agent':
                if rules_started:
                    finish(); agents, rules, delay, rate, rules_started = [], [], None, None, False
                agents.append(value.lower())
            elif agents and key in ('allow', 'disallow'):
                rules_started = True
                if value: rules.append((key == 'allow', value))
            elif agents and key in ('crawl-delay', 'request-rate'):
                rules_started = True
                try:
                    if key == 'crawl-delay':
                        parsed = float(value)
                        delay = max(0, parsed) if math.isfinite(parsed) else 3601
                    else:
                        count, seconds = map(int, value.split('/'))
                        if count > 0 and seconds > 0: rate = seconds / count
                except ValueError: pass
        finish()
        agent = agent.lower()
        matches = [(max((len(a) if a != '*' and a in agent else 0 if a == '*' else -1) for a in a), r, d, rate) for a, r, d, rate in groups]
        best = max((m[0] for m in matches), default=-1)
        selected = [m for m in matches if m[0] == best and best >= 0]
        self.rules = [r for _, rules, _, _ in selected for r in rules]
        self.delay = max([v for _, _, d, rate in selected for v in (d, rate) if v is not None] or [0])

    def can_fetch(self, url):
        p = urlsplit(url); target = encoded((p.path or '/') + ('?' + p.query if p.query else ''))
        matches = []
        for allow, pattern in self.rules:
            anchor = pattern.endswith('$'); raw = encoded(pattern[:-1] if anchor else pattern)
            regex = '^' + re.escape(raw).replace(r'\*', '.*') + ('$' if anchor else '')
            if re.search(regex, target): matches.append((len(raw.replace('*', '')), allow))
        return max(matches, default=(0, True))[1]


def encoded(value):
    """Normalize percent escapes without decoding reserved URL characters."""
    value = quote(value, safe="/%?&=;:@!$'()+,*~-._")
    def escape(match):
        octet = int(match.group()[1:], 16)
        char = chr(octet)
        return char if char.isascii() and (char.isalnum() or char in '-._~') else f'%{octet:02X}'
    return re.sub(r'%[0-9a-fA-F]{2}', escape, value)
