"""Live, persisted appearance controls."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QFormLayout,
                               QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)
from .i18n import tr
from .preferences import Preferences


class CustomizationDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.browser_window = window
        self.setMinimumWidth(460)
        self.setLayoutDirection(window.layoutDirection())
        shell = QVBoxLayout(self)
        scroll = QScrollArea(self); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        shell.addWidget(scroll)
        body = QWidget(scroll); scroll.setWidget(body)
        outer = QVBoxLayout(body)
        self.heading = QLabel(self); outer.addWidget(self.heading)
        self.subtitle = QLabel(self); outer.addWidget(self.subtitle)
        self.feedback = QLabel(self); self.feedback.setWordWrap(True); outer.addWidget(self.feedback)
        self.form = QFormLayout(); outer.addLayout(self.form)
        self.combos = {}
        self.combo_choices = {
            "startup_mode": (("newtab", "New tab"), ("specific", "Specific page"), ("restore", "Restore previous session")),
            "theme": (("dark", "Dark"), ("light", "Light")),
            "language": (("en", "English"), ("ar", "Arabic")),
            "toolbar_position": (("top", "Top"), ("bottom", "Bottom")),
            "tab_position": (("top", "Top"), ("bottom", "Bottom")),
            "tab_shape": (("rounded", "Rounded"), ("square", "Square")),
            "density": (("compact", "Compact"), ("comfortable", "Comfortable"), ("spacious", "Spacious")),
        }
        self.labels = {}
        for key in self.combo_choices:
            combo = QComboBox(self); self.combos[key] = combo
            label = QLabel(self); label.setBuddy(combo); self.labels[key] = label
            self.form.addRow(label, combo)
            combo.currentIndexChanged.connect(lambda _index, k=key: self.change(k, self.combos[k].currentData()))
        self.size = QSpinBox(self); self.size.setRange(9, 16)
        self.size.valueChanged.connect(lambda value: self.change("font_size", value))
        self.labels["font_size"] = QLabel(self); self.labels["font_size"].setBuddy(self.size); self.form.addRow(self.labels["font_size"], self.size)
        self.color = QPushButton(self); self.color.clicked.connect(self.choose_color)
        self.labels["accent"] = QLabel(self); self.labels["accent"].setBuddy(self.color); self.form.addRow(self.labels["accent"], self.color)
        self.startup_url = QLineEdit(self); self.startup_url.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.startup_url.returnPressed.connect(self.save_startup_url)
        self.startup_save = QPushButton(self); self.startup_save.clicked.connect(self.save_startup_url)
        url_row = QHBoxLayout(); url_row.addWidget(self.startup_url); url_row.addWidget(self.startup_save)
        self.labels["startup_url"] = QLabel(self); self.labels["startup_url"].setBuddy(self.startup_url)
        self.form.addRow(self.labels["startup_url"], url_row)
        self.group = QGroupBox(self); outer.addWidget(self.group)
        group_layout = QVBoxLayout(self.group)
        self.checks = {}
        for key in ("back", "forward", "reload", "home", "bookmark", "bookmarks", "history"):
            checkbox = QCheckBox(self.group); self.checks[key] = checkbox
            checkbox.toggled.connect(lambda value, k=key: self.change("show_" + k, value))
            group_layout.addWidget(checkbox)
        row = QHBoxLayout(); outer.addLayout(row)
        self.reset = QPushButton(self); self.reset.clicked.connect(self.reset_settings); row.addWidget(self.reset)
        row.addStretch()
        self.close_button = QPushButton(self); self.close_button.clicked.connect(self.accept); row.addWidget(self.close_button)
        self.retranslate()
        self.sync()

    def t(self, text): return tr(self.browser_window.preferences.language, text)

    def retranslate(self):
        self.setLayoutDirection(self.browser_window.layoutDirection())
        self.setWindowTitle(self.t("Customize"))
        self.heading.setText(self.t("Appearance and layout"))
        self.subtitle.setText(self.t("Changes are saved immediately."))
        names = {"startup_mode": "On startup", "startup_url": "Startup page URL", "theme": "Theme", "language": "Language", "toolbar_position": "Toolbar position", "tab_position": "Tab position", "tab_shape": "Tab style", "density": "Interface density", "font_size": "Font size", "accent": "Accent color"}
        for key, text in names.items(): self.labels[key].setText(self.t(text))
        for key, combo in self.combos.items():
            combo.blockSignals(True)
            combo.clear()
            for value, name in self.combo_choices[key]: combo.addItem(self.t(name), value)
            combo.setCurrentIndex(combo.findData(getattr(self.browser_window.preferences, key)))
            combo.blockSignals(False)
        self.color.setText(self.t("Choose color…") + "  " + self.browser_window.preferences.accent.upper())
        self.group.setTitle(self.t("Toolbar buttons"))
        titles = {"back": "Back", "forward": "Forward", "reload": "Reload", "home": "Home", "bookmark": "Bookmark current page", "bookmarks": "Bookmarks", "history": "History"}
        for key, title in titles.items(): self.checks[key].setText(self.t(title))
        self.startup_save.setText(self.t("Save"))
        self.reset.setText(self.t("Reset to defaults")); self.close_button.setText(self.t("Close"))

    def sync(self):
        p = self.browser_window.preferences
        for key, combo in self.combos.items():
            combo.blockSignals(True); combo.setCurrentIndex(combo.findData(getattr(p, key))); combo.blockSignals(False)
        self.size.blockSignals(True); self.size.setValue(p.font_size); self.size.blockSignals(False)
        self.startup_url.setText(p.startup_url)
        for key, check in self.checks.items():
            check.blockSignals(True); check.setChecked(getattr(p, "show_" + key)); check.blockSignals(False)
        self.retranslate()

    def change(self, key, value):
        if value is None: return
        saved = self.browser_window.update_preferences(**{key: value})
        self.sync()
        self.feedback.setText(self.t("Saved") if saved else self.browser_window.statusBar().currentMessage())

    def save_startup_url(self):
        self.change("startup_url", self.startup_url.text().strip())

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.browser_window.preferences.accent), self, self.t("Accent color"))
        if color.isValid(): self.change("accent", color.name())

    def reset_settings(self):
        saved = self.browser_window.replace_preferences(Preferences())
        self.sync()
        self.feedback.setText(self.t("Saved") if saved else self.browser_window.statusBar().currentMessage())
