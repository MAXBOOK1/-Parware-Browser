"""Validation for snapshots emitted by the native WebView2 bridge."""
from dataclasses import dataclass


@dataclass(frozen=True)
class DownloadSnapshot:
    operation_id: int
    state: int
    reason: int
    received: int
    total: int | None
    can_resume: bool
    url: str
    path: str


def parse_download_snapshot(operation_id, payload):
    if type(operation_id) is not int or operation_id < 1 or not isinstance(payload, str):
        raise ValueError("Invalid download event")
    parts = payload.split("\n")
    if len(parts) != 7 or any("\r" in part or "\x00" in part for part in parts):
        raise ValueError("Invalid download snapshot")
    try:
        state, reason, received, total = map(int, parts[:4])
    except ValueError as exc:
        raise ValueError("Invalid download numbers") from exc
    if state not in (0, 1, 2) or reason < 0 or received < 0 or total < -1 or parts[4] not in ("0", "1"):
        raise ValueError("Invalid download state")
    if not parts[5] or not parts[6] or len(parts[5]) > 8192 or len(parts[6]) > 32767:
        raise ValueError("Invalid download metadata")
    return DownloadSnapshot(operation_id, state, reason, received, None if total == -1 else total,
                            parts[4] == "1", parts[5], parts[6])


def observed_status(snapshot):
    """Map only confirmed completion/cancellation; other interruptions are unknown."""
    if snapshot.state == 0: return "downloading"
    if snapshot.state == 2: return "completed"
    if snapshot.reason == 26: return "cancelled"
    if snapshot.reason == 28: return "paused"
    return "unknown"


def unverified_persisted_status(snapshot):
    """Do not certify a file based solely on a WebView2 completion event.

    Until safe destination ownership and verification exist, a browser-reported
    completion is distinct from a verified file on disk.
    """
    state = observed_status(snapshot)
    return "unknown" if state == "completed" else state
