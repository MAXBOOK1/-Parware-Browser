"""Asynchronous, fail-closed host handling for WebView2 permission requests."""
import logging

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot, Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)
from .bridge import BridgeError
from .permissions import PERMISSION_KINDS, action_for_preference, normalize_origin, validate_kind

log = logging.getLogger(__name__)


class JobSignals(QObject):
    done = Signal(object, object, str)


class Job(QRunnable):
    def __init__(self, token, operation):
        super().__init__()
        self.token, self.operation = token, operation
        self.signals = JobSignals()

    def run(self):
        try:
            result = self.operation()
            error = ""
        except Exception as exc:
            result, error = None, str(exc)
        self.signals.done.emit(self.token, result, error)


class PermissionCoordinator(QObject):
    def __init__(self, window, store):
        super().__init__(window)
        self.window, self.store = window, store
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.pending = {}
        self.jobs = {}
        self.sequence = 0
        self.review = None

    def run_job(self, action, operation, context=None):
        self.sequence += 1
        token = self.sequence
        job = Job(token, operation)
        self.jobs[token] = (job, action, context)
        job.signals.done.connect(self.job_done)
        self.pool.start(job)

    @Slot(object, object, str)
    def job_done(self, token, result, error):
        job = self.jobs.pop(token, None)
        if not job: return
        _, action, context = job
        if action == "lookup":
            if context not in self.pending: return
            if error:
                self.window.show_error("Permission preferences unavailable; request denied.")
                self.finish(context, False)
            elif action_for_preference(result) == "deny":
                self.finish(context, False)
            else:
                self.prompt(context, result)
        elif action == "save" and error:
            self.window.show_error("Could not save permission preference: " + error)
        elif action in ("list", "reset", "reset_all") and self.review:
            self.review.job_done(action, result, error)

    def attach(self, tab):
        tab.permission_requested.connect(lambda ident, kind, uri, gesture, t=tab: self.request(t, ident, kind, uri, gesture))
        tab.permission_canceled.connect(lambda ident, t=tab: self.cancel((t, ident)))
        tab.disposed.connect(lambda t=tab: self.cancel_tab(t))

    def request(self, tab, ident, kind, uri, gesture):
        key = (tab, ident)
        try:
            origin, kind = normalize_origin(uri), validate_kind(kind)
            if self.store is None or tab.closed or tab is not self.window.current() or tab.at_home or self.pending or QApplication.activeModalWidget() is not None:
                raise ValueError("Cannot prompt for this request")
        except ValueError:
            self.respond(tab, ident, False)
            return
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self.finish(key, False))
        self.pending[key] = {"origin": origin, "kind": kind, "gesture": gesture, "timer": timer, "dialog": None}
        timer.start(30000)
        self.run_job("lookup", lambda: self.store.get(origin, kind), key)

    def respond(self, tab, ident, allow):
        if not tab.closed and tab.bridge:
            try:
                tab.bridge.permission_response(ident, allow)
                return True
            except (BridgeError, RuntimeError, OSError) as exc:
                log.warning("Could not complete permission request: %s", exc)
        return False

    def prompt(self, key, preference):
        request = self.pending.get(key)
        if not request: return
        tab, _ = key
        if tab.closed or tab is not self.window.current() or tab.at_home:
            self.finish(key, False)
            return
        gesture = "A user gesture was reported." if request["gesture"] else "No user gesture was reported."
        remembered = "\nA previous allow is remembered, but confirmation is required again." if preference == "allow" else ""
        dialog = QMessageBox(QMessageBox.Icon.Question, "Website permission",
            f"{request['origin']} requests {PERMISSION_KINDS[request['kind']]}.\n{gesture}{remembered}\n\nAllow this request?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self.window)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
        dialog.setEscapeButton(QMessageBox.StandardButton.No)
        checkbox = QCheckBox("Remember this decision", dialog)
        dialog.setCheckBox(checkbox)
        request["dialog"] = dialog
        dialog.finished.connect(lambda result: self.finish(key, result == QMessageBox.StandardButton.Yes.value, checkbox.isChecked()))
        dialog.open()

    def finish(self, key, allow, remember=False):
        request = self.pending.pop(key, None)
        if not request: return
        request["timer"].stop()
        request["timer"].deleteLater()
        dialog = request["dialog"]
        if dialog:
            dialog.finished.disconnect()
            dialog.close()
            dialog.deleteLater()
        tab, ident = key
        # A background or already-closed tab can never receive a grant.
        valid_context = not tab.closed and tab is self.window.current() and not tab.at_home
        allow = bool(allow and valid_context)
        remember = bool(remember and valid_context)
        responded = self.respond(tab, ident, allow)
        if remember and responded:
            origin, kind = request["origin"], request["kind"]
            decision = "allow" if allow else "deny"
            self.run_job("save", lambda: self.store.set(origin, kind, decision))

    def cancel(self, key):
        request = self.pending.pop(key, None)
        if not request: return
        request["timer"].stop(); request["timer"].deleteLater()
        if request["dialog"]:
            request["dialog"].finished.disconnect()
            request["dialog"].close(); request["dialog"].deleteLater()

    def cancel_tab(self, tab):
        for key in list(self.pending):
            if key[0] is tab: self.cancel(key)

    def show_review(self, parent=None):
        if self.review is None:
            self.review = PermissionReview(self, parent or self.window)
            self.review.finished.connect(self.review_closed)
        self.review.show()
        self.review.raise_()
        self.review.refresh()

    @Slot(int)
    def review_closed(self, _result):
        self.review = None


class PermissionReview(QDialog):
    def __init__(self, coordinator, parent):
        super().__init__(parent)
        self.coordinator = coordinator
        self.setWindowTitle("Website permissions")
        self.resize(640, 420)
        layout = QVBoxLayout(self)
        note = QLabel("Saved decisions for Parware-managed requests. Allow always requires confirmation. Reset returns to Ask. Existing WebView2 profile permissions are not shown or reset.", self)
        note.setWordWrap(True); layout.addWidget(note)
        self.items = QListWidget(self); layout.addWidget(self.items)
        self.status = QLabel(self); self.status.setWordWrap(True); layout.addWidget(self.status)
        row = QHBoxLayout(); layout.addLayout(row)
        self.reset = QPushButton("Reset selected", self); self.reset.clicked.connect(self.reset_selected); row.addWidget(self.reset)
        self.reset_all_button = QPushButton("Reset all", self); self.reset_all_button.clicked.connect(self.reset_all); row.addWidget(self.reset_all_button)
        close = QPushButton("Close", self); close.clicked.connect(self.close); row.addWidget(close)

    def refresh(self):
        self.status.setText("Loading…")
        self.coordinator.run_job("list", self.coordinator.store.list)

    def job_done(self, action, rows, error):
        if error:
            self.status.setText("Permission storage error: " + error); return
        if action != "list": self.refresh(); return
        self.items.clear()
        for origin, kind, decision in rows:
            item = QListWidgetItem(f"{origin} — {PERMISSION_KINDS.get(kind, 'Unknown')} — {decision}")
            item.setData(Qt.ItemDataRole.UserRole, (origin, kind))
            self.items.addItem(item)
        self.status.setText("No saved decisions." if not rows else "Select a decision to reset it to Ask.")

    def reset_selected(self):
        item = self.items.currentItem()
        if not item: return
        origin, kind = item.data(Qt.ItemDataRole.UserRole)
        self.coordinator.run_job("reset", lambda: self.coordinator.store.set(origin, kind, "ask"))

    def reset_all(self):
        if QMessageBox.question(self, "Reset permissions", "Reset all Parware-managed decisions to Ask?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.coordinator.run_job("reset_all", self.coordinator.store.reset_all)
