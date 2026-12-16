# Parware 1.15.7 code review

> Historical review of commit 078b063 and its fixes; subsequent changes are
> described in `1.15.7-development-status.md`.

Scope: native bridge, Qt tab/window lifecycle, navigation, SQLite, build and
tests. Reviewed on Linux using Python 3.11; this is **not a Windows build,
WebView2 runtime test, memory-leak test, or security audit**. The application
is not production-ready.

## Confirmed defects corrected in this review

1. **Navigation completion replay (data integrity):** `NavigationState` accepted
   a second completion for an already completed ID, allowing a duplicate history
   record, and accepted a late failure for that ID. Completion and failure now
   require an active matching navigation. A failed completion lacking a separate
   error event now displays a failure rather than remaining at “Loading…”. Unit
   tests exercise these cases and overlapping IDs.
2. **STA contract not enforced (thread safety):** a module-global COM initialization
   flag previously allowed bridge methods or a second view to be called on another
   thread without initializing that thread's COM apartment. Construction, native
   calls, and destruction now reject calls outside the Qt application thread.
   A QtCore test uses a fake DLL and a worker thread; native callbacks and Windows
   COM remain untested.
3. **URL validation inconsistencies:** explicit URLs containing whitespace or an
   empty user-info component such as `https://@example.com` were accepted. Both
   address input and persistent library validation now reject those cases. This is
   input validation, not a policy governing links, redirects, or all URL syntax.
4. **Target architecture guard:** the CMake pointer-size check alone accepted
   64-bit ARM targets while linking an x64 loader. The native translation unit now
   explicitly requires the MSVC x64 target. This guard has not been built with MSVC.
5. **Startup with no writable data location:** navigation controls previously
   remained enabled with no tab. The window now refreshes control state even
   when tab creation fails; its regression test requires Qt Widgets.

## Remaining findings and limitations

- **Critical — Windows integration unverified.** C++ headers, linking, ABI,
  WebView2 runtime behavior, native HWND sizing/focus/visibility, callbacks,
  navigation, and destruction have never been validated in the target environment.
  The Linux check against a third-party copy of an older WebView2 header only
  corroborated two event handler signatures, not SDK compatibility. Build and run
  the documented Windows test matrix before relying on the browser.
- **High — callback/lifetime and memory behavior remains unproven.** C++ handlers
  retain a `shared_ptr<View>` and `close()` attempts to unregister handlers and
  close the controller; closed checks prevent late async completions from invoking
  Python. Removal/close HRESULTs are ignored and there is no Windows stress/leak
  test. Partial subscription failures remain allocated until the tab is closed.
  COM initialization is process-lifetime and is not balanced with CoUninitialize;
  verify an orderly shutdown design before embedding/reusing the bridge. The
  current interface assumes all callbacks occur on the creating STA.
- **High — persistence and privacy are incomplete.** History is stored in plain
  SQLite, including query strings; it has no UI for clearing history, retention
  policy, private mode, encryption, or profile isolation. History is asynchronous
  and queued; abrupt process termination may lose pending writes. Bookmark and
  library operations run on the UI thread with a two-second SQLite busy timeout.
  There is no explicit application-level queue-drain protocol at shutdown.
- **High — security and recovery are incomplete.** WebView2 permissions and other
  default settings are not audited; there is no permissions UI, ad/tracker
  blocking, download manager, process recovery or session restoration. A browser
  process failure disables the affected tab; reopening is manual. No production
  privacy or security claims are justified.
- **Medium — navigation and per-tab state need real-engine coverage.** Each tab
  owns its bridge, navigation state and view; toolbars switch with the selected
  tab. ID-based filtering ignores superseded completions, but history uses the
  latest source/title known on completion and can miss same-document changes or
  record an old title. Redirects, concurrent tab startup, overlapping navigations,
  cross-tab visibility, and tab closure during callbacks have not been tested on
  WebView2. The current loading indicator is a static glyph, not progress.
- **Medium — diagnostics and handling are limited.** Several COM property getters
  and cleanup calls ignore HRESULTs; navigation errors show numeric WebView2 codes.
  Event registration failures produce an error but have no retry path. Callback
  event IDs/signatures are manually mirrored across the C header and Python; the
  fake-DLL test does not prove binary compatibility.
- **Medium — UI testing is incomplete.** Four offscreen Qt window tests cannot
  run here because Qt Widgets cannot load `libGL.so.1`. The tests that do run use
  QtCore or pure Python; fake objects are not browser integration tests. Keyboard
  focus, accessibility, DPI, Arabic/RTL and native context menus are unverified.
  Arabic, customization UI, downloads, and several other requested features are
  not implemented rather than mock implementations.

## Checks performed

- `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v`:
  20 passed, 4 skipped (missing `libGL.so.1`). Includes a fake-DLL QtCore interface
  and thread-guard test; no real native DLL is loaded.
- `python3 -m compileall -q parware tests tools`: passed on Python 3.11.
- `.venv/bin/ruff check --select F,E9 parware tests tools`: passed for selected
  undefined-name/import/syntax rules; not a full style or type check.
- `.venv/bin/cppcheck --platform=win64 --std=c++17 --enable=warning,performance,portability --suppress=missingIncludeSystem -D_M_X64 -I native --error-exitcode=1 native/webview_bridge.cpp`:
  no findings with Windows/WebView2 headers unavailable; this is incomplete
  static analysis, not compilation.
- Linux CMake configure correctly stopped at the Windows x64 platform guard.
  MSVC, Python 3.13, Windows SDK, official WebView2 SDK, and runtime are unavailable.

See `1.15.7-development-status.md` for build instructions and the outstanding
Windows test matrix. Tests in this report reflect this specific environment and
review run, not continuous validation.
