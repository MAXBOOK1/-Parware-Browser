"""History and bookmark management dialogs."""
import sqlite3
from .i18n import tr
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QInputDialog,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)


class LibraryDialog(QDialog):
    def __init__(self, store, kind, parent=None, language="en"):
        super().__init__(parent)
        self.store, self.kind, self.url = store, kind, None
        self.language = language
        self.setWindowTitle(self.t("Bookmarks" if kind == "bookmarks" else "History"))
        self.resize(660, 420)
        layout = QVBoxLayout(self)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText(self.t("Search bookmarks" if kind == "bookmarks" else "Search history"))
        self.search.setAccessibleName(self.search.placeholderText())
        self.search.textChanged.connect(self.filter_items)
        layout.addWidget(self.search)
        self.items = QListWidget(self)
        self.items.setAccessibleName(self.windowTitle())
        self.items.itemDoubleClicked.connect(self.open_selected)
        self.items.currentItemChanged.connect(self.update_selection)
        layout.addWidget(self.items)
        buttons = QHBoxLayout()
        self.open_button = QPushButton(self.t("Open"), self)
        self.open_button.clicked.connect(self.open_selected)
        buttons.addWidget(self.open_button)
        self.selection_buttons = [self.open_button]
        if kind == "bookmarks":
            for label, action in (("Add", self.add), ("Edit", self.edit), ("Delete", self.delete)):
                button = QPushButton(self.t(label), self); button.clicked.connect(action); buttons.addWidget(button)
                if label in ("Edit", "Delete"): self.selection_buttons.append(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        close = QPushButton(self.t("Close"), self)
        close.clicked.connect(self.reject)
        layout.addWidget(close)
        self.refresh()
        self.update_selection()

    def update_selection(self, *_):
        for button in self.selection_buttons: button.setEnabled(self.items.currentItem() is not None)

    def t(self, text, **kwargs): return tr(self.language, text, **kwargs)

    def failure(self, exc):
        QMessageBox.warning(self, self.t("Library error"), str(exc))

    def refresh(self):
        self.items.clear()
        try:
            rows = self.store.bookmarks() if self.kind == "bookmarks" else self.store.history()
            for row in rows:
                label = f"{row[1]}\n{row[2]}" + (f"\n{row[3]}" if self.kind == "history" else "")
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, row)
                self.items.addItem(item)
        except (sqlite3.Error, OSError) as exc:
            self.failure(exc)
        self.filter_items(self.search.text())

    def filter_items(self, text):
        query = text.casefold().strip()
        for index in range(self.items.count()):
            item = self.items.item(index)
            item.setHidden(query not in item.text().casefold())
        current = self.items.currentItem()
        if current and current.isHidden(): self.items.setCurrentItem(None)

    def selected(self):
        item = self.items.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def open_selected(self, *_):
        row = self.selected()
        if row:
            self.url = row[2]
            self.accept()

    def fields(self, title="", url="https://"):
        title, ok = QInputDialog.getText(self, self.t("Bookmark"), self.t("Name:"), text=title)
        if not ok: return None
        url, ok = QInputDialog.getText(self, self.t("Bookmark"), self.t("HTTP or HTTPS URL:"), text=url)
        return (title, url) if ok else None

    def add(self):
        fields = self.fields()
        if fields is not None:
            try:
                self.store.add_bookmark(*fields); self.refresh()
            except (ValueError, sqlite3.Error, OSError) as exc: self.failure(exc)

    def edit(self):
        row = self.selected()
        if not row: return
        fields = self.fields(row[1], row[2])
        if fields is not None:
            try:
                self.store.edit_bookmark(row[0], *fields); self.refresh()
            except (ValueError, sqlite3.Error, OSError) as exc: self.failure(exc)

    def delete(self):
        row = self.selected()
        if not row: return
        box = QMessageBox(QMessageBox.Icon.Question, self.t("Delete bookmark"), self.t("Delete ‘{title}’?", title=row[1]), parent=self)
        confirm = box.addButton(self.t("Delete"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(self.t("Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not confirm: return
        try:
            self.store.delete_bookmark(row[0]); self.refresh()
        except (ValueError, sqlite3.Error, OSError) as exc: self.failure(exc)
