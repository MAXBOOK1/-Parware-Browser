"""Native Qt new-tab page and shortcut management; web content stays in WebView2."""
import sqlite3
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)
from .address import resolve_address
from .i18n import tr


class ShortcutsDialog(QDialog):
    def __init__(self, store, language, parent=None):
        super().__init__(parent)
        self.store, self.language = store, language
        self.search_provider = "parware"
        self.setWindowTitle(self.t("Manage shortcuts")); self.resize(520, 400)
        layout = QVBoxLayout(self)
        self.list = QListWidget(self); layout.addWidget(self.list)
        row = QHBoxLayout(); layout.addLayout(row)
        self.selection_buttons = []
        for title, slot in (("Add", self.add), ("Edit", self.edit), ("Delete", self.delete), ("Close", self.accept)):
            button = QPushButton(self.t(title), self); button.clicked.connect(slot); row.addWidget(button)
            if title in ("Edit", "Delete"): self.selection_buttons.append(button)
        self.list.currentItemChanged.connect(self.selection_changed)
        self.refresh()

    def t(self, text, **kwargs): return tr(self.language, text, **kwargs)
    def selection_changed(self, *_):
        for button in self.selection_buttons: button.setEnabled(self.list.currentItem() is not None)
    def refresh(self):
        self.list.clear()
        try:
            for row in self.store.shortcuts():
                item = QListWidgetItem(f"{row[1]}\n{row[2]}")
                item.setData(Qt.ItemDataRole.UserRole, row)
                self.list.addItem(item)
        except (sqlite3.Error, OSError) as exc: self.failure(exc)
        self.selection_changed()
    def selected(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None
    def failure(self, exc): QMessageBox.warning(self, self.t("Library error"), str(exc))
    def fields(self, title="", url="https://"):
        name, ok = QInputDialog.getText(self, self.t("Shortcut"), self.t("Name:"), text=title)
        if not ok: return None
        address, ok = QInputDialog.getText(self, self.t("Shortcut"), self.t("HTTP or HTTPS URL:"), text=url)
        return (name, address) if ok else None
    def add(self):
        fields = self.fields()
        if fields is not None:
            try: self.store.add_shortcut(*fields); self.refresh()
            except (sqlite3.Error, OSError, ValueError) as exc: self.failure(exc)
    def edit(self):
        row = self.selected()
        if not row: return
        fields = self.fields(row[1], row[2])
        if fields is not None:
            try: self.store.edit_shortcut(row[0], *fields); self.refresh()
            except (sqlite3.Error, OSError, ValueError) as exc: self.failure(exc)
    def delete(self):
        row = self.selected()
        if not row: return
        box = QMessageBox(QMessageBox.Icon.Question, self.t("Delete shortcut"), self.t("Delete ‘{title}’?", title=row[1]), parent=self)
        confirm = box.addButton(self.t("Delete"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(self.t("Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not confirm: return
        try: self.store.delete_shortcut(row[0]); self.refresh()
        except (sqlite3.Error, OSError, ValueError) as exc: self.failure(exc)


class HomePage(QWidget):
    navigate = Signal(str)
    error = Signal(str)
    shortcuts_changed = Signal()

    def __init__(self, store, language, parent=None):
        super().__init__(parent)
        self.store, self.language = store, language
        self.search_provider = "parware"
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        content = QWidget(scroll); content.setObjectName("homePage"); scroll.setWidget(content)
        layout = QVBoxLayout(content); layout.setContentsMargins(32, 36, 32, 36)
        layout.addStretch(1)
        self.brand = QLabel("◆  Parware", content); self.brand.setObjectName("homeBrand")
        self.brand.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(self.brand)
        self.tagline = QLabel(content); self.tagline.setObjectName("homeTagline")
        self.tagline.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(self.tagline)
        layout.addSpacing(24)
        searchrow = QHBoxLayout(); layout.addLayout(searchrow)
        searchrow.addStretch()
        self.search = QLineEdit(content); self.search.setObjectName("homeSearch")
        self.search.setLayoutDirection(Qt.LayoutDirection.LeftToRight); self.search.setMaximumWidth(620)
        self.search.returnPressed.connect(self.search_input); searchrow.addWidget(self.search, 1)
        self.go = QPushButton(content); self.go.clicked.connect(self.search_input); searchrow.addWidget(self.go)
        searchrow.addStretch()
        layout.addSpacing(26)
        self.shortcut_container = QWidget(content); self.shortcut_container.setMaximumWidth(700)
        self.grid = QGridLayout(self.shortcut_container); self.grid.setSpacing(12)
        centered = QHBoxLayout(); centered.addStretch(); centered.addWidget(self.shortcut_container, 1); centered.addStretch(); layout.addLayout(centered)
        self.manage = QPushButton(content); self.manage.clicked.connect(self.manage_shortcuts)
        centered_manage = QHBoxLayout(); centered_manage.addStretch(); centered_manage.addWidget(self.manage); centered_manage.addStretch(); layout.addLayout(centered_manage)
        layout.addStretch(2)
        self.retranslate(language)
        self.refresh_shortcuts()

    def t(self, text): return tr(self.language, text)
    def retranslate(self, language):
        self.language = language
        self.tagline.setText(self.t("Privacy. Freedom. Control."))
        self.search.setPlaceholderText(self.t("Search or enter a web address")); self.search.setAccessibleName(self.t("Address and search"))
        self.go.setText(self.t("Go")); self.manage.setText(self.t("Manage shortcuts")); self.manage.setEnabled(self.store is not None)

    def search_input(self):
        try:
            url = resolve_address(self.search.text(), self.search_provider, self.language)
        except ValueError as exc:
            self.error.emit(str(exc)); return
        self.navigate.emit(url)

    def refresh_shortcuts(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        if not self.store: return
        try:
            for index, (_, title, url) in enumerate(self.store.shortcuts()):
                button = QPushButton(title, self.shortcut_container)
                button.setObjectName("shortcutButton"); button.setToolTip(url)
                button.clicked.connect(lambda _checked=False, link=url: self.navigate.emit(link))
                self.grid.addWidget(button, index // 3, index % 3)
        except (sqlite3.Error, OSError) as exc: self.error.emit(str(exc))

    def manage_shortcuts(self):
        if self.store:
            ShortcutsDialog(self.store, self.language, self).exec()
            self.refresh_shortcuts(); self.shortcuts_changed.emit()
