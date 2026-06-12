@echo off
setlocal
cd /d "%~dp0"
echo [1/3] Preparing build environment...
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements-build.txt || exit /b 1
echo [2/3] Building Windows application...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --windowed --onedir ^
  --name SubtitleOverlay ^
  --add-data "subtitle_overlay\templates;subtitle_overlay\templates" ^
  --add-data "subtitle_overlay\static;subtitle_overlay\static" ^
  --collect-all faster_whisper ^
  --collect-all ctranslate2 ^
  --collect-all soundcard ^
  --collect-all opencc ^
  --hidden-import pystray._win32 ^
  launcher.py
if errorlevel 1 goto :error
if not exist "dist\SubtitleOverlay\models" mkdir "dist\SubtitleOverlay\models"
echo [3/3] Build complete.
echo.
echo Application: dist\SubtitleOverlay\SubtitleOverlay.exe
echo Models:     dist\SubtitleOverlay\models\MODEL_NAME\
echo.
echo Copy the entire dist\SubtitleOverlay folder when moving the application.
pause
exit /b 0

:error
echo.
echo Build failed. Review the messages above.
pause
exit /b 1
