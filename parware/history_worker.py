"""Serialized history operations, sharing the browser's single-thread pool."""
from PySide6.QtCore import QObject, QRunnable, Signal


class HistorySignals(QObject):
    completed = Signal(object, object, str)


class HistoryJob(QRunnable):
    def __init__(self, store, operation, value=None):
        super().__init__()
        self.store, self.operation, self.value = store, operation, value
        self.signals = HistorySignals()

    def run(self):
        try:
            if self.operation == "delete": self.store.delete_history(self.value)
            elif self.operation == "clear": self.store.clear_history(self.value)
            rows = self.store.history()
        except Exception as exc:
            self.signals.completed.emit(id(self), None, str(exc))
        else:
            self.signals.completed.emit(id(self), rows, "")
