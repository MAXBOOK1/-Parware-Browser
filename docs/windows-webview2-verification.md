> For the current first-build sequence and expected results, see [Windows first-build guide](windows-first-build.md). All Windows cases remain unverified.

# Windows WebView2 verification checklist

**Status:** none of the native Windows checks below have been run in this Linux
environment. This document is a test plan, not a feature-completion claim.
Follow the build steps in [README](../README.md) first and rebuild the DLL after
any bridge change. Record Windows, architecture, Python, PySide6, SDK and
Evergreen Runtime versions alongside each result. Run both Debug and Release.

For audit findings and exact build commands, see [Windows readiness audit](windows-readiness-audit.md).

## Local fixture

From the activated environment, run `python tools\webview_test_server.py` in a
separate terminal. Open `http://127.0.0.1:8765/` in Parware. The fixture listens
only on IPv4 loopback, serves a fixed attachment and an innocuous test cookie,
and exposes buttons for real browser permission requests. It does not generate
or simulate native WebView2 events, collect media, store the test download, or
report success on behalf of the browser. Stop it with Ctrl+C after testing.
Tests of the fixture only validate HTTP behavior; they do not test WebView2.
Use an isolated Windows test account and profile; do not use real private data.

## Initialization, ABI and lifecycle

- [ ] Verify DLL exports and ctypes calling convention against the x64 SDK.
      Run with matching Python 3.13 and PySide6; confirm an incompatible or old
      DLL reports a useful error, and rebuild after any API changes.
- [ ] Run with Evergreen Runtime installed, missing, damaged and incompatible;
      with invalid/unwritable user-data folder; and with wrong COM apartment.
      Confirm that no test hangs and that errors remain visible.
- [ ] Open many tabs; close during environment creation, controller creation,
      event registration, navigation and page loading. Repeat under a native
      debugger and verify callbacks after closure do not reach freed Python
      state, event handlers are removed, controllers close and HWNDs are freed.
- [ ] Check simultaneous same-profile tabs, UI responsiveness and thread
      affinity. Track memory, process and handle counts during repeated open/
      close cycles, including shutdown while native callbacks are pending.
- [ ] Exercise browser/render-process termination and unresponsive cases.
      Confirm user-visible error and recovery behavior; automatic recovery is
      not implemented. COM initialization is process-lifetime and currently not
      balanced with `CoUninitialize`; assess a safe shutdown sequence.

## Navigation, resize and sessions

- [ ] Visit the fixture, follow links, navigate redirects and unreachable hosts,
      reload, stop, go back/forward/home and open/close/switch multiple tabs.
      Verify loading state, errors and source/title correspond to the right tab,
      including overlapping and canceled navigations. Check keyboard focus and
      visibility on home-to-WebView transitions and high-DPI resizes.
- [ ] Enable session restoration, open several home and HTTP/S tabs, select a
      non-first tab, close and restart. Verify URLs and selected tab, including
      close during initialization, navigation failure, unavailable sites,
      malformed session JSON, unwritable storage and 50+ tabs. Restored native
      history stacks, scroll and page state are not currently implemented.
- [ ] Disable restoration; verify the file is removed, errors are surfaced if
      deletion fails, and no snapshot silently remains active. Check that
      sensitive query strings may be persisted unencrypted when enabled.

## Downloads — WebView2 default dialog (not yet verified)

- [ ] Use the fixture download link, then open Downloads in the main menu or
      press Ctrl+J. Verify the real WebView2 dialog, progress, available actions,
      history, download-start status message, missing runtime interface,
      home-page behavior and closing tabs.
      Parware receives a download-start event in source, but does not implement its own manager or download history;
      available controls and behavior belong to the WebView2 runtime.
- [ ] Future implementation must use the supported versioned WebView2 download
      interfaces, retain operations and event tokens for their actual lifetime,
      handle async deferrals and safe destinations, and revoke handlers on close.
      Test errors, duplicate paths, permissions, cancellation and shutdown. Do
      not show a progress UI until actual events and lifecycle have been verified.

## Permissions — implemented in source; Windows verification required

- [ ] Trigger geolocation, camera/microphone and notifications using the fixture.
      Verify real event delivery, explicit allow, deny, saved deny, Ask after
      reset, saved allow requiring confirmation again, and OS-level denial.
      Notification availability, hardware and prompts depend on runtime, OS,
      secure context and permissions. No permission category is Windows-verified.
- [ ] Test top-level and cross-origin iframe requests, duplicate/concurrent
      requests, navigation while pending, closing a tab/window, process failure,
      timeout, and an inaccessible or corrupted permissions database. Inspect
      native deferrals for completion and leaked callbacks with a debugger.
- [ ] Test with fresh and existing WebView2 profiles. Previously saved WebView2
      profile decisions can suppress future events and are not shown or reset by
      Parware's review UI. The application cannot guarantee interception of
      grants already stored in that profile. Versioned `SavesInProfile` support
      is required; when unavailable, event handling attempts to deny requests.
- [ ] Run the opt-in geolocation test below with location services enabled. It
      requires a runtime which raises a permission event for loopback; absence
      of the event is a failed test, not simulated success.

## Site data — implemented in source; not Windows-verified

- [ ] Use `/set-cookie`, then `/check-cookie`; in Settings → Privacy clear
      cookies and confirm completion before checking the cookie again. Repeat
      with disk cache and all site data, multiple tabs and restart. The action
      affects the shared WebView2 profile; Parware history is separate.
- [ ] Test missing `ICoreWebView2_13` / `ICoreWebView2Profile2`, initiation and
      completion failures, tab closure or runtime failure while clearing, and
      simultaneous attempts. A closed tab may leave the result unknown.
- [ ] Per-site cookie controls and clearing time ranges are not implemented.
      Test open connections, callbacks on shutdown and resulting profile state.
      API requires a compatible WebView2 SDK and runtime; no Windows test has run.

## Media and casting — not integrated yet

- [ ] On the fixture page, open Media controls, refresh, test play/pause, seek
      and volume, and verify results against the page controls. Test autoplay
      rejection, navigation and tab closure during a request, multiple media
      elements and iframe-only players. Play is a request, not confirmation.
- [ ] Play the fixture tone and verify the tab audio indicator and tab context-menu
      mute/unmute, including a muted but playing tab, multiple tabs, closure,
      unavailable `ICoreWebView2_8` and runtime failure.
- [ ] Use the local test tone described in [media architecture](parware-engine-media.md),
      then test a rights-cleared video, fullscreen, seek and tab shutdown. Record
      runtime, codecs and hardware; no playback result has been verified.
- [ ] Test website PiP and OS media keys separately; neither is a Parware feature.
- [ ] Do not report Cast/AirPlay or discovery support until a supported sender
      implementation has been verified against actual receiver hardware.

## Opt-in real WebView2 smoke test

After building and copying the Release DLL as described in the audit, run this
**separately** from unit tests in an interactive Windows desktop session:

```bat
set PARWARE_RUN_WEBVIEW2_TESTS=1
python -m unittest discover -s integration_tests -v
```

It creates a visible native Qt host, initializes the actual bridge, navigates to
an ephemeral loopback fixture, opens the default download dialog, requests a
cookie clear in a temporary profile, tests mute state and a fixture media snapshot/volume command, and closes the controller twice. A second
test requests real loopback geolocation and denies the actual permission event. This is a smoke
test only: it does not prove visible rendering, actual audio playback, completed
downloads, comprehensive permission handling, process teardown, resource leaks,
session restore, PiP or casting. The fixture DOM check proves only that script
execution can read the expected document; it does not prove pixels were shown. A skip is not a pass. It has not
been executed on Windows in this environment. Do not set `QT_QPA_PLATFORM` to
`offscreen` for it; use the manual checklist for the remaining checks.


## Visible rendering regression gate (manual, Windows required)

Record Windows version, display scaling, WebView2 Runtime, DLL build and commit.
Use an interactive desktop and confirm **visible page content**, not just a
URL, ready signal, successful navigation, DOM result or blank screenshot.

- [ ] Start the app and open https://example.com; visually confirm the heading
      and paragraph. Open https://www.google.com; visually confirm page content
      or record a network, policy or consent-page result.
- [ ] Navigate repeatedly between sites; switch between two populated tabs.
      Confirm the correct content is visible in each after every switch.
- [ ] Resize, maximize, restore, minimize and restore the window; verify content
      remains visible and fits the host. Repeat at different Windows scaling
      values and when moving between displays where available.
- [ ] Return home, navigate to a site again, close a loaded tab, create another,
      and repeat. Restart Parware and repeat including opt-in URL restoration.
- [ ] Record an observed blank area, stale content, crash or clipped page as a
      failure with steps, screenshots (redact personal information), and the
      corresponding status/error. Do not mark unperformed cases as passed.

The source shows a Qt native host, an inner child HWND, STA initialization,
asynchronous controller setup, client bounds, physical-pixel resizing and
process-failure callbacks. The exact successful Windows-side blank-page fix has
not been identified in this checkout. Controller visibility, HWND parenting,
DPI transitions, GPU composition and async timing still need real Windows
verification; a passing DOM/navigation test does not cover those risks.
