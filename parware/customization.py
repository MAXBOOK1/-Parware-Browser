"""Settings center backed by the browser's single validated preference store."""
import logging

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QFormLayout,
                               QFontComboBox, QFrame, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)
from .engine.diagnostics import probe_evergreen
from .i18n import tr
from .preferences import Preferences


CATEGORIES = (
    ("appearance", "Appearance and Customization"), ("startup", "Startup and Homepage"),
    ("tabs", "Tabs"), ("toolbar", "Toolbar"), ("fonts", "Fonts and Interface"),
    ("language", "Language"), ("privacy", "Privacy and Security"),
    ("permissions", "Site Permissions"), ("downloads", "Downloads"),
    ("history", "Browsing History"), ("bookmarks", "Bookmarks"),
    ("extensions", "Extensions"), ("performance", "Performance"),
    ("system", "System and Startup"), ("engine", "Parware Engine"),
    ("media", "Media and Casting"), ("about", "About Parware"),
)
SEARCH_TERMS = {
    "appearance": ("Theme", "Accent color", "Interface density"),
    "startup": ("On startup", "Startup page URL", "Restore previous session", "Search provider"),
    "tabs": ("Tab position", "Tab style"), "toolbar": ("Toolbar position", "Toolbar buttons"),
    "fonts": ("Font family", "Font size", "Font weight"), "language": ("English", "Arabic"),
    "history": ("Search history", "Clear history"), "bookmarks": ("Search bookmarks", "Manage bookmarks"),
}
CATEGORY_FIELDS = {
    "appearance": ("theme", "accent", "density"),
    "startup": ("startup_mode", "startup_url", "search_provider"),
    "tabs": ("tab_position", "tab_shape"),
    "toolbar": ("toolbar_position", "show_back", "show_forward", "show_reload", "show_home", "show_bookmark", "show_bookmarks", "show_bookmark_bar", "show_history"),
    "fonts": ("font_size", "font_family", "font_weight"), "language": ("language",),
}


log = logging.getLogger(__name__)


class RuntimeProbeSignals(QObject):
    result = Signal(str)


class RuntimeProbe(QRunnable):
    """Run the read-only registry lookup off the GUI thread."""
    def __init__(self):
        super().__init__()
        self.signals = RuntimeProbeSignals()

    def run(self):
        try:
            status = probe_evergreen()
            version = f"Version: {status.version}\n" if status.version else "Version: unavailable\n"
            detail = version + status.detail
        except Exception:
            log.exception("Runtime registration probe failed")
            detail = "Version: unavailable\nRuntime registration probe failed."
        self.signals.result.emit(detail)


class CustomizationDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.browser_window = window
        self._runtime_diagnostic = "Checking Evergreen registration…"
        self.setMinimumSize(650, 440)
        self.resize(950, 680)
        self.setLayoutDirection(window.layoutDirection())
        self.pages, self.forms, self.headings, self.items = {}, {}, {}, {}
        self.combos, self.labels, self.checks = {}, {}, {}
        self.combo_choices = {
            "search_provider": (("parware", "Parware Search (local)"), ("bing", "Bing")),
            "startup_mode": (("newtab", "New tab"), ("specific", "Specific page"), ("restore", "Restore previous session")),
            "theme": (("dark", "Dark"), ("light", "Light"), ("system", "System")),
            "font_weight": ((400, "Regular"), (600, "Semibold"), (700, "Bold"), (800, "Extra bold")),
            "language": (("en", "English"), ("ar", "Arabic")),
            "toolbar_position": (("top", "Top"), ("bottom", "Bottom")),
            "tab_position": (("top", "Top"), ("bottom", "Bottom")),
            "tab_shape": (("rounded", "Rounded"), ("square", "Square")),
            "density": (("compact", "Compact"), ("comfortable", "Comfortable"), ("spacious", "Spacious")),
        }
        shell = QVBoxLayout(self)
        top = QHBoxLayout(); shell.addLayout(top)
        self.heading = QLabel(self); self.heading.setObjectName("settingsHeading"); top.addWidget(self.heading)
        top.addStretch()
        self.search = QLineEdit(self); self.search.setMaximumWidth(300)
        self.search.textChanged.connect(self.filter_categories); top.addWidget(self.search)
        body = QHBoxLayout(); shell.addLayout(body, 1)
        self.sidebar = QListWidget(self); self.sidebar.setObjectName("settingsSidebar"); self.sidebar.setMaximumWidth(250)
        body.addWidget(self.sidebar)
        self.stack = QStackedWidget(self); body.addWidget(self.stack, 1)
        self.no_results = QLabel(self); self.no_results.setWordWrap(True); body.addWidget(self.no_results, 1)
        for key, title in CATEGORIES:
            item = QListWidgetItem(); item.setData(Qt.ItemDataRole.UserRole, key)
            self.sidebar.addItem(item); self.items[key] = item
            scroll = QScrollArea(self); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
            panel = QWidget(scroll); panel.setObjectName("settingsPanel"); scroll.setWidget(panel)
            page = QVBoxLayout(panel); page.setContentsMargins(24, 18, 24, 18)
            heading = QLabel(panel); heading.setObjectName("settingsSection"); heading.setWordWrap(True)
            page.addWidget(heading)
            form = QFormLayout(); form.setSpacing(12); page.addLayout(form)
            self.pages[key], self.forms[key], self.headings[key] = page, form, heading
            self.stack.addWidget(scroll)
        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self._build_controls()
        for page in self.pages.values(): page.addStretch()
        self.feedback = QLabel(self); self.feedback.setWordWrap(True); shell.addWidget(self.feedback)
        bottom = QHBoxLayout(); shell.addLayout(bottom)
        self.reset_section = QPushButton(self); self.reset_section.clicked.connect(self.reset_category); bottom.addWidget(self.reset_section)
        self.reset = QPushButton(self); self.reset.clicked.connect(self.reset_settings); bottom.addWidget(self.reset)
        bottom.addStretch()
        self.close_button = QPushButton(self); self.close_button.clicked.connect(self.accept); bottom.addWidget(self.close_button)
        self.sidebar.currentRowChanged.connect(self.update_reset_state)
        self.retranslate(); self.sync(); self.sidebar.setCurrentRow(0)
        probe = RuntimeProbe()
        probe.signals.result.connect(self.on_runtime_probe)
        QThreadPool.globalInstance().start(probe)

    def _combo(self, key, category):
        combo = QComboBox(self); self.combos[key] = combo
        label = QLabel(self); label.setBuddy(combo); self.labels[key] = label
        self.forms[category].addRow(label, combo)
        combo.currentIndexChanged.connect(lambda _index, k=key: self.change(k, self.combos[k].currentData()))

    def _build_controls(self):
        for key, category in (("theme", "appearance"), ("density", "appearance"), ("startup_mode", "startup"), ("search_provider", "startup"),
                              ("tab_position", "tabs"), ("tab_shape", "tabs"), ("toolbar_position", "toolbar"), ("font_weight", "fonts"), ("language", "language")):
            self._combo(key, category)
        self.font_family = QFontComboBox(self)
        self.font_family.currentFontChanged.connect(lambda font: self.change("font_family", font.family()))
        self.labels["font_family"] = QLabel(self); self.labels["font_family"].setBuddy(self.font_family)
        self.forms["fonts"].addRow(self.labels["font_family"], self.font_family)
        self.color = QPushButton(self); self.color.clicked.connect(self.choose_color)
        self.labels["accent"] = QLabel(self); self.labels["accent"].setBuddy(self.color)
        self.forms["appearance"].addRow(self.labels["accent"], self.color)
        self.size = QSpinBox(self); self.size.setRange(9, 16)
        self.size.valueChanged.connect(lambda value: self.change("font_size", value))
        self.labels["font_size"] = QLabel(self); self.labels["font_size"].setBuddy(self.size)
        self.forms["fonts"].addRow(self.labels["font_size"], self.size)
        self.startup_url = QLineEdit(self); self.startup_url.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.startup_url.returnPressed.connect(self.save_startup_url)
        self.startup_save = QPushButton(self); self.startup_save.clicked.connect(self.save_startup_url)
        url_row = QHBoxLayout(); url_row.addWidget(self.startup_url); url_row.addWidget(self.startup_save)
        self.labels["startup_url"] = QLabel(self); self.labels["startup_url"].setBuddy(self.startup_url)
        self.forms["startup"].addRow(self.labels["startup_url"], url_row)
        self.group = QGroupBox(self); self.pages["toolbar"].addWidget(self.group)
        group = QVBoxLayout(self.group)
        for key in ("back", "forward", "reload", "home", "bookmark", "bookmarks", "bookmark_bar", "history"):
            check = QCheckBox(self.group); self.checks[key] = check
            check.toggled.connect(lambda value, k=key: self.change("show_" + k, value)); group.addWidget(check)
        self.descriptions = {}
        for key in ("privacy", "permissions", "downloads", "extensions", "performance", "system", "engine", "media", "about"):
            label = QLabel(self); label.setWordWrap(True); self.pages[key].addWidget(label); self.descriptions[key] = label
        self.permission_review_button = QPushButton(self)
        self.permission_review_button.clicked.connect(lambda: self.browser_window.permission_coordinator.show_review(self))
        self.permission_review_button.setEnabled(self.browser_window.permission_coordinator.store is not None)
        self.pages["permissions"].addWidget(self.permission_review_button)
        self.clear_website_button = QPushButton(self)
        self.clear_website_button.clicked.connect(self.clear_website_data)
        self.pages["privacy"].addWidget(self.clear_website_button)
        self.browser_window.website_data_status.connect(self.feedback_website_data)
        self.history_button = QPushButton(self); self.history_button.clicked.connect(self.browser_window.history)
        self.clear_button = QPushButton(self); self.clear_button.clicked.connect(self.browser_window.clear_history_dialog)
        self.bookmarks_button = QPushButton(self); self.bookmarks_button.clicked.connect(self.browser_window.bookmarks)
        self.pages["history"].addWidget(self.history_button); self.pages["history"].addWidget(self.clear_button)
        self.pages["bookmarks"].addWidget(self.bookmarks_button)
        self.history_button.setEnabled(bool(self.browser_window.store)); self.clear_button.setEnabled(bool(self.browser_window.store))
        self.bookmarks_button.setEnabled(bool(self.browser_window.store))

    def t(self, text): return tr(self.browser_window.preferences.language, text)

    def retranslate(self):
        self.setLayoutDirection(self.browser_window.layoutDirection())
        self.setWindowTitle(self.t("Settings")); self.heading.setText(self.t("Settings"))
        self.no_results.setText(self.t("No matching settings."))
        self.search.setPlaceholderText(self.t("Search settings")); self.search.setAccessibleName(self.t("Search settings"))
        for key, title in CATEGORIES:
            self.items[key].setText(self.t(title)); self.headings[key].setText(self.t(title))
        names = {"search_provider": "Search provider", "startup_mode": "On startup", "startup_url": "Startup page URL", "theme": "Theme", "language": "Language", "toolbar_position": "Toolbar position", "tab_position": "Tab position", "tab_shape": "Tab style", "density": "Interface density", "font_size": "Font size", "font_family": "Font family", "font_weight": "Font weight", "accent": "Accent color"}
        for key, text in names.items(): self.labels[key].setText(self.t(text))
        for key, combo in self.combos.items():
            combo.blockSignals(True); combo.clear()
            for value, name in self.combo_choices[key]: combo.addItem(self.t(name), value)
            combo.setCurrentIndex(combo.findData(getattr(self.browser_window.preferences, key))); combo.blockSignals(False)
        self.color.setText(self.t("Choose color…") + "  " + self.browser_window.preferences.accent.upper())
        self.group.setTitle(self.t("Toolbar buttons"))
        for key, title in {"back": "Back", "forward": "Forward", "reload": "Reload", "home": "Home", "bookmark": "Bookmark current page", "bookmarks": "Bookmarks", "bookmark_bar": "Bookmark bar", "history": "History"}.items():
            self.checks[key].setText(self.t(title))
        descriptions = {
            "privacy": "Parware history is separate from WebView2 website data. Clear cookies, disk cache or site data for the shared WebView2 profile below. Tracking protection and per-site cookie controls are not implemented.",
            "permissions": "Review Parware-managed decisions below. Allow requires confirmation on each request. Existing WebView2 profile decisions are not shown or reset.",
            "downloads": "Open the WebView2 download dialog from the main menu or with Ctrl+J. A separate Parware download manager is not implemented. Availability depends on the WebView2 runtime.",
            "extensions": "Extension management is not implemented in this WebView2 integration.",
            "performance": "Process and performance measurements are not implemented.",
            "system": "Windows startup and background operation controls are not implemented.",
            "engine": self.engine_description(),
            "media": "Playback is provided by WebView2 and website controls; codec, fullscreen and hardware acceleration support depend on the runtime and system and have not been verified. Tab audio activity and mute use WebView2 when available. Limited top-level HTML media controls are available from the main menu, unverified on Windows. Picture-in-Picture, media keys, Google Cast, AirPlay and device discovery are not implemented.",
            "about": "Parware 1.15.7 · PySide6 / Qt · Microsoft Edge WebView2\nDevelopment build; Windows integration has not been verified.",
        }
        for key, text in descriptions.items(): self.descriptions[key].setText(self.t(text))
        self.permission_review_button.setText(self.t("Review website permissions…"))
        self.clear_website_button.setText(self.t("Clear WebView2 website data…"))
        self.history_button.setText(self.t("Open history")); self.clear_button.setText(self.t("Clear history"))
        self.bookmarks_button.setText(self.t("Manage bookmarks")); self.startup_save.setText(self.t("Save"))
        self.reset_section.setText(self.t("Reset section")); self.reset.setText(self.t("Restore default settings")); self.close_button.setText(self.t("Close"))
        self.filter_categories(self.search.text())

    def clear_website_data(self):
        choices = tuple(self.t(text) for text in ("Cookies for all sites", "Disk cache", "All website data, including cookies"))
        choice, ok = QInputDialog.getItem(self, self.t("Clear WebView2 website data"),
                                          self.t("Data to clear for all sites"), choices, 0, False)
        if not ok: return
        confirm = QMessageBox.question(self, self.t("Clear WebView2 website data"),
            self.t("Clear {data} for the shared WebView2 profile? This affects all tabs and may sign you out. Parware history is not cleared.", data=choice),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if confirm == QMessageBox.StandardButton.Yes:
            self.browser_window.clear_website_data(choices.index(choice) + 1)

    @Slot(str)
    def feedback_website_data(self, message):
        self.feedback.setText(message)

    @Slot(str)
    def on_runtime_probe(self, diagnostic):
        self._runtime_diagnostic = diagnostic
        self.descriptions["engine"].setText(self.engine_description())

    def engine_description(self):
        from .engine import ARCHITECTURE_VERSION
        tab = self.browser_window.tabs.currentWidget()
        if tab and tab.ready and not tab.closed:
            status = "Current tab controller ready"
        elif tab and tab.bridge and not tab.closed:
            status = "Current tab controller not ready"
        else:
            status = "No active controller"
        return (f"Parware Engine · architecture {ARCHITECTURE_VERSION}\n"
                "Rendering runtime: Microsoft Edge WebView2 (not a Parware renderer)\n"
                f"{self._runtime_diagnostic}\n"
                f"Native bridge: {status}\n"
                "A ready controller is not a full runtime health check.")

    def filter_categories(self, text):
        query = text.strip().casefold()
        visible = []
        for key, title in CATEGORIES:
            terms = (title, *SEARCH_TERMS.get(key, ()))
            match = not query or any(query in term.casefold() or query in self.t(term).casefold() for term in terms)
            self.items[key].setHidden(not match)
            if match: visible.append(self.items[key])
        self.stack.setVisible(bool(visible)); self.no_results.setVisible(not visible)
        current = self.sidebar.currentItem()
        if visible and (not current or current.isHidden()): self.sidebar.setCurrentItem(visible[0])
        self.reset_section.setEnabled(bool(visible and self.sidebar.currentItem() and self.sidebar.currentItem().data(Qt.ItemDataRole.UserRole) in CATEGORY_FIELDS))

    def sync(self):
        p = self.browser_window.preferences
        for key, combo in self.combos.items():
            combo.blockSignals(True); combo.setCurrentIndex(combo.findData(getattr(p, key))); combo.blockSignals(False)
        self.size.blockSignals(True); self.size.setValue(p.font_size); self.size.blockSignals(False)
        self.startup_url.setText(p.startup_url)
        self.font_family.blockSignals(True); self.font_family.setCurrentFont(QFont(p.font_family)); self.font_family.blockSignals(False)
        for key, check in self.checks.items():
            check.blockSignals(True); check.setChecked(getattr(p, "show_" + key)); check.blockSignals(False)
        self.retranslate()

    def change(self, key, value):
        if value is None: return
        saved = self.browser_window.update_preferences(**{key: value})
        self.sync(); self.feedback.setText(self.t("Saved") if saved and not self.browser_window._session_error else self.browser_window.statusBar().currentMessage())

    def save_startup_url(self): self.change("startup_url", self.startup_url.text().strip())
    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.browser_window.preferences.accent), self, self.t("Accent color"))
        if color.isValid(): self.change("accent", color.name())

    def update_reset_state(self, *_):
        item = self.sidebar.currentItem()
        self.reset_section.setEnabled(bool(item and item.data(Qt.ItemDataRole.UserRole) in CATEGORY_FIELDS))

    def confirm_reset(self):
        box = QMessageBox(QMessageBox.Icon.Question, self.t("Reset settings"), self.t("Restore these settings to their defaults?"), parent=self)
        button = box.addButton(self.t("Reset"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(self.t("Cancel"), QMessageBox.ButtonRole.RejectRole); box.exec()
        return box.clickedButton() is button

    def reset_category(self):
        item = self.sidebar.currentItem()
        keys = CATEGORY_FIELDS.get(item.data(Qt.ItemDataRole.UserRole), ()) if item else ()
        if keys and self.confirm_reset():
            defaults = Preferences()
            saved = self.browser_window.update_preferences(**{key: getattr(defaults, key) for key in keys})
            self.sync(); self.feedback.setText(self.t("Saved") if saved and not self.browser_window._session_error else self.browser_window.statusBar().currentMessage())

    def reset_settings(self):
        if self.confirm_reset():
            saved = self.browser_window.replace_preferences(Preferences())
            self.sync(); self.feedback.setText(self.t("Saved") if saved and not self.browser_window._session_error else self.browser_window.statusBar().currentMessage())
