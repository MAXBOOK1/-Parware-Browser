# Downloads: Windows verification (not yet performed)

Use a disposable Windows 10/11 x64 test account with an isolated Parware
profile, no private files, and an interactive desktop. Follow
[the first-build guide](windows-first-build.md) for Python 3.13 x64, VS 2022,
the Windows SDK, CMake, official WebView2 SDK and Evergreen Runtime. In an x64
Native Tools **cmd.exe** prompt at the repository root, set `WEBVIEW2_SDK_DIR`
to the extracted SDK package root and run `tools\verify_windows_downloads.bat`.
**This builds and overwrites the local native DLL.** Record full command output,
Python/PySide6, Windows, SDK, Runtime, commit and uncommitted changes. A skip,
failed build, or timeout is not a pass. The script and checklist are unverified.

The automated integration suite currently does **not** assert a real completed
download, actual bytes, pause/resume/cancel, tab-close continuation, screenshot
rendering, safe destinations, or shutdown races. It only covers other limited
bridge smoke checks. The checks below are manual and should not be marked as
passes merely because navigation or a download-start event succeeded.

Start `python tools\webview_test_server.py` in another activated prompt; keep it
open. Start Parware with `python -m parware`. Use the fixture download link and
only disposable files/directories. Inspect actual output on disk, not just UI.

- [ ] Verify a download starts, appears in Parware and WebView2's own dialog,
      and shows real byte updates. Record whether total bytes and speed appear.
- [ ] With a suitably slow controlled server, exercise pause, resume when
      `CanResume` permits it, cancel, network failure and automatic resumption.
      Compare displayed status with WebView2 and disk; note actual failures.
- [ ] Start two downloads simultaneously, close their originating tab before,
      during and immediately after the first callback; observe final files,
      events, controller/handler cleanup and the remaining tab. Current code
      retains the controller for observed downloads, not browser-level native
      ownership, and cannot guarantee survival. Test interruptions separately.
- [ ] Use duplicate filenames and pre-existing sentinel files **only in the
      disposable account/directory**. Current code does not control or protect
      destinations, so do not rely on no-overwrite behavior. Inspect contents;
      a detected overwrite is a failure. Do not test on valuable files.
- [ ] Close the application while downloads and SQLite writes are pending.
      Restart and inspect history; incomplete states must not become completed.
      Exercise database access failure and normal-close retry. Force-quit and
      power loss can lose queued work; do not use these tests with real data.
- [ ] Test Clear/Remove, missing files, file/folder open, RTL/LTR, small window,
      and repeated downloads past the earlier per-tab tracking limit. Confirm no
      crash or UI freeze. Do not delete downloaded files when clearing history.
- [ ] Confirm a WebView2-reported completion currently remains unknown in the
      Parware panel: destination ownership/verification are not implemented.
      Do not mark completion verification passed until they are implemented.

Stop the fixture with Ctrl+C. Run tests under a Windows debugger and check
callback lifetime and resources after closing tabs, during shutdown and after
runtime failure. Record results and unresolved defects; this project is not
ready to claim a production-quality download manager.
