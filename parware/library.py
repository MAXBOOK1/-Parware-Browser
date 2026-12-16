"""History and bookmark management dialogs."""
import sqlite3
from datetime import datetime, timedelta, timezone
from .history_worker import HistoryJob
from .i18n import tr
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QInputDialog,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)


class LibraryDialog(QDialog):
    def __init__(self, store, kind, parent=None, language="en", history_pool=None):
        super().__init__(parent)
        self.store, self.kind, self.url = store, kind, None
        self.language = language
        self.history_pool = history_pool or QThreadPool(self)
        self.history_pool.setMaxThreadCount(1)
        self.jobs = set()
        self.busy = False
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
        if kind == "history": self.items.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.items.itemDoubleClicked.connect(self.open_selected)
        self.items.currentItemChanged.connect(self.update_selection)
        self.items.itemSelectionChanged.connect(self.update_selection)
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
        else:
            remove = QPushButton(self.t("Delete selected"), self); remove.clicked.connect(self.delete_history_selection)
            buttons.addWidget(remove); self.selection_buttons.append(remove)
            self.clear_button = QPushButton(self.t("Clear history"), self); self.clear_button.clicked.connect(self.clear_history)
            buttons.addWidget(self.clear_button)
        buttons.addStretch()
        layout.addLayout(buttons)
        close = QPushButton(self.t("Close"), self)
        close.clicked.connect(self.reject)
        layout.addWidget(close)
        self.refresh()
        self.update_selection()

    def update_selection(self, *_):
        for button in self.selection_buttons: button.setEnabled(not self.busy and bool(self.items.selectedItems()))

    def t(self, text, **kwargs): return tr(self.language, text, **kwargs)

    def failure(self, exc):
        QMessageBox.warning(self, self.t("Library error"), str(exc))

    def refresh(self):
        if self.kind == "history":
            self.queue_history("list")
            return
        try: self.populate(self.store.bookmarks())
        except (sqlite3.Error, OSError) as exc: self.failure(exc)

    def populate(self, rows):
        self.items.clear()
        previous_date = None
        for row in rows:
            if self.kind == "history" and row[3][:10] != previous_date:
                previous_date = row[3][:10]
                header = QListWidgetItem(previous_date)
                header.setFlags(Qt.ItemFlag.NoItemFlags)
                self.items.addItem(header)
            label = f"{row[1]}\n{row[2]}" + (f"\n{row[3]}" if self.kind == "history" else "")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, row)
            self.items.addItem(item)
        self.filter_items(self.search.text())

    def queue_history(self, operation, value=None):
        if self.busy: return
        self.busy = True
        self.update_selection()
        self.clear_button.setEnabled(False)
        job = HistoryJob(self.store, operation, value)
        self.jobs.add(job)
        job.signals.completed.connect(lambda rows, error, j=job: self.history_done(j, rows, error))
        self.history_pool.start(job)

    def history_done(self, job, rows, error):
        self.jobs.discard(job)
        self.busy = False
        self.clear_button.setEnabled(True)
        if error: self.failure(error)
        else: self.populate(rows)
        self.update_selection()

    def delete_history_selection(self):
        ids = [item.data(Qt.ItemDataRole.UserRole)[0] for item in self.items.selectedItems() if not item.isHidden()]
        if ids: self.queue_history("delete", ids)

    def clear_history(self):
        labels = [self.t("Last hour"), self.t("Last 24 hours"), self.t("All time")]
        selected, ok = QInputDialog.getItem(self, self.t("Clear history"), self.t("Time range"), labels, 0, False)
        if not ok: return
        box = QMessageBox(QMessageBox.Icon.Question, self.t("Clear history"), self.t("Delete browsing history for this time range?"), parent=self)
        confirm = box.addButton(self.t("Delete"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(self.t("Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not confirm: return
        index = labels.index(selected)
        cutoff = None if index == 2 else datetime.now(timezone.utc) - timedelta(hours=1 if index == 0 else 24)
        self.queue_history("clear", cutoff)

    def filter_items(self, text):
        query = text.casefold().strip()
        group_visible = False
        for index in range(self.items.count() - 1, -1, -1):
            item = self.items.item(index)
            if self.kind == "history" and item.data(Qt.ItemDataRole.UserRole) is None:
                item.setHidden(not group_visible)
                group_visible = False
            else:
                visible = query in item.text().casefold()
                item.setHidden(not visible)
                group_visible = group_visible or visible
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
