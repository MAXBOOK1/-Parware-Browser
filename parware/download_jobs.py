"""Ordered asynchronous SQLite writes for the downloads manager.

A failed job stays at the front of the queue until explicitly retried; later
writes must not overtake it. The shutdown barrier reports completion only after
all previously queued transactions have succeeded.
"""
from collections import deque
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from .downloads import DownloadStore


class _Signals(QObject):
    finished = Signal(object, object, str)


class _Job(QRunnable):
    def __init__(self, path, operation, value):
        super().__init__()
        self.path, self.operation, self.value = path, operation, value
        self.signals = _Signals()

    def run(self):
        try:
            store = DownloadStore(self.path)
            if self.operation == "load": store.recover_unverified_history()
            elif self.operation == "save": store.save_many(self.value)
            elif self.operation == "remove": store.remove(self.value)
            elif self.operation == "clear": store.clear_history()
            else: raise ValueError("Invalid persistence operation")
            rows = store.history()
        except Exception as exc:
            self.signals.finished.emit(self, None, str(exc))
        else:
            self.signals.finished.emit(self, rows, "")


class DownloadWriter(QObject):
    rows_changed = Signal(object)
    error = Signal(str)
    drained = Signal()

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = Path(path) if path else None
        self.pool = QThreadPool(self); self.pool.setMaxThreadCount(1)
        self.queue = deque()
        self.active = None
        self.failure = ""
        self.sealed = False
        self._drain_reported = False

    def submit(self, operation, value=None):
        if self.sealed:
            raise RuntimeError("Download persistence is shutting down")
        self.queue.append((operation, value))
        self._pump()

    def _pump(self):
        if self.active is not None or self.failure:
            return
        if not self.queue:
            if self.sealed and not self._drain_reported:
                self._drain_reported = True
                self.drained.emit()
            return
        if not self.path:
            self.failure = "Download history location is unavailable."
            self.error.emit(self.failure)
            return
        operation, value = self.queue[0]
        self.active = job = _Job(self.path, operation, value)
        job.signals.finished.connect(self._finished)
        self.pool.start(job)

    @Slot(object, object, str)
    def _finished(self, job, rows, error):
        if job is not self.active:
            return
        self.active = None
        if error:
            self.failure = error
            self.error.emit(error)
            return
        self.queue.popleft()
        self.rows_changed.emit(rows)
        self._pump()

    def retry(self):
        self.failure = ""
        self._pump()

    def seal(self):
        """Reject new jobs and signal drained after all committed jobs finish."""
        self.sealed = True
        self._pump()
