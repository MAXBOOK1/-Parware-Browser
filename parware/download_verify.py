"""Inspect a destination without assuming it was created by this download.

A matching path and byte count are evidence only: they do not establish file
provenance, protect against overwrite, or prevent replacement after inspection.
"""
from dataclasses import dataclass
import os
import stat


@dataclass(frozen=True)
class DestinationObservation:
    outcome: str
    size: int | None = None


def inspect_destination(path, received):
    if not isinstance(path, str) or not path or '\x00' in path or not os.path.isabs(path):
        return DestinationObservation('invalid-path')
    # Avoid probing remote/network paths from a background worker which could
    # hang indefinitely during shutdown. Extended Windows paths are excluded too.
    if path.startswith(('\\\\', '//')):
        return DestinationObservation('unsupported-path')
    if type(received) is not int or received < 0:
        return DestinationObservation('invalid-size')
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return DestinationObservation('missing')
    except OSError:
        return DestinationObservation('inaccessible')
    if not stat.S_ISREG(info.st_mode):
        return DestinationObservation('not-regular-file')
    if info.st_size != received:
        return DestinationObservation('size-mismatch', info.st_size)
    return DestinationObservation('size-match', info.st_size)


# Qt wrapper keeps filesystem I/O off the GUI thread.
from PySide6.QtCore import QObject, QRunnable, Signal  # noqa: E402


class _ProbeSignals(QObject):
    finished = Signal(object, object)


class DestinationProbe(QRunnable):
    def __init__(self, ident, path, received):
        super().__init__()
        self.ident, self.path, self.received = ident, path, received
        self.signals = _ProbeSignals()

    def run(self):
        self.signals.finished.emit(self, inspect_destination(self.path, self.received))
