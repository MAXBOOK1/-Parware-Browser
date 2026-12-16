"""History and bookmark management dialogs."""
import sqlite3
from datetime import datetime, timedelta, timezone
from .history_worker import HistoryJob
from .i18n import tr
from PySide6.QtCore import Qt, QThreadPool, Slot
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QInputDialog,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QVBoxLayout)


class LibraryDialog(QDialog):
    def __init__(self, store, kind, parent=None, language="en", history_pool=None):
        super().__init__(parent)
        self.store, self.kind, self.url = store, kind, None
        self.language = language
        self.history_pool = history_pool or QThreadPool(self)
        self.history_pool.setMaxThreadCount(1)
        self.jobs = {}
        self.busy = False
        self.setWindowTitle(self.t("Bookmarks" if kind == "bookmarks" else "History"))
        self.resize(660, 420)
        layout = QVBoxLayout(self)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText(self.t("Search bookmarks" if kind == "bookmarks" else "Search history"))
        self.search.setAccessibleName(self.search.placeholderText())
        self.search.textChanged.connect(self.filter_items)
        layout.addWidget(self.search)
        if kind == "bookmarks":
            folder_row = QHBoxLayout(); layout.addLayout(folder_row)
            self.folder_filter = QComboBox(self); self.folder_filter.setAccessibleName(self.t("Bookmark folder"))
            self.folder_filter.currentIndexChanged.connect(self.refresh); folder_row.addWidget(self.folder_filter, 1)
            folder_button = QPushButton(self.t("Folders"), self); folder_row.addWidget(folder_button)
            menu = QMenu(folder_button)
            menu.addAction(self.t("New folder"), self.add_folder)
            menu.addAction(self.t("Rename folder"), self.rename_folder)
            menu.addAction(self.t("Delete folder"), self.delete_folder)
            folder_button.setMenu(menu)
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
            move = QPushButton(self.t("Move to folder"), self); move.clicked.connect(self.move_bookmark)
            buttons.addWidget(move); self.selection_buttons.append(move)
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
        if kind == "bookmarks": self.refresh_folders()
        self.refresh()
        self.update_selection()

    def update_selection(self, *_):
        for button in self.selection_buttons: button.setEnabled(not self.busy and bool(self.items.selectedItems()))

    def t(self, text, **kwargs): return tr(self.language, text, **kwargs)

    def failure(self, exc):
        QMessageBox.warning(self, self.t("Library error"), str(exc))

    def refresh_folders(self):
        selected = self.folder_filter.currentData() if self.folder_filter.count() else -1
        self.folder_filter.blockSignals(True); self.folder_filter.clear()
        self.folder_filter.addItem(self.t("All bookmarks"), -1)
        self.folder_filter.addItem(self.t("Unfiled"), None)
        try:
            for ident, name in self.store.bookmark_folders(): self.folder_filter.addItem(name, ident)
        except (sqlite3.Error, OSError) as exc: self.failure(exc)
        index = self.folder_filter.findData(selected)
        self.folder_filter.setCurrentIndex(index if index >= 0 else 0)
        self.folder_filter.blockSignals(False)

    def folder_input(self, title, value=""):
        text, ok = QInputDialog.getText(self, self.t(title), self.t("Name:"), text=value)
        return text if ok else None

    def selected_folder(self):
        ident = self.folder_filter.currentData()
        return ident if type(ident) is int and ident > 0 else None

    def add_folder(self):
        name = self.folder_input("New folder")
        if name is None: return
        try: self.store.add_folder(name); self.refresh_folders(); self.refresh()
        except (ValueError, sqlite3.Error, OSError) as exc: self.failure(exc)

    def rename_folder(self):
        ident = self.selected_folder()
        if ident is None:
            self.failure(self.t("Select a folder first.")); return
        name = self.folder_input("Rename folder", self.folder_filter.currentText())
        if name is None: return
        try: self.store.rename_folder(ident, name); self.refresh_folders(); self.refresh()
        except (ValueError, sqlite3.Error, OSError) as exc: self.failure(exc)

    def delete_folder(self):
        ident = self.selected_folder()
        if ident is None:
            self.failure(self.t("Select a folder first.")); return
        box = QMessageBox(QMessageBox.Icon.Question, self.t("Delete folder"), self.t("Delete this folder? Its bookmarks will become unfiled."), parent=self)
        confirm = box.addButton(self.t("Delete"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(self.t("Cancel"), QMessageBox.ButtonRole.RejectRole); box.exec()
        if box.clickedButton() is not confirm: return
        try: self.store.delete_folder(ident); self.refresh_folders(); self.refresh()
        except (ValueError, sqlite3.Error, OSError) as exc: self.failure(exc)

    def move_bookmark(self):
        row = self.selected()
        if not row: return
        try:
            folders = self.store.bookmark_folders()
            labels = [self.t("Unfiled")] + ["📁 " + name for _, name in folders]
            choice, ok = QInputDialog.getItem(self, self.t("Move to folder"), self.t("Bookmark folder"), labels, 0, False)
            if not ok: return
            index = labels.index(choice)
            self.store.move_bookmark(row[0], folders[index - 1][0] if index else None)
            self.refresh()
        except (ValueError, sqlite3.Error, OSError) as exc: self.failure(exc)

    def refresh(self, *_):
        if self.kind == "history":
            self.queue_history("list")
            return
        try:
            rows = self.store.bookmark_entries()
            selected = self.folder_filter.currentData()
            self.populate(rows if selected == -1 else [row for row in rows if row[3] == selected])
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
            label = f"{row[1]}\n{row[2]}" + (f"\n{row[3]}" if self.kind == "history" else (f"\n📁 {row[4]}" if row[4] else ""))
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
        self.jobs[id(job)] = job
        job.signals.completed.connect(self.history_done)
        self.history_pool.start(job)

    @Slot(object, object, str)
    def history_done(self, job_id, rows, error):
        self.jobs.pop(job_id, None)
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
