# Phase 1 compatibility report

Status: **Windows 11 results reported by the user for the earlier revision;
shutdown fix not yet verified on Windows. Windows 10 remains untested.** This
report describes a local compatibility probe, not a released browser or a security
certification. No browser tabs, privacy mode, Shields, settings, or online
browsing are provided.

The user reported 13 passing tests on Windows 11 using Python 3.13.14 x64 and
PySide6 6.12.1, with Qt WebEngine 6.140.0 and Chromium 140.0.7339.264. Local
HTML rendering, DOM, resources, and subprocess checks passed in that run, but
a profile/page shutdown warning appeared. This agent did not perform that run;
it predates the current lifecycle changes and does not verify those changes.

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

## Windows execution instructions (not yet run for the shutdown fix)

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
  python -m unittest discover -s tests -v`. Result after the lifecycle changes:
  16 tests, 10 passed, 2 failed, 1 error, 3 skipped; exit code 1. The two failures
  are the target interpreter and platform checks (Python 3.11 on Linux, not 3.13
  on Windows). All three Windows desktop tests were skipped. The error is the
  WebEngine import failure described below. These outcomes do not verify Windows
  behavior.
- Eight lifecycle regression tests passed using Qt stand-ins, including cleanup
  control flow and retaining the profile when page destruction is not observed.
  These are isolated logic checks, not proof of QObject destruction or real
  WebEngine behavior. A separate QtCore QObject experiment confirmed deferred
  child-before-parent deletion on this Linux installation; it did not create a
  WebEngine page or test subprocess shutdown.
- A temporary Linux installation of the six requested-version packages passed
  the package-version and Qt-version checks and reported Qt runtime `6.12.1`.
  These are Linux observations, not Windows compatibility results.
- The diagnostics command and application launch each exited 1 due to the
  WebEngine import error. Syntax parsing succeeded for all 7 Python files.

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
  Their successful runtime discovery and subprocess launch are unverified.
- Attempt to obtain a separate CPython 3.13 Linux runtime from a GitHub release
  failed because the release-assets host could not be reached. No sandbox
  disabling was attempted.

## Outstanding acceptance gates

1. Run the full revised test suite and visual checks on Windows 11, confirming
   page/view/profile destruction, no shutdown warning, and subprocess exit.
   Run independently on Windows 10 x64, including 1809 if available.
2. Capture actual runtime Qt WebEngine and Chromium versions, running subprocess,
   resource locations, and screenshots on each test environment.
3. Investigate any missing runtime prerequisites and report failures rather than
   using flags that weaken the Chromium sandbox.
4. Verify distribution packaging, media codecs and DRM behavior, licenses,
   security maintenance, and clean-machine installation in their later phases.

No claim of Windows compatibility, working local rendering, or security
verification is made until those tests have passed.
