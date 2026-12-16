# Architecture and data flow

Parware is an in-development Qt Widgets application; the only web rendering
engine is Microsoft Edge WebView2. This description is source-level, not proof
of Windows runtime behavior.

- `parware/window.py` owns browser chrome, one `BrowserTab` per tab, settings,
  a serialized history thread pool, and opt-in session scheduling.
- `parware/tab.py` owns Qt home and WebView2 host widgets and translates per-tab
  native events into navigation state. `homepage.py` provides local search and
  shortcut controls; actual web navigation goes to the bridge.
- `parware/bridge.py` defines the ctypes ABI and signals. `native/` implements
  a Windows x64 C++ DLL with a child HWND and asynchronous WebView2 creation.
  Calls and callbacks must remain on the Qt GUI STA. Python explicitly activates
  queued callback delivery only after tab handlers are connected, drops pending callbacks on close, and invalidates
  the handle before native destruction. The native lifetime and
  cleanup model needs Windows build/stress verification.
- `storage.py` stores bookmarks, one-level bookmark folders, shortcuts and
  history in SQLite. Existing bookmark tables are migrated by adding a nullable
  folder reference; deleting a folder unfiles its bookmarks. Foreign keys are
  enabled per connection. History reads, removals and writes are serialized
  through a one-thread pool; bookmark and shortcut queries are synchronous.
- `preferences.py`, `session.py`, `theme.py`, `customization.py`, and `i18n.py`
  implement validated per-user UI settings, opt-in session snapshots, visual
  tokens, the settings center and English/Arabic chrome strings.

## Local data and privacy

Under Qt's local per-user application data directory, WebView2 uses `WebView2/`,
SQLite uses `library.sqlite3`, UI settings use `preferences.json`, and opt-in
sessions use `session.json`. Settings and session files use a flushed temporary
file and atomic replace. They are unencrypted. History and restored URLs can
include sensitive paths and query strings. The session saves at most 50 HTTP/S
URLs or home tabs and the selected index; it does not restore page state, scroll
position, native navigation stacks, or window geometry. The debounced session
write and settings/bookmark operations may briefly block the UI on slow storage.
Corrupt sessions are not overwritten automatically. Disabling restoration tries
to remove its file and reports deletion failures. Queued history can be lost on
abrupt termination. No private-browsing or data encryption is implemented.

The history clear command affects Parware's SQLite history only. It does **not**
clear WebView2 cookies, cache, profile, or site data. There is no implemented
tracking protection, permissions manager, download manager or extension manager.
See the development status for the current checklist and verification matrix.
