"""Opt-in, atomic restoration of top-level HTTP(S) tab URLs."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
from .storage import validate_url

MAX_TABS = 50


def tab_session_url(at_home, ready, initial_url, current_url, pending_url):
    """Return the intended top-level URL, not a WebView history or page snapshot."""
    if at_home:
        return initial_url if not ready else None
    return pending_url or current_url or None


@dataclass(frozen=True)
class Session:
    tabs: tuple[str | None, ...]
    selected: int

    def validate(self):
        if not isinstance(self.tabs, tuple) or not 1 <= len(self.tabs) <= MAX_TABS:
            raise ValueError("Invalid number of session tabs.")
        if type(self.selected) is not int or not 0 <= self.selected < len(self.tabs):
            raise ValueError("Invalid selected tab.")
        for url in self.tabs:
            if url is not None:
                if not isinstance(url, str) or len(url) > 8192 or validate_url(url) != url:
                    raise ValueError("Invalid session URL.")
        return self


class SessionStore:
    def __init__(self, path: Path): self.path = Path(path)

    def load(self):
        try:
            with self.path.open(encoding="utf-8") as file:
                data = json.load(file)
        except FileNotFoundError:
            return None
        if not isinstance(data, dict) or set(data) != {"version", "tabs", "selected"} or type(data["version"]) is not int or data["version"] != 1 or not isinstance(data["tabs"], list):
            raise ValueError("Invalid session format.")
        return Session(tuple(data["tabs"]), data["selected"]).validate()

    def save(self, session: Session):
        session.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, prefix=".session-", suffix=".tmp", delete=False) as file:
                tmp = Path(file.name)
                json.dump({"version": 1, "tabs": session.tabs, "selected": session.selected}, file)
                file.flush(); os.fsync(file.fileno())
            os.replace(tmp, self.path)
        finally:
            if tmp and tmp.exists(): tmp.unlink()

    def clear(self):
        self.path.unlink(missing_ok=True)
