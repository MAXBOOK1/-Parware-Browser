# Parware 1.15.7

Parware is an **in-development Windows desktop browser** using Python 3.13,
PySide6/Qt Widgets and a C++ bridge to Microsoft Edge WebView2. This repository
contains source for a functional browser shell, not a production-ready release.
**No Windows compilation or WebView2 runtime test has been performed in the
current environment.** Qt WebEngine is not used.

## Implemented in source

- Multiple WebView2 tabs, navigation, native Qt new-tab page and editable shortcuts.
- Searchable settings center, dark/light/system theme, accent, font, density,
  toolbar and English/Arabic interface settings.
- SQLite history and bookmarks, bookmark folders and optional bookmark bar.
- Opt-in restoration of top-level tab URLs and selected tab.
- Per-user profiles through WebView2; native error and process-failure events.
- Main-menu/Ctrl+J entry for WebView2's own downloads dialog (Windows-unverified).
- Profile-wide WebView2 cookie, disk-cache and site-data clearing (Windows-unverified).
- Per-tab WebView2 audio activity and mute control (Windows-unverified).
- App-managed website permission prompts and saved decisions (Windows-unverified;
  existing WebView2 profile decisions can bypass events).

All browser UI and native integrations still need Windows testing. A custom download manager,
complete permission/profile management, privacy protections, extensions, performance tools
and several other requested capabilities are **not implemented**. Unsupported
settings pages say so rather than pretending these features work. See the
[development status and feature checklist](docs/1.15.7-development-status.md),
[architecture](docs/architecture.md), [Windows readiness audit](docs/windows-readiness-audit.md), and [historical review](docs/code-review-1.15.7.md).

For the detailed, source-reviewed first build, diagnostics and smoke matrix, use the
[Windows first-build guide](docs/windows-first-build.md).

## Windows x64 build instructions

Requirements: Windows 10/11 x64, Python 3.13 x64, Visual Studio 2022 C++ build
tools with Windows SDK, CMake 3.21+, the Microsoft Edge WebView2 Evergreen
Runtime, and an extracted official `Microsoft.Web.WebView2` NuGet package.
In an x64 MSVC developer command prompt at the repository root:

```bat
py -3.13-64 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
set "WEBVIEW2_SDK_DIR=C:\path\to\extracted\Microsoft.Web.WebView2"
python tools\check_environment.py
cmake -S native -B build\native -G "Visual Studio 17 2022" -A x64
cmake --build build\native --config Release
copy /Y "build\native\Release\parware_webview2.dll" "parware\parware_webview2.dll"
python tools\check_environment.py --require-built
python -m unittest discover -s tests -v
python -m parware
```

`WEBVIEW2_SDK_DIR` must contain `build\native\include\WebView2.h` and
`build\native\x64\WebView2LoaderStatic.lib`. A matching Visual C++ runtime may
also be needed. Rebuild the DLL after updating the bridge. These instructions
have **not** been verified on Windows. No installer is currently provided.

## Testing

`python -m unittest discover -s tests -v` runs available tests. Offscreen Qt
window tests require working PySide6 Qt Widgets and system graphics libraries;
Linux users can set `QT_QPA_PLATFORM=offscreen`. Tests with fake bridge objects
are not WebView2 integration tests. Windows build, runtime, resize, accessibility,
permissions, downloads and shutdown must be tested separately before release.
See the [Windows WebView2 checklist](docs/windows-webview2-verification.md) and
its loopback-only manual test fixture.

### Parware Engine and media

Parware Engine is the browser's developing application platform, not a separate
rendering engine; it uses Microsoft Edge WebView2. See the [engine, media and
casting status](docs/parware-engine-media.md) for implemented boundaries and
unimplemented capabilities. Limited top-level HTML play/pause, seek and volume
commands are implemented in source but unverified; picture-in-picture integration,
Cast and AirPlay are not implemented or verified.
