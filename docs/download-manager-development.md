# Download manager: implementation status

The existing browser still delegates destination selection to WebView2's default dialog.
The native bridge now has source-level support for retaining a bounded set of
`ICoreWebView2DownloadOperation` objects per tab, forwarding byte/state snapshots,
and accepting pause/resume/cancel requests. This code has NOT been compiled or
run on Windows. The existing WebView2 default download dialog remains in use;
An experimental Parware panel consumes snapshots and can request controls, but is
not Windows-verified and is not a replacement for the WebView2 default dialog.

`parware/downloads.py` provides a SQLite metadata store and validated state
model. The experimental panel queues received WebView2 snapshots to it off the
GUI thread. Missing/invalid snapshots and a crash before queued writes finish can
leave gaps; no actual WebView2 download has been tested here.
A paused/completed/failed/cancelled record must only come from a confirmed native
observation, not a button click. On restart, `mark_active_unknown()` can mark
previously active transfers unknown; it does not claim WebView2 resumed or
cancelled them. History deletion operates on metadata only, never files, and
refuses to remove active transfers. The store must be called on a worker thread,
not the Qt GUI thread. Source URLs, paths and failure text may contain sensitive
information and should remain private; URLs may contain tokens in query strings.

Remaining integration work before exposing a custom manager:

- Verify actual WebView2 state, progress and interruption events on Windows.
  Registrations remain owned by each native tab controller. When a tab with an
  observed active transfer is closed, the coordinator retains the hidden tab
  and its controller until all its observed transfers terminate. This is not
  true browser-level native ownership and has not been verified on Windows.
  A close now retains controllers while known queued download callbacks drain,
  but an event that WebView2 has not yet delivered can still race with closure;
  a transfer not yet observed can still be lost. Interrupted transfers may keep the hidden tab indefinitely.
  Tracking has a 256-operation per-tab limit. The new optional native export
  attempts to release completed and user-cancelled registrations after the
  Python event is delivered; resumable interruptions remain registered. This
  path has not been built or verified on Windows; older DLLs retain registrations
  until controller closure.
- Query actual pause/resume capability and report failures; do not optimistically
  represent a requested command as an observed state. Distinguish failed and
  cancelled only when supported by actual native information.
- Choose destinations through a safe, Windows-tested flow; protect existing
  files and concurrent duplicate names. Metadata IDs alone do not protect files.
  No atomic no-overwrite destination handling or final-file verification is
  currently implemented; the WebView2 default destination behavior remains.
- Verify serialized background database updates, coalescing and errors under
  load, tab closure and shutdown. Qt pool teardown can wait for outstanding work;
  crashes can lose pending updates. Define a privacy
  policy for sensitive paths, query strings and history retention.
- Build a responsive, accessible English/Arabic panel and integrate notifications,
  file/folder actions and metadata-only remove/clear confirmation. Preserve the
  WebView2 default dialog until the replacement is fully operational.
- Compile with MSVC and the official WebView2 SDK, and run Windows integration
  tests for actual bytes, pause/resume/cancel capabilities, failures, duplicate
  paths, tab closure, restart and safe cleanup. None were performed here.

## Ownership and destination investigation

The [official controller reference](https://learn.microsoft.com/en-us/microsoft-edge/webview2/reference/win32/icorewebview2controller)
says `Close` cleans up the WebView and that most methods fail and event handlers
stop afterward. The [download-operation reference](https://learn.microsoft.com/en-us/microsoft-edge/webview2/reference/win32/icorewebview2downloadoperation)
documents retaining an operation, state events and controls, but does not state
that a transfer or its events survive closing the originating controller. This is
not proof that independent survival is impossible: it remains unverified.
The current native `View` owns its operation map and the Python coordinator
retains a hidden tab/controller for known active transfers. This is not an
independent browser-level native manager. There remains a race before the first
callback is received, and interruptions can retain hidden tabs indefinitely.
Do not claim tab-close survival or terminal cleanup without Windows tests.

The [download-starting reference](https://learn.microsoft.com/en-us/microsoft-edge/webview2/reference/win32/icorewebview2downloadstartingeventargs)
explicitly warns that setting `ResultFilePath` to an existing file overwrites
it. Merely testing that a filename is free and then setting it is a race; an
empty reservation file can itself be overwritten. No exclusive destination
protocol has been implemented. The current implementation does not select the
path and cannot promise no overwrites or safe simultaneous duplicate names.
It now records a WebView2-reported completion as **unknown** with an explanatory
message; it does not issue a completion notification or enable Open file until
actual destination ownership and verification are implemented. Existing older
history rows are not retroactively verified.

The SQLite writer applies each flushed group in one transaction and rolls back
the group on a validation or transition error. Normal restart marks previously
active persisted entries unknown. This is not an explicit shutdown durability
barrier: queued updates can still be lost on exit or failure, a failed batch is
reported but not retried, and a crash can lose unflushed progress. Do not treat
this as reliable recovery for all shutdown paths.

## Ordered persistence and normal window shutdown

The downloads panel now submits SQLite work through `DownloadWriter`: one
worker runs at a time, and a failed operation remains at the front of the
queue so later state transitions cannot overtake it. On normal window close,
the controller closes its WebViews, queues unknown states for unfinished
transfers, flushes pending metadata, seals the queue, and defers closing the
window until the queue reports all writes completed. The GUI event loop is not
blocked while waiting. On a database error the window remains open and reports
the error; closing it again offers retry, cancel, or explicitly discarding
unsaved work. The downloads panel also has a retry-saving button. A permanently
invalid operation may require explicit discard; there is no export option.

This is **not** a crash-proof journal: a power loss, forced termination, or an
application exit path that bypasses the window close event can lose in-memory
updates. SQLite commit durability depends on the filesystem and storage device.
The barrier and recovery queue have QtCore tests on Linux but the actual Windows
Qt window, native callbacks and shutdown have not been tested. Native ownership,
file collision protection and final-destination verification remain unresolved.


## Destination observation and cleanup changes

After WebView2 reports completion, a background worker observes whether the
local destination is a regular file with the reported received-byte count. It
rejects final symlinks and network/extended paths, reports missing/inaccessible
paths and size mismatches, and never changes the record to completed. A size
match is **not** proof of provenance, integrity, exclusive ownership or
no-overwrite: an existing or replaced file may have the same size. Results are
only in memory and the check is not a safe publication mechanism. Network
filesystems exposed as local/mapped paths can still delay worker teardown.

Native code now attempts to sweep completed and user-cancelled watches on the
next DownloadStarting event, including watches whose Python snapshots could not
be delivered. Explicit release is idempotent after a sweep. Paused or other
interrupted operations remain retained because WebView2 may resume them. This
change has not been compiled or run on Windows and does not make ownership
independent from the originating controller. The controls are disabled if the
loaded bridge does not expose the download-action export.

At writer startup, recovery transactionally changes pre-existing `downloading`,
`paused`, and legacy `completed` rows to `unknown`. The old schema has no
verification provenance, so legacy completion cannot be treated as verified;
the rows and paths are retained and completed rows receive an explanation.
This is conservative metadata recovery, not restoration of the transfer. A
forced process exit can still lose snapshots waiting in memory.

A failure while installing native operation handlers now detaches and removes
the partially constructed watch; this is source-only until a Windows build and
real WebView2 tests confirm handler lifetime and error behavior.
