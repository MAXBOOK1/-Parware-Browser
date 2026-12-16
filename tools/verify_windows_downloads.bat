@echo off
setlocal
rem Run in an x64 VS 2022 Native Tools cmd prompt, at an interactive desktop.
rem This builds and overwrites the local parware\parware_webview2.dll.
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo ERROR: Create and populate the Python 3.13 x64 virtual environment first.
  exit /b 1
)
call ".venv\Scripts\activate.bat"
if not defined WEBVIEW2_SDK_DIR (
  echo ERROR: Set WEBVIEW2_SDK_DIR to the extracted official WebView2 SDK package root.
  exit /b 1
)
echo === Prerequisites ===
python tools\check_environment.py
if errorlevel 1 exit /b 1
echo === Configure and build native bridge ===
cmake -S native -B build\native -G "Visual Studio 17 2022" -A x64
if errorlevel 1 exit /b 1
cmake --build build\native --config Release
if errorlevel 1 exit /b 1
copy /Y "build\native\Release\parware_webview2.dll" "parware\parware_webview2.dll"
if errorlevel 1 exit /b 1
python tools\check_environment.py --require-built
if errorlevel 1 exit /b 1
echo === Python tests ===
python -m unittest discover -s tests -v
if errorlevel 1 exit /b 1
echo === Existing WebView2 smoke tests ===
set "PARWARE_RUN_WEBVIEW2_TESTS=1"
python -m unittest discover -s integration_tests -v
if errorlevel 1 exit /b 1
echo.
echo Automated tests above do NOT verify download lifecycle, file safety, or visual rendering.
echo Continue with docs\downloads-windows-verification.md. Do not treat a skip as a pass.
endlocal
