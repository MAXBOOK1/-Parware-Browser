"""History and bookmark management dialogs."""
import sqlite3
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)


class LibraryDialog(QDialog):
    def __init__(self, store, kind, parent=None):
        super().__init__(parent)
        self.store, self.kind, self.url = store, kind, None
        self.setWindowTitle("Bookmarks" if kind == "bookmarks" else "History")
        self.resize(660, 420)
        layout = QVBoxLayout(self)
        self.items = QListWidget(self)
        self.items.setAccessibleName(self.windowTitle())
        self.items.itemDoubleClicked.connect(self.open_selected)
        layout.addWidget(self.items)
        buttons = QHBoxLayout()
        open_button = QPushButton("Open", self)
        open_button.clicked.connect(self.open_selected)
        buttons.addWidget(open_button)
        if kind == "bookmarks":
            for label, action in (("Add", self.add), ("Edit", self.edit), ("Delete", self.delete)):
                button = QPushButton(label, self); button.clicked.connect(action); buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        self.refresh()

    def failure(self, exc):
        QMessageBox.warning(self, "Library error", str(exc))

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

    def selected(self):
        item = self.items.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def open_selected(self, *_):
        row = self.selected()
        if row:
            self.url = row[2]
            self.accept()

    def fields(self, title="", url="https://"):
        title, ok = QInputDialog.getText(self, "Bookmark", "Name:", text=title)
        if not ok: return None
        url, ok = QInputDialog.getText(self, "Bookmark", "HTTP or HTTPS URL:", text=url)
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
        if QMessageBox.question(self, "Delete bookmark", f"Delete ‘{row[1]}’?") != QMessageBox.StandardButton.Yes: return
        try:
            self.store.delete_bookmark(row[0]); self.refresh()
        except (ValueError, sqlite3.Error, OSError) as exc: self.failure(exc)
