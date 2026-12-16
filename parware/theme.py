"""Presentation tokens, isolated from browser and persistence logic.

Future customization may replace these tokens; no unimplemented settings are
exposed to users in this milestone.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    background: str = "#101117"
    surface: str = "#1b1d27"
    border: str = "#343746"
    foreground: str = "#f4f4fa"
    muted: str = "#a6a9bb"
    accent: str = "#9d8aff"
    font_family: str = "Segoe UI"
    font_size: int = 10


def stylesheet(t: Theme) -> str:
    return f"""
    QMainWindow, QWidget#browserRoot {{ background: {t.background}; color: {t.foreground}; }}
    QWidget {{ font-family: '{t.font_family}'; font-size: {t.font_size}pt; font-weight: 700; color: {t.foreground}; }}
    QToolBar {{ background: {t.surface}; border: 0; border-bottom: 1px solid {t.border}; spacing: 6px; padding: 10px; }}
    QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 7px; min-width: 35px; min-height: 32px; }}
    QToolButton:hover {{ background: {t.border}; }}
    QToolButton:pressed {{ background: {t.accent}; color: {t.background}; }}
    QToolButton:disabled {{ color: {t.muted}; }}
    QToolButton:focus, QLineEdit:focus {{ border: 1px solid {t.accent}; }}
    QLineEdit {{ background: {t.background}; border: 1px solid {t.border}; border-radius: 8px; padding: 8px 12px; selection-background-color: {t.accent}; }}
    QStatusBar {{ background: {t.surface}; color: {t.muted}; }}
    """
