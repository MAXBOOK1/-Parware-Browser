> Historical audit: subsequent source changes supersede some findings below. The current setup and limitations are in [Windows first-build guide](windows-first-build.md). No Windows build has been verified.

# Parware 1.15.7 Windows-readiness audit

## Scope and verdict

Reviewed the current source and commits `83dd8e0`, `ebc6076`, `fb2da1d`,
`aca93cc`, `4a4838b`, `31cf77f` and `04a55d3`: the native DLL/CMake project,
ctypes interface, Qt tab/window lifecycle, session persistence, prerequisite
checker, tests, dependency metadata and current build documentation.

**Verdict: not yet demonstrated Windows-ready.** This audit ran on Debian Linux
with Python 3.11.2, not Windows or Python 3.13. No MSVC compiler, Windows SDK,
official WebView2 SDK, or WebView2 Runtime was present. No Windows binary was
built or loaded and no actual WebView2 navigation, teardown, or memory test ran.
The existing Qt window tests also could not run because `libGL.so.1` is missing.
The fake DLL tests exercise Python contracts only.

## Confirmed source issues fixed in this audit

1. **Callback connection race.** A queued callback could be dispatched in a
   nested message loop before `BrowserTab` connected its handlers. The bridge
   now buffers callbacks until explicit `activate()` after all handlers are
   connected. A QtCore/fake-DLL test runs a nested event loop during creation,
   checks event order, thread enforcement, close/reentrancy and late callbacks.
   This does not demonstrate real WebView2 callback behavior.
2. **Shutdown without a window close event.** An event-loop exit or exception
   could bypass tab shutdown. Window shutdown is now idempotent and is called
   from both the close event and the application entry point's `finally` block.
   A fake-application test covers normal and exceptional loop exit. Real Qt
   teardown, pending WebView2 callbacks and leak behavior remain unverified.
3. **Python architecture not checked.** The build links an x64 loader but the
   checker could accept x86 or ARM64 Python and select a non-x64 SDK library.
   The entry point now checks the Windows x64 Python ABI, and the checker
   independently reports it and checks the x64 SDK layout. Tests cover x86,
   ARM64, x64 and Linux identifiers with mocks; no Windows launcher was tested.
4. **Pending tab reopen lost its target.** Reopen/duplicate used the displayed
   URL, empty before initialization. They now use the session target. A Qt window
   regression test was added but skipped here; real pending-tab behavior needs
   Windows verification.

## Confirmed limitations and outstanding risks

- **Native ABI/build not proven.** Header exports use `extern "C"`, `__cdecl`,
  `HWND`, wide strings and 32-bit `HRESULT`/event values; Python configures
  `ctypes.CDLL`, `c_void_p`, `c_wchar_p`, `c_int32` and `CFUNCTYPE`. These are
  source-level observations, not a verified binary ABI. Windows `wchar_t`,
  exports, compiler/linker settings and dependency resolution must be tested.
- **Runtime lifetime and leaks.** Python closes the native handle on tab/window
  shutdown; C++ marks `View` closed, removes registered handlers, calls controller
  `Close()`, releases COM pointers and destroys its child HWND. Async closures
  hold `shared_ptr<View>`. Handler-removal, `Close()`, some HWND calls and several
  COM property getters ignore return codes. Failed partial subscription remains
  allocated until the tab closes. No Windows stress test confirms these paths,
  callback memory lifetime, HWND visibility, or controller/process cleanup.
- **COM accounting.** `CoInitializeEx(COINIT_APARTMENTTHREADED)` is called once
  for the process's GUI thread; its successful initialization is not balanced
  by `CoUninitialize`. A safe approach must account for pending async callbacks
  before changing it. The bridge assumes every native call/callback stays on the
  creating Qt GUI STA; unexpected callbacks are logged and dropped.
- **Error recovery.** A missing/mismatched DLL or missing export raises a Python
  `BridgeError`; native initialization errors report HRESULT codes. Browser
  process failure disables the tab, with manual reopening. There is no automatic
  recovery. Several native getter failures can leave incomplete state or generic
  diagnostics, and exception behavior inside native callbacks is untested.
- **Session limitations.** Snapshots are opt-in, debounced, atomically replaced,
  and validate up to 50 HTTP/S URLs or home tabs and the selected index. They
  do not restore WebView2 history, scroll, page state or window geometry. Invalid
  files stop restoration without automatic overwrite; save failures are shown in
  the status bar. Data is unencrypted and can include query strings. Simultaneous
  sessions, power loss, close during navigation/initialization, and actual
  WebView2 restore are not tested. Pending history worker tasks and shutdown
  behavior also require stress tests.
- **Unsupported integrations.** There is no custom download manager, complete permission/profile management,
  profile switcher or automatic crash recovery. Permission handling and
  profile-wide data clearing are now implemented in source but Windows-unverified. Clearing Parware history does not clear WebView2 profile data.
- **SDK/version and compatibility.** `WEBVIEW2_SDK_DIR` is unpinned and the
  checker inspects required interface names and files; it cannot establish SDK/Runtime compatibility.
  PySide6 is constrained to `>=6.8,<7`, not locked to a tested version. The
  Evergreen Runtime registry check does not detect fixed-version deployments.
  No packaged installer, update mechanism or supported release matrix exists.

## Required Windows dependencies

- Windows 10/11 x64, **x64 Python 3.13**, and the Windows Python launcher.
- PySide6 Essentials and its installed shiboken dependencies from
  `requirements.txt`; Qt Widgets must load successfully.
- Visual Studio 2022 C++ build tools, x64 MSVC toolset, Windows SDK, CMake
  3.21 or newer, and the appropriate Microsoft Visual C++ x64 runtime.
- Official Microsoft Edge WebView2 Evergreen Runtime and an extracted
  `Microsoft.Web.WebView2` NuGet package. `WEBVIEW2_SDK_DIR` points to the
  extracted package root. CMake requires `build/native/include/WebView2.h` and
  `build/native/x64/WebView2LoaderStatic.lib`, and links that static loader plus
  `ole32`, `user32`, `version` and `shlwapi` with the normal MSVC system libraries.
  Static loader linkage does **not** bundle the WebView2 Runtime.

These are source-derived requirements; the exact SDK version, linking and VC
redistributable behavior must be confirmed on Windows.

## Exact Windows build steps (not executed here)

Open an **x64 Native Tools Command Prompt for VS 2022**, go to the repository
root, replace the SDK path with the extracted package directory, and run:

```bat
py -3.13-64 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
set "WEBVIEW2_SDK_DIR=C:\path\to\extracted\Microsoft.Web.WebView2"
python -c "import struct,sys,sysconfig; print(sys.version, sysconfig.get_platform(), struct.calcsize('P')*8)"
python tools\check_environment.py
cmake -S native -B build\native -G "Visual Studio 17 2022" -A x64
cmake --build build\native --config Release
copy /Y "build\native\Release\parware_webview2.dll" "parware\parware_webview2.dll"
dumpbin /exports "parware\parware_webview2.dll"
dumpbin /dependents "parware\parware_webview2.dll"
python -m unittest discover -s tests -v
python -m parware
```

Confirm the Python platform is `win-amd64` with 64-bit pointers. Check the
exports for all `pw_*` functions declared in `native/webview_bridge.h`, and
resolve any missing runtime DLL dependencies. Build Debug separately with
`cmake --build build\native --config Debug` and copy that DLL when testing it.
If a build directory was configured for another generator/platform, use a fresh
build directory. A checker pass is not a build or runtime pass.

## Exact runtime verification steps (not executed here)

1. In a second activated x64 prompt at the same repository root, run
   `python tools\webview_test_server.py`; leave it running on loopback.
2. Start the Release application with `python -m parware`. Navigate to
   `http://127.0.0.1:8765/`, follow links, use back/forward/reload/stop, then
   switch between several new tabs and the home page. Test resizing and DPI.
3. In settings choose **Restore previous session**, open at least two fixture
   and home tabs, select a non-first tab, close the window, restart, and verify
   URLs and selected tab. Repeat with malformed/unwritable session storage and
   close during initialization/navigation. Disable restore and check deletion.
4. From the fixture, try the download and permission buttons and cookie links;
   record actual WebView2 behavior without claiming custom management exists.
   Verify Parware's clear-history action does not claim to clear WebView2 data.
5. With a debugger and a Windows process/handle monitor, repeatedly create and
   close tabs during initialization and active requests, then exit the window
   and also exit the event loop directly. Record crashes, handles, processes,
   pending callbacks, errors and memory. Repeat after renderer/browser failures.
6. Test missing runtime, mismatched/old DLL, bad profile paths, both build
   configurations, English/Arabic, keyboard focus and accessibility on both
   Windows 10 and 11. Stop the fixture with Ctrl+C. Detailed download/permission/
   data and cleanup cases are in [the WebView2 checklist](windows-webview2-verification.md).

## Checks executed in this environment

- `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v`:
  43 passed and 13 skipped. All skipped tests require Qt Widgets, which fails to
  load `libGL.so.1`. QtCore fake-DLL tests and HTTP fixture tests are not Windows
  or WebView2 tests.
- `.venv/bin/ruff check --select F,E9 parware tests tools` and
  `python3 -m compileall -q parware tests tools`: passed on Python 3.11.
- Cppcheck 2.22 with Windows platform assumptions reported no findings, but the
  Windows/WebView2 headers were unavailable; this was not compilation. Linux
  CMake configuration correctly stopped at the Windows x64 guard.
- `tools/check_environment.py` reported Linux, Python 3.11, missing Qt Widgets
  system library, MSVC, SDK and runtime; CMake was present in the virtualenv.
