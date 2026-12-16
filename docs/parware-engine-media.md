# Parware Engine, media and casting — development status

## Identity and architecture

Parware Engine is Parware's application platform, **not an independent HTML,
CSS, JavaScript or Chromium renderer**. Microsoft Edge WebView2 remains the
rendering and web media runtime. Architecture version: 0.1.

The current implementation is an incremental boundary, not a completed engine:

| Area | Current implementation / ownership | Status and replacement boundary |
| --- | --- | --- |
| Core | Parware `engine.core.Engine` owns shutdown callbacks in reverse order; `__main__` owns window shutdown. Python logging | Implemented for app shutdown; initialization and dependency management still live in the entry point and window. Errors are logged; callbacks continue after a failure. |
| Runtime | Parware `engine.runtime.Controller` protocol and injectable `Runtime` factory; `BrowserTab` creates its controller through it | Partially separated. Default adapter is `bridge.WebViewBridge`, with Qt signals, bridge errors and native HWND still visible in the tab. Settings performs a best-effort asynchronous Evergreen registry probe, not a runtime load test; fixed-version runtime detection is not implemented. Replacing the runtime needs an adapter for these semantics. |
| Navigation | Parware `address.py`, `navigation.py` and per-tab event handling | Implemented for address/search, loading IDs, history navigation, errors, stop/reload; WebView2 error codes and redirects remain runtime-specific. |
| Tabs | Parware `tab.py`, `window.py`, `session.py` | Owns one native controller per tab, closes it on disposal, saves opt-in URL snapshots. Native ownership remains Windows/WebView2-dependent. |
| Network | WebView2 handles requests; Parware classifies top-level navigation error codes | Event-derived error diagnostics only, not an active connectivity probe. Request monitoring and app-owned proxy configuration are not implemented. |
| Security | WebView2/Windows defaults; Parware validates saved URLs | Profile-wide cookie, disk-cache and website-data clearing is implemented in source but unverified on Windows. App-managed permission requests and decisions are implemented in source but Windows-unverified; existing WebView2 profile decisions may bypass events and are not managed. No tracking-protection policy or per-site cookie controls. Not a complete security layer. |
| Storage | Parware `preferences.py`, `session.py`, `storage.py` | Preferences, URL sessions, bookmarks and history implemented; per-site settings and download metadata not implemented. WebView2 owns website data separately. |
| Media | WebView2 audio-state events and per-tab mute; website media controls | Audio/mute and limited on-demand top-level HTML media controls are source-implemented but Windows-unverified; PiP and system media integration are not implemented. |
| Diagnostics | Existing logs, error/status signals and settings information | Current tab readiness and best-effort Evergreen registry version are shown, not a complete health check. No performance/resource metrics. |

The Qt GUI thread owns WebView2 operations. Callbacks are queued until signals
are connected; tab shutdown closes the controller. Qt's event loop and native
async completion remain Windows-only verification items. Core shutdown does
not imply WebView2 environment/COM cleanup is fully resolved: see
[Windows audit](windows-readiness-audit.md). Storage, UI and the native bridge
are still coupled in places; the protocol is a starting point, not a guarantee
that an alternative renderer is drop-in compatible.

## Media playback and verification

WebView2 normally supplies the website's HTML media implementation. This
project does not modify DRM, licensing, autoplay or protected-content rules.
Per-tab audio activity and muting use `ICoreWebView2_8`, including actual
runtime change notifications; they do not indicate video playback or provide
play/pause/seek. A tab context-menu command changes WebView2 mute, with UI state
updated only by runtime events. This feature has not been Windows-tested.

No codec, hardware acceleration, fullscreen, playback, media-key or PiP
behavior has been validated in Parware on Windows. They depend on the runtime,
Windows, graphics drivers, device, media and website. Do not treat the existence
of WebView2 or the fixture as proof that playback works.

Run `python tools/webview_test_server.py` on the Windows test machine, then open
`http://127.0.0.1:8765/` in Parware. Use the page's native audio controls on the
one-second generated PCM/WAV tone: test play, pause, seek, mute, volume, repeat,
close tab during playback and shutdown. This tests a local unprotected audio
sample, not video, streaming, codecs, protected content, or native Parware
media controls. For video, use a suitable rights-cleared test file or site;
record format, codec, runtime, graphics driver, fullscreen and playback errors.
Test website-provided PiP only where offered, returning to tab, closing the tab
and quitting. A working website affordance must not be described as a Parware
PiP implementation. Windows media keys and OS media UI require separate tests.
Do not infer support from other WebView2 hosts.

The Media controls menu opens an on-demand controller for exactly one top-level
`audio` or `video` element in the active tab. A user action runs an asynchronous,
allowlisted `ExecuteScript` operation; no persistent script or polling is used.
The dialog shows page title (not media metadata), position, duration, playback
and element volume as reported by the page, and offers play/pause, ten-second
seek and volume steps. Values are untrusted and validated; unavailable or
multiple elements are reported rather than guessed. Scripts check the page URL
document time origin and media source, and stale callbacks are discarded on tab/navigation
changes. Play is a request, not a guarantee: autoplay policy or the site may
reject it. Refresh explicitly to see later changes. DOM state can be influenced
by the page and cannot be independently authenticated. The media source URL is
kept only in the dialog snapshot to guard commands; it is not displayed or
persisted. “Not paused” does not guarantee audio or video is advancing. Cross-origin frames,
shadow DOM, multiple elements, Web Audio players, protected/custom players and
media-session metadata are not supported. No DRM restrictions are bypassed.

A fuller media adapter needs real multi-frame lifetime tracking, stable player
identity, authenticated state where feasible and command completion. PiP via
`requestPictureInPicture` requires transient user activation and is subject to
website and runtime restrictions; a native toolbar gesture must not be assumed
to satisfy it. Parware has no PiP entry point or lifecycle integration.
Microsoft's [SMTC guidance](https://learn.microsoft.com/en-us/windows/apps/develop/media-playback/integrate-with-systemmediatransportcontrols)
describes MediaPlayer integration and manual integration for other playback
APIs; it does not establish that WebView2 playback exposes a usable session to
this host. Further documented API investigation and Windows tests are needed.

## Casting feasibility and privacy

**Google Cast: not implemented or verified.** Google's [Cast overview](https://developers.google.com/cast/docs/overview)
identifies Android, iOS and supported web sender platforms, and receiver
applications. Its [Web Sender setup](https://developers.google.com/cast/docs/web_sender)
requires a Cast-supported browser, HTTPS and receiver setup/registration where
applicable. The default receiver is available for limited scenarios; protected
or authenticated services may need their own receiver and rights. Chrome's
browser-level sender and discovery must not be assumed available in WebView2.
A Windows integration would first need a documented, supported sender path,
SDK terms/registration review, user consent, session and authentication handling,
network compatibility and real receiver tests. Receiver types include Cast
sticks, supported TVs and speakers; actual compatibility is unverified. Google
notes same-network requirements and discovery/authentication troubleshooting in
its [discovery guidance](https://developers.google.com/cast/docs/discovery).

**AirPlay: not implemented or verified.** Apple's [AirPlay guidance](https://developer.apple.com/airplay/)
describes AVFoundation and AVKit on Apple platforms. We have not established an
official general-purpose Windows sender SDK for this browser. A third-party
component may be needed, subject to support, licensing, security and protocol
review; no vendor or compatibility is asserted. Apple lists Apple TV, supported
speakers and smart TVs as possible receivers, not verified Parware targets.

**Discovery: not implemented.** No background scans, stored device inventory,
connection state or simulated device list exist. Future discovery must use a
supported protocol/SDK, be user-initiated or explicitly consented, scoped to
necessary services and interfaces, avoid persisting network identifiers, and
remove stale results. Only report connected after real session confirmation;
handle authentication errors, lost devices, disconnect and shutdown. No sender
or receiver hardware has been tested.

## Testing and completion gates

Run `python -m unittest discover -s tests -v` and report skips separately.
`tests/test_engine.py` exercises the runtime factory and core lifecycle using
fakes, not native Windows. `tests/test_webview_test_server.py` verifies fixture
HTTP responses and WAV structure only. The opt-in WebView2 smoke suite includes an isolated fixture media snapshot and volume command, but has not run on Windows. Follow the build and runtime steps in
[the audit](windows-readiness-audit.md) and [Windows checklist](windows-webview2-verification.md).
Windows x64 C++ build, SDK linking, runtime version, real navigation, media,
PiP, media keys, downloads, permissions, cleanup and any casting to hardware are
all outstanding. No claim of production readiness is made.

## Runtime and network diagnostics details

The Engine settings page queries the WebView2 Evergreen client registration in
the current-user and local-machine registry views using a background Qt worker.
A valid registered version means only that a registry entry exists; it does not
prove the runtime DLL can load or initialize. An inaccessible or malformed entry
is reported as unknown; absent Evergreen registration does not rule out a fixed
version runtime. The page's controller status reflects the selected tab when
the page is refreshed and is not a comprehensive health check. Version probing
and the settings UI have not been tested on Windows.

The network diagnostic translates the runtime's reported top-level navigation
error code into a short description (including certificate, DNS, timeout and
proxy authentication cases), retaining the original numeric code. This follows
[Microsoft's error-status reference](https://learn.microsoft.com/en-us/microsoft-edge/webview2/reference/winrt/microsoft_web_webview2_core/corewebview2weberrorstatus?view=webview2-winrt-1.0.2903.40).
It performs no network requests, cannot diagnose overall connectivity, and does
not override TLS decisions. Actual WebView2 event delivery remains unverified.
