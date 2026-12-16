"""Boundary for creating a tab's native rendering controller.

A controller is created and used on the Qt GUI thread. Its owner must connect
signals before activate() and call close() exactly when the tab is disposed.
"""
from pathlib import Path
from typing import Any, Callable, Protocol


class Controller(Protocol):
    # Signals provide Qt's connect interface; concrete runtime owns their types.
    ready: Any
    error: Any
    source_changed: Any
    title_changed: Any
    navigation_started: Any
    navigation_completed: Any
    navigation_error: Any
    history_changed: Any
    process_failed: Any
    website_data_cleared: Any
    download_started: Any
    permission_requested: Any
    permission_canceled: Any
    audio_state_changed: Any
    media_result: Any

    def activate(self) -> None: ...
    def close(self) -> None: ...
    def resize(self, width: int, height: int) -> None: ...
    def navigate(self, url: str) -> None: ...
    def back(self) -> None: ...
    def forward(self) -> None: ...
    def reload(self) -> None: ...
    def stop(self) -> None: ...
    def open_downloads(self) -> None: ...
    def clear_website_data(self, kind: int) -> None: ...
    def permission_response(self, request_id: int, allow: bool) -> None: ...
    def set_audio_muted(self, muted: bool) -> None: ...
    def new_media_request_id(self) -> int: ...
    def execute_media_script(self, request_id: int, script: str) -> None: ...


class Runtime:
    """Injectable controller factory; does not assert runtime availability."""
    def __init__(self, factory: Callable[..., Controller]):
        self._factory = factory

    def create_controller(self, hwnd: int, profile: Path, dll: Path, parent: Any) -> Controller:
        return self._factory(hwnd, profile, dll, parent)
