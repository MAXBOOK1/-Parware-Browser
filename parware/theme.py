"""Validated theme tokens and QSS for browser chrome."""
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
    font_weight: int = 700
    density: str = "comfortable"
    tab_shape: str = "rounded"


def from_preferences(p, system_dark=True):
    dark = p.theme == "dark" or (p.theme == "system" and system_dark)
    colors = ("#101117", "#1b1d27", "#343746", "#f4f4fa", "#a6a9bb") if dark else (
        "#f4f5fa", "#ffffff", "#d4d8e4", "#1b2030", "#657086")
    return Theme(*colors, accent=p.accent, font_size=p.font_size, font_family=p.font_family, font_weight=p.font_weight, density=p.density, tab_shape=p.tab_shape)


def stylesheet(t: Theme) -> str:
    padding, spacing = {"compact": (5, 3), "comfortable": (9, 6), "spacious": (13, 9)}[t.density]
    radius = 8 if t.tab_shape == "rounded" else 0
    return f"""
    QWidget {{ background-color: {t.background}; color: {t.foreground}; font-family: '{t.font_family}'; font-size: {t.font_size}pt; font-weight: {t.font_weight}; }}
    QToolBar {{ background: {t.surface}; border: 0; border-bottom: 1px solid {t.border}; spacing: {spacing}px; padding: {padding}px; }}
    QToolButton, QPushButton {{ background: transparent; border: 1px solid transparent; border-radius: 7px; min-height: 30px; padding: 3px 9px; }}
    QPushButton {{ border-color: {t.border}; background: {t.surface}; }}
    QToolButton:hover, QPushButton:hover {{ background: {t.border}; }}
    QToolButton:pressed, QPushButton:pressed {{ border-color: {t.accent}; }}
    QToolButton:disabled, QPushButton:disabled {{ color: {t.muted}; }}
    QToolButton:focus, QPushButton:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {t.accent}; }}
    QLineEdit, QComboBox, QSpinBox, QListWidget {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px; padding: 6px 10px; selection-background-color: {t.accent}; }}
    QTabWidget::pane {{ border: 0; background: {t.background}; }}
    QTabBar::tab {{ background: {t.background}; border: 1px solid transparent; border-radius: {radius}px; padding: {padding}px 16px; margin: 3px 2px; color: {t.muted}; min-width: 90px; }}
    QTabBar::tab:hover {{ background: {t.border}; color: {t.foreground}; }}
    QTabBar::tab:selected {{ background: {t.surface}; color: {t.foreground}; border-bottom: 2px solid {t.accent}; }}
    QStatusBar {{ background: {t.surface}; color: {t.muted}; }}
    QCheckBox {{ spacing: 8px; }}
    QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {t.border}; border-radius: 3px; background: {t.surface}; }}
    QCheckBox::indicator:checked {{ background: {t.accent}; }}
    QWidget#homePage {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t.background}, stop:0.70 {t.surface}, stop:1 {t.accent}); }}
    QWidget#homePage QLabel, QWidget#homePage QWidget {{ background: transparent; }}
    QLabel#homeBrand {{ font-size: {t.font_size + 22}pt; color: {t.foreground}; font-weight: 800; }}
    QLabel#homeTagline {{ color: {t.muted}; }}
    QLineEdit#homeSearch {{ background: {t.surface}; border: 1px solid {t.accent}; border-radius: 16px; padding: 12px 18px; }}
    QPushButton#shortcutButton {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 12px; padding: 14px; }}
    QPushButton#shortcutButton:hover {{ border: 1px solid {t.accent}; }}
    QLabel#settingsHeading {{ font-size: {t.font_size + 7}pt; font-weight: 800; }}
    QLabel#settingsSection {{ font-size: {t.font_size + 5}pt; font-weight: 800; padding: 10px 0px; }}
    QListWidget#settingsSidebar {{ border: 0; background: {t.surface}; padding: 8px; }}
    QListWidget#settingsSidebar::item {{ border-radius: 7px; padding: 9px; }}
    QListWidget#settingsSidebar::item:selected {{ background: {t.accent}; color: #101117; }}
    QToolTip {{ color: {t.foreground}; background: {t.surface}; border: 1px solid {t.border}; }}
    """
