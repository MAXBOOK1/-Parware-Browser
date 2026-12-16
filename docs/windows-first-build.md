# First Windows x64 build and smoke test

**Source-reviewed instructions, not a verified Windows build.** They have not
been run on Windows. No native compilation, DLL loading or WebView2 execution
has been performed in this Linux environment. Record every failure, including
full output; do not report skips as passes. Do not use a personal browser profile
or real private data for the first test.

## Prerequisites

1. Windows 10/11 x64, an interactive desktop and network access. Install **x64
   Python 3.13** and the Python launcher. A 64-bit ARM Python process is not
   supported. Verify `py -3.13-64 --version`.
2. Install Visual Studio 2022 or Build Tools 2022 with **Desktop development with
   C++**, the MSVC v143 x64/x86 tools and a Windows 10/11 SDK. Open **x64 Native
   Tools Command Prompt for VS 2022**. `where cl` must show the compiler. CMake
   3.21+ must be on PATH; `cmake --version` prints its version.
3. Install the [Microsoft Edge WebView2 Evergreen Runtime](https://developer.microsoft.com/microsoft-edge/webview2/).
   Edge itself and the WebView2 SDK are not substitutes for the Runtime. The
   SDK's statically linked loader is not the Runtime. A registry record is only
   an installation hint, not proof initialization succeeds.
4. Obtain the official stable **Microsoft.Web.WebView2 NuGet SDK**. For a
   reproducible starting point, download version `1.0.2957.106` from
   [NuGet](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.2957.106)
   and extract the entire `.nupkg` archive. For example, this is an optional
   command in the **x64 Native Tools cmd.exe prompt**; it downloads the package
   as a ZIP and extracts it under your user directory:

   ```bat
   powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $pkg=Join-Path $env:TEMP 'Parware-WebView2-SDK-1.0.2957.106.zip'; Invoke-WebRequest -Uri 'https://www.nuget.org/api/v2/package/Microsoft.Web.WebView2/1.0.2957.106' -OutFile $pkg; Expand-Archive -LiteralPath $pkg -DestinationPath (Join-Path $env:USERPROFILE 'Parware-WebView2-SDK-1.0.2957.106') -Force"
   ```

   If the download is blocked, use the NuGet webpage's **Download package**,
   rename a copy from `.nupkg` to `.zip`, and extract it to the same directory.
   Alternatively use a separately extracted newer stable SDK and adjust the path
   below. The package root must directly contain `build\native\include\WebView2.h`
   and `build\native\x64\WebView2LoaderStatic.lib`. The bridge uses
   `ICoreWebView2PermissionRequestedEventArgs3`, introduced in stable SDK
   1.0.1661.34; the checker and CMake verify interface names exist, not that
   headers, libraries and installed runtime are compatible. See Microsoft's
   [SDK setup](https://learn.microsoft.com/en-us/microsoft-edge/webview2/how-to/machine-setup)
   and [runtime distribution](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)
   documentation.

## Configure, build, install locally and start

All following commands are for **cmd.exe**, not PowerShell, run at the repository
root in the same x64 Native Tools prompt. Replace the SDK path if needed.

```bat
py -3.13-64 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
set "WEBVIEW2_SDK_DIR=%USERPROFILE%\Parware-WebView2-SDK-1.0.2957.106"
python -c "import sys,sysconfig,struct; print(sys.version); print(sysconfig.get_platform(),struct.calcsize('P')*8)"
python -m pip show PySide6-Essentials shiboken6
where cl
cmake --version
python tools\check_environment.py
cmake -S native -B build\native -G "Visual Studio 17 2022" -A x64
cmake --build build\native --config Release
copy /Y "build\native\Release\parware_webview2.dll" "parware\parware_webview2.dll"
python tools\check_environment.py --require-built
dumpbin /exports "parware\parware_webview2.dll"
dumpbin /dependents "parware\parware_webview2.dll"
python -m unittest discover -s tests -v
python -m parware
```

Expected checkpoints:

- Python prints `3.13...`, `win-amd64 64`. PySide6 Essentials and its
  `shiboken6` dependency should import; `pip show` prints their versions.
- Before CMake, the checker may say `[INFO]` for missing CMake cache/DLL. All
  prerequisite checks must pass before proceeding. Its registry probe checks
  the documented Evergreen client ID in user/machine registry views; fixed
  version runtimes are not detected. Registry access can be inconclusive.
- Successful configuration ends with `Configuring done` and `Generating done`;
  successful build exits with code 0 and produces
  `build\native\Release\parware_webview2.dll`. The copy command should report
  `1 file(s) copied`. The checker with `--require-built` should report a VS
  2022/x64 cache and x64 PE DLL header. **This does not test exports, build
  provenance, freshness, dependencies, loading or runtime initialization.**
- `dumpbin /exports` should contain all `pw_*` names in
  `native\webview_bridge.h`, including `pw_media_script`,
  `pw_permission_response` and `pw_clear_website_data`. Inspect `/dependents`
  for missing dependencies. The Microsoft Visual C++ x64 redistributable may
  be required. `python -m unittest` prints the total, failures and skips;
  fake-bridge tests are not WebView2 tests. A clean run ends `OK`, optionally
  followed by `(skipped=N)`—record skips separately.
- Launch should show a Parware window and a ready new tab, not an initialization
  or DLL error. This outcome has not yet been observed on Windows.

The SDK environment variable must remain set when configuring or reconfiguring.
If it changes, rerun CMake configuration. Use a **fresh build directory** when
changing generator, platform or moving the repository; do not assume a stale
CMake cache or previously copied DLL matches current source. Release and Debug
are separate configurations; Debug may need the Visual Studio debug runtime.

## Automated Windows smoke tests

Close the running application. In the activated x64 prompt, on a real desktop
(not a service or `QT_QPA_PLATFORM=offscreen`), run:

```bat
set PARWARE_RUN_WEBVIEW2_TESTS=1
python -m unittest discover -s integration_tests -v
set PARWARE_RUN_WEBVIEW2_TESTS=
```

Expected: four named tests finish `ok`: DLL load and export lookup; bridge
initialization, loopback navigation/reload, mute, media snapshot/volume command,
default-download-dialog invocation and temporary-profile cookie-clear callback;
two independent native controllers with reload after one closes; and a real
loopback geolocation request followed by a deny decision. The final line should
be `OK`. A failed, timed-out or skipped test is **not** a pass. The geolocation
case depends on the OS location service, runtime behavior and policy; an event
not being raised is reported as failure, not fabricated. The tests do not prove
actual audio output, a completed download, per-origin permission persistence,
leak-free shutdown, an internet website or session restoration.

## Manual first-session smoke tests

In a second activated prompt at the repository root run
`python tools\webview_test_server.py` and keep it open. Expected line:
`Manual test fixture: http://127.0.0.1:8765/ (Ctrl+C to stop)`. Start Parware
with `python -m parware`. Then:

1. **Navigation:** enter `http://127.0.0.1:8765/`; expect the fixture title and
   links. Follow a link and use back, forward and reload; expect the correct
   page and no stuck loading state. Visit `https://example.com/` if network
   access allows it; expect a real page or record the exact navigation error.
2. **Tabs:** open two fixture tabs, switch, close one and reload the other;
   expect the remaining tab to work. Close a tab during loading; no crash is
   expected, but a single attempt is not a leak test.
3. **Bookmarks/history:** bookmark the fixture using the star; open Bookmarks
   and expect the entry, then open History after the visit has completed and
   expect the visit. These use Parware's SQLite store, not WebView2 history.
4. **Download:** click `Download a test file`, then menu → Downloads or Ctrl+J.
   Expect WebView2's own download dialog if the runtime supports it; inspect the
   saved `parware-test.txt` and its contents. The custom download manager is not
   implemented; progress/actions depend on WebView2.
5. **Permissions:** with a fresh test profile, click Request geolocation; expect
   a Parware prompt only if WebView2 emits an event and OS/policy permits it.
   Deny and inspect the fixture status. Test camera/microphone and notifications
   only with test devices and OS settings; availability varies. Review/reset
   Parware-managed decisions in Settings → Site Permissions. A saved allow still
   requires confirmation; old WebView2 profile permissions may suppress events
   and are not shown or reset by Parware.
6. **Website data:** open `/set-cookie`, then `/check-cookie`; expect `present`.
   In Settings → Privacy and Security choose Clear WebView2 website data →
   Cookies for all sites, confirm and wait for completion. Revisit
   `/check-cookie`; expect `absent`. This affects the shared WebView2 profile
   and may sign you out; it does **not** clear Parware's separate history.
7. **Media:** on the fixture page use its audio controls to play the test tone.
   Open main menu → Media controls → Refresh; expect a single top-level player
   snapshot, then try volume and pause/play while comparing with the website
   controls. `Play requested` is not proof playback succeeded. Test tab mute via
   the tab context menu; expect mute state only after a runtime notification.
8. **Shutdown/restart:** enable Settings → Startup → Restore previous session,
   open two fixture/home tabs, select one, close the application and relaunch.
   Expect URL tabs and selection restored; page state, scroll and WebView history
   are not restored. Stop the fixture with Ctrl+C. Repeat close during loading
   and watch for hangs/errors; resource-leak proof needs debugger/stress testing.

See the longer [verification checklist](windows-webview2-verification.md) for
edge cases and test limitations.

## Troubleshooting

- **`py -3.13-64` not found / wrong architecture:** install x64 Python 3.13;
  recreate the venv with it. Do not use Windows ARM64 Python or a 32-bit build.
- **`cl` missing or x86 target:** install v143 C++ tools and Windows SDK; reopen
  the x64 Native Tools prompt, reactivate the venv and set `WEBVIEW2_SDK_DIR`.
- **SDK missing/interface error:** point `WEBVIEW2_SDK_DIR` at the *package root*,
  not `build\native`, the Runtime folder or the `.nupkg` itself. Check both
  required paths and use a newer stable SDK. Reconfigure after changing it.
- **CMake generator/platform mismatch:** use a fresh, differently named build
  directory and `-G "Visual Studio 17 2022" -A x64`; copy from that directory.
  `--require-built` specifically checks the documented `build\native` path.
- **DLL missing, wrong architecture or incompatible API:** build Release, copy
  the fresh DLL to `parware\parware_webview2.dll`, inspect exports/dependencies
  with `dumpbin`, and ensure Python and the DLL are both x64. A header check
  alone is not a DLL-load test. Install the matching x64 VC++ runtime if needed.
- **Runtime registry failure:** install/repair Evergreen through Microsoft;
  registry detection can be inconclusive and does not prove a runtime loads.
  Do not delete registry keys as a troubleshooting step.
- **Fixture port already in use:** stop the other process using port 8765 before
  starting the fixture; do not expose it to the LAN. Unit/integration tests use
  an ephemeral loopback port instead.
- **Permission/media test fails:** capture the runtime version, OS privacy
  settings, actual dialog/error and whether the page is top-level. Results are
  runtime, OS and site dependent. Do not enable access or disable security to
  force a pass.

## Known blockers and boundaries

No Windows build/runtime verification has occurred. C++ compilation/linkage,
DLL ABI, runtime selection and GUI/thread/callback cleanup remain unproven.
COM initialization is not balanced with `CoUninitialize`; native shutdown,
async callbacks and resource leaks need Windows stress tests. Existing WebView2
permission decisions may suppress events; Parware's reset only affects its own
store. The on-demand media controls require exactly one top-level HTML media
element and do not cover iframe-only, shadow DOM or many protected/custom
players. PiP and Windows media integration are not implemented. The custom
download manager, Google Cast, AirPlay and device discovery are not implemented.
Parware is not an independent HTML renderer or a production-ready release.
