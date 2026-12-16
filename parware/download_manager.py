"""WebView2 download snapshots and an asynchronous metadata history."""
import time
import uuid
from pathlib import Path, PureWindowsPath

from PySide6.QtCore import QObject, QThreadPool, QTimer, QUrl, Signal, Slot, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from .downloads import Download
from .download_jobs import DownloadWriter
from .download_verify import DestinationProbe
from .download_events import unverified_persisted_status
from .i18n import tr


class DownloadCoordinator(QObject):
    changed = Signal()
    error = Signal(str)
    notification = Signal(str)

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = Path(path) if path else None
        self.writer = DownloadWriter(self.path, self)
        self.writer.rows_changed.connect(self._rows_changed)
        self.writer.error.connect(lambda error: self.error.emit(f"Download history error: {error}"))
        self.rows = {}; self.live = {}; self.pending = {}
        self.probe_pool = QThreadPool(self); self.probe_pool.setMaxThreadCount(1)
        self.probes = set(); self.observations = {}; self.probed = set()
        # Closed tabs can be visually removed but their native controllers must
        # remain alive while WebView2 still owns their transfer operations.
        self.background_tabs = set()
        self._shutting_down = False
        self.flush_timer = QTimer(self); self.flush_timer.setInterval(500); self.flush_timer.setSingleShot(True)
        self.flush_timer.timeout.connect(self.flush)
        if self.path: self.submit("load")

    def submit(self, operation, value=None):
        self.writer.submit(operation, value)

    def _rows_changed(self, rows):
        self.rows = {item.id: item for item in rows}
        self.changed.emit()

    def observe(self, tab, snapshot):
        if self._shutting_down:
            return
        key = (tab, snapshot.operation_id)
        previous = self.live.get(key)
        ident = previous[0].id if previous else uuid.uuid4().hex
        status = unverified_persisted_status(snapshot)
        detail = (f"WebView2 interruption {snapshot.reason}" if snapshot.state == 1 else
                  "WebView2 reported completion; destination is not verified" if snapshot.state == 2 else "")
        item = Download(ident, snapshot.url, snapshot.path, status, snapshot.received, snapshot.total, detail)
        try: item.validate()
        except ValueError:
            self.error.emit("WebView2 provided unsupported download metadata; use its download dialog.")
            return
        now = time.monotonic(); speed = None
        if previous:
            old, old_snapshot, old_time, _ = previous
            elapsed = now - old_time
            if elapsed >= .1 and snapshot.received >= old.received_bytes and snapshot.state == 0:
                speed = (snapshot.received - old.received_bytes) / elapsed
            if old.status != status and status == "cancelled":
                self.notification.emit("Download cancelled")
            if old_snapshot.state != 1 and snapshot.state == 1 and snapshot.reason not in (26, 28):
                self.notification.emit("Download interrupted")
        self.live[key] = (item, snapshot, now, speed)
        if snapshot.state == 2 and ident not in self.probed:
            self.probed.add(ident)
            job = DestinationProbe(ident, snapshot.path, snapshot.received)
            self.probes.add(job)
            job.signals.finished.connect(self._probe_finished)
            self.probe_pool.start(job)
        if (snapshot.state == 2 or (snapshot.state == 1 and snapshot.reason == 26)) and tab.bridge:
            try:
                tab.bridge.release_download(snapshot.operation_id)
            except (RuntimeError, ValueError) as exc:
                self.error.emit(f"Download cleanup failed: {exc}")
        self.pending[ident] = item
        # Do not coalesce away observed state transitions; only byte updates
        # within the same state are throttled.
        if previous is None or previous[0].status != status or previous[1].reason != snapshot.reason:
            self.flush()
        elif not self.flush_timer.isActive():
            self.flush_timer.start()
        self.changed.emit()
        if tab in self.background_tabs and not self.tab_has_transfer(tab):
            QTimer.singleShot(0, lambda owner=tab: self.release_background_tab(owner))

    @Slot(object, object)
    def _probe_finished(self, job, observation):
        self.probes.discard(job)
        if self._shutting_down or job.ident not in self.probed:
            return
        self.observations[job.ident] = observation
        self.changed.emit()

    def flush(self):
        pending, self.pending = self.pending, {}
        if pending: self.submit("save", tuple(pending.values()))

    def all_items(self):
        items = dict(self.rows)
        for item, _, _, _ in self.live.values(): items[item.id] = item
        return list(items.values())

    def find_live(self, ident):
        return next(((key, value) for key, value in self.live.items() if value[0].id == ident), None)

    def tab_has_transfer(self, tab):
        if tab.bridge and tab.bridge.has_pending_download_events():
            return True
        return any(owner is tab and snapshot.state != 2 and snapshot.reason != 26
                   for (owner, _), (_, snapshot, _, _) in self.live.items())

    def events_drained(self, tab):
        if tab in self.background_tabs and not self.tab_has_transfer(tab):
            QTimer.singleShot(0, lambda owner=tab: self.release_background_tab(owner))

    def retain_background_tab(self, tab):
        """Keep a removed tab/controller alive until its observed work ends."""
        self.background_tabs.add(tab)

    def release_background_tab(self, tab):
        if self._shutting_down or tab not in self.background_tabs or self.tab_has_transfer(tab):
            return
        self.background_tabs.remove(tab)
        tab.shutdown()
        tab.deleteLater()

    def tab_disposed(self, tab):
        for key, value in list(self.live.items()):
            if key[0] is tab:
                item, snapshot, _, _ = value
                if snapshot.state != 2 and snapshot.reason != 26:
                    item = Download(item.id, item.source_url, item.path, "unknown", item.received_bytes, item.total_bytes,
                                    "WebView closed; final state unknown")
                    self.pending[item.id] = item
                del self.live[key]
        self.flush(); self.changed.emit()

    def action(self, ident, action):
        found = self.find_live(ident)
        if not found: return
        (tab, op_id), (_, snapshot, _, _) = found
        if not tab.bridge or not tab.bridge.supports_download_actions: return
        allowed = ((action == 1 and snapshot.state == 0) or
                   (action == 2 and snapshot.state == 1 and snapshot.can_resume) or
                   (action == 3 and snapshot.state != 2 and snapshot.reason != 26))
        if not allowed or tab.closed or not tab.bridge: return
        try: tab.bridge.download_action(op_id, action)
        except (RuntimeError, ValueError) as exc: self.error.emit(str(exc))

    def remove(self, ident):
        found = self.find_live(ident)
        if found:
            key, (_, snapshot, _, _) = found
            if snapshot.state != 2 and snapshot.reason != 26: return
            del self.live[key]
        self.pending.pop(ident, None); self.rows.pop(ident, None)
        self.probed.discard(ident); self.observations.pop(ident, None)
        self.submit("remove", ident); self.changed.emit()

    def clear_history(self):
        self.flush()
        for item in self.all_items():
            found = self.find_live(item.id)
            if found:
                snapshot = found[1][1]
                if snapshot.state != 2 and snapshot.reason != 26:
                    continue
            self.remove(item.id)

    def shutdown(self):
        self._shutting_down = True
        self.flush_timer.stop()
        # Native controllers must close on the GUI thread. Persist unknown, not
        # success, for transfers with no terminal observation.
        for tab in list(self.background_tabs):
            tab.shutdown()
            tab.deleteLater()
        self.background_tabs.clear()
        for tab, _ in list(self.live): self.tab_disposed(tab)
        self.flush()
        self.writer.seal()


class DownloadsDialog(QDialog):
    def __init__(self, manager, language, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.manager, self.language = manager, language
        self.setWindowTitle(self.t("Downloads")); self.resize(760, 520)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if language == "ar" else Qt.LayoutDirection.LeftToRight)
        layout = QVBoxLayout(self)
        self.empty = QLabel(self.t("No downloads yet."), self)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty)
        self.list = QListWidget(self); layout.addWidget(self.list)
        self.detail = QLabel(self); self.detail.setWordWrap(True); self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse); layout.addWidget(self.detail)
        self.progress = QProgressBar(self); layout.addWidget(self.progress)
        row = QHBoxLayout(); layout.addLayout(row)
        self.buttons = {}
        for label, fn in (("Pause", lambda: self.command(1)), ("Resume", lambda: self.command(2)),
                          ("Cancel", lambda: self.command(3)), ("Open file", self.open_file),
                          ("Open folder", self.open_folder), ("Remove", self.remove)):
            button = QPushButton(self.t(label), self); button.clicked.connect(fn); row.addWidget(button); self.buttons[label] = button
        clear = QPushButton(self.t("Clear history"), self); clear.clicked.connect(self.clear_history); row.addWidget(clear)
        self.retry_save = QPushButton(self.t("Retry saving"), self)
        self.retry_save.clicked.connect(self.manager.writer.retry); row.addWidget(self.retry_save)
        self.list.currentItemChanged.connect(self.selection_changed)
        self._refresh_timer = QTimer(self); self._refresh_timer.setSingleShot(True); self._refresh_timer.setInterval(150)
        self._refresh_timer.timeout.connect(self.refresh)
        self.manager.changed.connect(self.schedule_refresh)
        self.manager.error.connect(lambda _message: self.schedule_refresh())
        self.refresh()

    def t(self, value): return tr(self.language, value)

    def current_id(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def schedule_refresh(self):
        if not self._refresh_timer.isActive(): self._refresh_timer.start()

    def refresh(self):
        selected = self.current_id(); self.list.blockSignals(True); self.list.clear()
        for item in self.manager.all_items():
            name = PureWindowsPath(item.path).name or item.path
            row = QListWidgetItem(f"{name}  ·  {self.t(item.status)}")
            row.setData(Qt.ItemDataRole.UserRole, item.id); self.list.addItem(row)
            widget = QWidget(self.list); content = QVBoxLayout(widget); content.setContentsMargins(5, 2, 5, 2)
            label = QLabel(f"{name}  ·  {self.t(item.status)}", widget); label.setTextFormat(Qt.TextFormat.PlainText)
            content.addWidget(label)
            bar = QProgressBar(widget)
            if item.percent is None and item.status == "downloading": bar.setRange(0, 0)
            else: bar.setRange(0, 100); bar.setValue(item.percent or 0)
            content.addWidget(bar); row.setSizeHint(widget.sizeHint()); self.list.setItemWidget(row, widget)
            if item.id == selected: self.list.setCurrentItem(row)
        self.list.blockSignals(False)
        self.empty.setVisible(self.list.count() == 0)
        self.selection_changed()

    def selection_changed(self, *_):
        self.retry_save.setEnabled(bool(self.manager.writer.failure))
        ident = self.current_id(); item = next((x for x in self.manager.all_items() if x.id == ident), None)
        found = self.manager.find_live(ident); snapshot = found[1][1] if found else None
        speed = found[1][3] if found else None
        observation = self.manager.observations.get(ident)
        owner = found[0][0] if found else None
        controls = bool(owner and not owner.closed and owner.bridge and owner.bridge.supports_download_actions)
        self.detail.setText((f"{item.source_url}\n{item.path}\n{item.received_bytes} / {item.total_bytes if item.total_bytes is not None else '?'} bytes"
                             + (f" · {speed:.0f} bytes/s" if speed is not None else "") + (f"\n{item.error}" if item.error else "")
                             + (f"\n{self.t('Destination check')}: {self.t(observation.outcome)}. {self.t('File origin and overwrite safety are not verified.')}" if observation else "")) if item else "")
        if item and item.percent is None and snapshot and snapshot.state == 0: self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100); self.progress.setValue(item.percent or 0 if item else 0)
        self.buttons["Pause"].setEnabled(bool(controls and snapshot and snapshot.state == 0))
        self.buttons["Resume"].setEnabled(bool(controls and snapshot and snapshot.state == 1 and snapshot.can_resume))
        self.buttons["Cancel"].setEnabled(bool(controls and snapshot and snapshot.state != 2 and snapshot.reason != 26))
        self.buttons["Open file"].setEnabled(bool(item and item.status == "completed"))
        self.buttons["Open folder"].setEnabled(bool(item))
        self.buttons["Remove"].setEnabled(bool(item and (not snapshot or snapshot.state == 2 or snapshot.reason == 26)))

    def clear_history(self):
        self.manager.clear_history()

    def command(self, action): self.manager.action(self.current_id(), action)
    def remove(self): self.manager.remove(self.current_id())
    def open_file(self): self.open_path(False)
    def open_folder(self): self.open_path(True)
    def open_path(self, folder):
        item = next((x for x in self.manager.all_items() if x.id == self.current_id()), None)
        if item:
            path = Path(item.path).parent if folder else Path(item.path)
            if not path.exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                self.manager.error.emit("Could not open download location.")
