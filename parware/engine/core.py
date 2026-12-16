"""Application lifecycle for owned components, independent of the UI toolkit."""
import logging
from typing import Callable

log = logging.getLogger(__name__)


class Engine:
    """Own shutdown callbacks in reverse order; repeated shutdown is harmless."""
    def __init__(self):
        self._shutdown: list[Callable[[], None]] = []
        self._closed = False

    def own(self, shutdown: Callable[[], None]) -> None:
        if self._closed:
            raise RuntimeError("Engine has shut down")
        self._shutdown.append(shutdown)

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        while self._shutdown:
            callback = self._shutdown.pop()
            try:
                callback()
            except Exception:
                log.exception("Engine component shutdown failed")
