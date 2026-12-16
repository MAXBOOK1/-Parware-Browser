"""Validated, atomic, per-user UI preferences. No Qt dependency."""
from dataclasses import asdict, dataclass, fields, replace
import json
import os
from pathlib import Path
import re
import tempfile

from .storage import validate_url


@dataclass(frozen=True)
class Preferences:
    startup_mode: str = "newtab"
    search_provider: str = "parware"
    startup_url: str = "https://www.bing.com/"
    theme: str = "dark"
    accent: str = "#9d8aff"
    language: str = "en"
    toolbar_position: str = "top"
    tab_position: str = "top"
    tab_shape: str = "rounded"
    density: str = "comfortable"
    font_size: int = 10
    font_family: str = "Segoe UI"
    font_weight: int = 700
    show_back: bool = True
    show_forward: bool = True
    show_reload: bool = True
    show_home: bool = True
    show_bookmark: bool = True
    show_bookmarks: bool = True
    show_bookmark_bar: bool = False
    show_history: bool = True

    def validate(self):
        choices = {"search_provider": ("parware", "bing"), "startup_mode": ("newtab", "specific", "restore"), "theme": ("dark", "light", "system"), "language": ("en", "ar"),
                   "toolbar_position": ("top", "bottom"), "tab_position": ("top", "bottom"),
                   "tab_shape": ("rounded", "square"), "density": ("compact", "comfortable", "spacious")}
        for name, allowed in choices.items():
            if getattr(self, name) not in allowed:
                raise ValueError(f"Invalid preference: {name}")
        if not isinstance(self.startup_url, str):
            raise ValueError("Invalid preference: startup_url")
        try:
            if validate_url(self.startup_url) != self.startup_url:
                raise ValueError("URL must not have surrounding whitespace")
        except ValueError as exc:
            raise ValueError("Invalid preference: startup_url") from exc
        if not isinstance(self.accent, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", self.accent):
            raise ValueError("Invalid preference: accent")
        if type(self.font_size) is not int or not 9 <= self.font_size <= 16:
            raise ValueError("Invalid preference: font_size")
        if (not isinstance(self.font_family, str) or not self.font_family.strip() or len(self.font_family) > 128
                or any(c in self.font_family for c in "{};\\\"'") or any(ord(c) < 32 for c in self.font_family)):
            raise ValueError("Invalid preference: font_family")
        if type(self.font_weight) is not int or self.font_weight not in (400, 600, 700, 800):
            raise ValueError("Invalid preference: font_weight")
        for field in fields(self):
            if field.name.startswith("show_") and type(getattr(self, field.name)) is not bool:
                raise ValueError(f"Invalid preference: {field.name}")
        return self

    def updated(self, **changes):
        return replace(self, **changes).validate()


class PreferenceStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self):
        try:
            with self.path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return Preferences()
        if not isinstance(data, dict):
            raise ValueError("Preferences must be a JSON object.")
        valid = {field.name for field in fields(Preferences)}
        # Unknown fields may belong to a newer version; never silently erase them.
        if data.keys() - valid:
            raise ValueError("Preferences contain unknown fields.")
        try:
            return Preferences(**data).validate()
        except TypeError as exc:
            raise ValueError("Invalid preferences.") from exc

    def save(self, preferences: Preferences):
        preferences.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             prefix=".preferences-", suffix=".tmp", delete=False) as f:
                tmp = Path(f.name)
                json.dump(asdict(preferences), f, ensure_ascii=False, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        finally:
            if tmp is not None and tmp.exists():
                tmp.unlink()
