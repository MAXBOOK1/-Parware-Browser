# Phase 1 compatibility report

Status: **Windows 11: user-reported 24 passed, 0 failed, 0 errors on the
tested revision. Windows 10: untested.**
This is a local compatibility probe, not a released browser or security
certification. No browser tabs, privacy mode, Shields, settings, or online
browsing are provided.

## User-reported Windows 11 results

- Tested revision: `3eb7fef3602bbaa8291b9ae00231f405f7fd84d2`. The user
  reports testing the exact Phase 1 ZIP subsequently committed as this revision;
  this agent did not independently perform the Windows run.
- Full suite: **24 passed, 0 failures, 0 errors**, as reported by the user.
  Diagnostics reported an empty `errors` array. The raw text test log was not
  archived; the Windows 11 build number and complete current-run diagnostics
  were not supplied.
- The successful suite included the WebEngine fallback shutdown test and the
  QApplication initialization regression test. The fallback test checks the
  observed window, view, page, and profile destruction, worker exit, absence of
  the specific profile/page warning, and termination of recorded WebEngine PIDs.
- In the earlier reported Windows 11 test environment: CPython 3.13.14 x64,
  PySide6 6.12.1, Qt WebEngine 6.140.0, and Chromium 140.0.7339.264. The Qt
  runtime check in the suite expects Qt 6.12.1; the exact runtime diagnostics
  from the latest passing run were not supplied. WebEngine's security-patch
  version was not supplied.
- The earlier 13-test run loaded the local fixture and checked DOM, resources,
  and subprocesses, but emitted a profile/page shutdown warning. An intermediate
  16-test run reported 15 passes and a polling error, with the worker loading
  successfully and the warning absent. A subsequent 16-test run was reported as
  passing before the latest 24-test verification.
- Windows 10 remains a target, not a verified platform. Until its testing is
  complete, supporting it is a compatibility commitment without test evidence;
  no Windows 10 support is being removed by this change.

## Target and dependencies

Target: standard GIL-enabled CPython 3.13 x64 on Windows 10 1809+ and Windows
11 x64. Qt 6.12 documentation lists these Windows configurations, subject to
module-specific restrictions: https://doc.qt.io/qt-6/supported-platforms.html.
This is upstream documentation, not a test result for Parware.

Runtime packages are pinned in `requirements-windows-lock.txt`:

| Package | Version |
| --- | --- |
| PySide6 | 6.12.1 |
| PySide6-WebEngine | 6.12.1.140 |
| PySide6-Addons | 6.12.1 |
| PySide6-Essentials | 6.12.1 |
| PySide6-Pdf | 6.12.1.140 |
| shiboken6 | 6.12.1 |

The PySide6 metapackage requires the PDF and WebEngine distributions. The lock
contains the Windows x64 wheels' SHA-256 hashes from PyPI; the actual downloads
were verified by pip's hash-checking mode in this Linux environment. The lock is
for runtime only; `pyproject.toml` build-system dependencies are not locked and
building a wheel is outside this phase. Tests use Python's standard `unittest`.

## Windows execution instructions

From a clean checkout and an interactive Windows x64 desktop, with standard
CPython 3.13 x64 installed:

```powershell
py -3.13 -m venv $env:TEMP\parware-phase1-venv
$python = "$env:TEMP\parware-phase1-venv\Scripts\python.exe"
& $python -m pip install --require-hashes --only-binary=:all: -r requirements-windows-lock.txt
& $python -m pip check
$env:PYTHONPATH = (Resolve-Path src).Path
$env:PYTHONDONTWRITEBYTECODE = "1"
& $python -m parware --diagnostics
& $python -m unittest discover -s tests -v
& $python -m parware
```

The probe loads only `tests/fixtures/webengine_smoke.html` from the source
checkout. It is not currently a packaged application; retain the fixture beside
`src` when running it. Capture the running window as evidence separately and
record OS build, architecture, Python patch version and the diagnostics output.
The automated smoke test checks the local page's title and DOM content, resource
files, and an application-owned WebEngine subprocess via Windows PowerShell/CIM.
A desktop screenshot and visual inspection remain manual checks. No sandbox
bypass is permitted.

## Observed results in this workspace

### Unsupported environment checks

- System: Linux x86-64, CPython 3.11.2; no interactive display and no Windows
  environment. This is **not the target platform or interpreter**.
- Command: `PYTHONPATH=src:/tmp/parware-phase1/deps PYTHONDONTWRITEBYTECODE=1
  python -m unittest discover -s tests -v`. Latest result: 23 tests, 15 passed,
  2 failed, 1 error, 5 skipped; exit code 1. Platform and interpreter checks
  fail because this environment is Linux/Python 3.11, and WebEngine import
  fails as described below. Windows integration tests are skipped.
- Twelve lifecycle regression tests using stand-ins passed; they verify control
  flow, not real WebEngine behavior. A separate subprocess test using real
  QtCore QObjects passed: with deferred window deletion deliberately skipped,
  the fallback destroyed the QObject tree and page before profile. This is not
  a WebEngine or Windows integration test. The real QtCore test also verifies
  that cleanup is rejected from a manually delivered Qt event.
- A temporary Linux installation of the six requested-version packages passed
  the package-version and Qt-version checks and reported Qt runtime `6.12.1`.
  These are Linux observations, not Windows compatibility results.
- The diagnostics command and application launch each exited 1 due to the
  WebEngine import error. These observations predate the newest regression file.

### Application execution failure in this environment

- `QWebEngineView` import failed: `libGL.so.1` is missing in this Linux image.
  The application therefore did not start, and no rendering or screenshot was
  obtained. This is an actual failure of the attempted Linux run, but its cause
  is a missing system library; it does not establish a Windows application defect.
- WebEngine runtime, Chromium and Chromium security-patch versions: **unknown**.
  The functions could not be imported because of the missing library. Do not
  derive the actual Chromium build from a distribution version number.

### Dependency and resource observations
- Windows wheel download with `pip download --platform win_amd64
  --python-version 3.13 --implementation cp --abi cp313 --only-binary=:all:
  --require-hashes -r requirements-windows-lock.txt` succeeded. This checks
  resolution and hashes, **not Windows execution**.
- Static ZIP inspection found `PySide6/QtWebEngineProcess.exe`, the main and
  100%/200% WebEngine resource packs, WebEngine locale files in the Windows
  WebEngine wheel, and `PySide6/resources/icudtl.dat` in the Essentials wheel.
  This static inspection alone does not verify runtime discovery or launch;
  the user-reported Windows 11 suite includes runtime resource and subprocess tests.
- Attempt to obtain a separate CPython 3.13 Linux runtime from a GitHub release
  failed because the release-assets host could not be reached. No sandbox
  disabling was attempted.

## Outstanding acceptance gates

1. Run the suite and fallback test independently on Windows 10 x64, including
   1809 if available. Confirm ownership destruction, no shutdown warning, and
   subprocess exit.
2. Capture actual runtime Qt WebEngine and Chromium versions, running subprocess,
   resource locations, and screenshots on each test environment.
3. Investigate any missing runtime prerequisites and report failures rather than
   using flags that weaken the Chromium sandbox.
4. Verify distribution packaging, media codecs and DRM behavior, licenses,
   security maintenance, and clean-machine installation in their later phases.

## Cleanup limits

Normal cleanup and the fallback only request profile destruction after Qt reports
that the window, view, and page wrappers are invalid. The fallback synchronously
destroys the owning window outside Qt event callbacks; it never directly deletes
the page. This handles an undelivered deferred-delete event, but it cannot ensure
safe native teardown in an unrecoverable Qt failure, a damaged/reparented QObject
tree, interpreter shutdown, a process crash, or forced termination. If a child
survives, the code raises without explicitly deleting the profile; Qt or Python
may still destroy application-owned objects when the process subsequently exits.
The user reports a successful Windows 11 WebEngine fallback shutdown test;
Windows 10 remains untested. A native failure in which Qt does not destroy an
owned child is not safely reproducible as an automated integration test; the
stand-in test only exercises the guard logic.

The Windows 11 report is limited to the user-reported environment and tested
revision. No Windows 10 or general security verification is claimed.
