"""Explicit, on-demand controls for one top-level HTML media element."""
from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
from .bridge import BridgeError
from .media import media_script, parse_media_result


class MediaDialog(QDialog):
    def __init__(self, window, tab):
        super().__init__(window)
        self.window, self.tab = window, tab
        self.snapshot = None
        self.snapshot_generation = None
        self.pending = None
        self.pending_command = ""
        self.setWindowTitle(self.window.t("Media controls"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(500, 240)
        layout = QVBoxLayout(self)
        note = QLabel(self.window.t("Current tab · one top-level audio or video element only. Embedded frames and multiple players are not supported."), self)
        note.setWordWrap(True); layout.addWidget(note)
        self.info = QLabel(self.window.t("Refresh to inspect the current page."), self)
        self.info.setTextFormat(Qt.TextFormat.PlainText); self.info.setWordWrap(True); layout.addWidget(self.info)
        self.status = QLabel(self); self.status.setWordWrap(True); layout.addWidget(self.status)
        row = QHBoxLayout(); layout.addLayout(row)
        self.refresh_button = QPushButton(self.window.t("Refresh"), self)
        self.refresh_button.clicked.connect(lambda: self.request("refresh")); row.addWidget(self.refresh_button)
        self.buttons = {}
        for command, label in (("play", "Play"), ("pause", "Pause"), ("back", "−10 s"),
                               ("forward", "+10 s"), ("volume_down", "Volume −"), ("volume_up", "Volume +")):
            button = QPushButton(self.window.t(label), self)
            button.clicked.connect(lambda _checked=False, c=command: self.request(c))
            row.addWidget(button); self.buttons[command] = button
        self.timer = QTimer(self); self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.timeout)
        tab.bridge.media_result.connect(self.result)
        tab.changed.connect(self.update_controls)
        tab.disposed.connect(self.close)
        window.tabs.currentChanged.connect(self.update_controls)
        self.update_controls()

    def available(self):
        return (not self.tab.closed and self.tab is self.window.current() and self.tab.ready
                and not self.tab.at_home and not self.tab.loading and bool(self.tab.url) and bool(self.tab.bridge))

    @Slot()
    def update_controls(self, *_):
        available = self.available()
        if self.snapshot and (not available or (self.snapshot.href != self.tab.url or self.snapshot_generation != self.tab.media_generation)):
            self.snapshot = None
            self.info.setText(self.window.t("Page or active tab changed. Refresh media state."))
        self.refresh_button.setEnabled(available and self.pending is None)
        for button in self.buttons.values():
            button.setEnabled(available and self.snapshot is not None and self.pending is None)

    def request(self, command):
        if not self.available() or self.pending is not None: return
        if command != "refresh" and (not self.snapshot or self.snapshot.href != self.tab.url): return
        try:
            script = media_script(command, self.tab.url, self.snapshot.clock if command != "refresh" else None,
                                  self.snapshot.source if command != "refresh" else None)
            ident = self.tab.bridge.new_media_request_id()
            self.pending, self.pending_command = (ident, self.tab.url, self.tab.media_generation), command
            self.tab.bridge.execute_media_script(ident, script)
        except (BridgeError, ValueError, RuntimeError) as exc:
            self.pending = None
            self.status.setText(f"Media request failed: {exc}")
            self.update_controls()
            return
        self.status.setText(self.window.t("Waiting for WebView2…"))
        self.timer.start(15000)
        self.update_controls()

    @Slot(int, str)
    def result(self, ident, raw):
        if not self.pending or ident != self.pending[0]: return
        _, href, generation = self.pending
        command = self.pending_command
        self.pending = None; self.timer.stop()
        if not self.available() or self.tab.url != href or self.tab.media_generation != generation:
            self.snapshot = None
            self.status.setText(self.window.t("Page or active tab changed; response discarded."))
        else:
            try:
                self.snapshot = parse_media_result(raw, href)
                self.snapshot_generation = generation
                s = self.snapshot
                position = "unknown" if s.position is None else f"{s.position:.0f}s"
                duration = "unknown" if s.duration is None else f"{s.duration:.0f}s"
                self.info.setText(f"Page: {s.title or '(untitled)'}\n{self.window.t('Paused' if s.paused else 'Not paused')} · {position} / {duration}\nVolume: {s.volume:.0%}{' · media element muted' if s.muted else ''}")
                self.status.setText(self.window.t("Play requested; playback may be blocked. Refresh to check." if command == "play" else "State read from the page. Refresh for updates."))
            except ValueError as exc:
                self.snapshot = None
                self.status.setText(self.window.t(str(exc)))
        self.update_controls()

    def closeEvent(self, event):
        self.pending = None
        self.timer.stop()
        super().closeEvent(event)

    def timeout(self):
        self.pending = None; self.snapshot = None
        self.status.setText(self.window.t("WebView2 did not return a media response."))
        self.update_controls()
