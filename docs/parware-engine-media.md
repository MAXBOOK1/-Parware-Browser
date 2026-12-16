# Parware Engine, media and casting — development status

## Identity and architecture

Parware Engine is Parware's application platform, **not an independent HTML,
CSS, JavaScript or Chromium renderer**. Microsoft Edge WebView2 remains the
rendering and web media runtime. Architecture version: 0.1.

The current implementation is an incremental boundary, not a completed engine:

| Area | Current implementation / ownership | Status and replacement boundary |
| --- | --- | --- |
| Core | Parware `engine.core.Engine` owns shutdown callbacks in reverse order; `__main__` owns window shutdown. Python logging | Implemented for app shutdown; initialization and dependency management still live in the entry point and window. Errors are logged; callbacks continue after a failure. |
| Runtime | Parware `engine.runtime.Controller` protocol and injectable `Runtime` factory; `BrowserTab` creates its controller through it | Partially separated. Default adapter is `bridge.WebViewBridge`, with Qt signals, bridge errors and native HWND still visible in the tab. Runtime detection/version are not implemented. Replacing the runtime needs an adapter for these semantics. |
| Navigation | Parware `address.py`, `navigation.py` and per-tab event handling | Implemented for address/search, loading IDs, history navigation, errors, stop/reload; WebView2 error codes and redirects remain runtime-specific. |
| Tabs | Parware `tab.py`, `window.py`, `session.py` | Owns one native controller per tab, closes it on disposal, saves opt-in URL snapshots. Native ownership remains Windows/WebView2-dependent. |
| Network | WebView2 handles requests | Request monitoring, app-owned proxy configuration and connection diagnostics are not implemented. |
| Security | WebView2/Windows defaults; Parware validates saved URLs | No site permission manager, tracking-protection policy, website-data clearing, or app-owned permission storage. Not a complete security layer. |
| Storage | Parware `preferences.py`, `session.py`, `storage.py` | Preferences, URL sessions, bookmarks and history implemented; per-site settings and download metadata not implemented. WebView2 owns website data separately. |
| Media | WebView2 and website media controls | Parware-owned state, playback controls, PiP integration and system media integration are not implemented. |
| Diagnostics | Existing logs, error/status signals and settings information | Current tab readiness is shown, not a complete health check. No runtime version probe or performance/resource metrics. |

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

A future media adapter must receive actual, origin-scoped state and command
completion, cope with iframes, multiple media elements, navigation and tab
closure, validate untrusted page data, avoid exposing cross-origin content and
respect website user-gesture and PiP restrictions. No injected JavaScript,
background polling, fabricated state, or remote-control bridge is added here.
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
HTTP responses and WAV structure only. There is no automated Windows media or
WebView2 integration suite yet. Follow the build and runtime steps in
[the audit](windows-readiness-audit.md) and [Windows checklist](windows-webview2-verification.md).
Windows x64 C++ build, SDK linking, runtime version, real navigation, media,
PiP, media keys, downloads, permissions, cleanup and any casting to hardware are
all outstanding. No claim of production readiness is made.
