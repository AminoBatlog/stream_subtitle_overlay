@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || exit /b 1
)
echo Installing CUDA-enabled PyTorch 2.11.0 from the official PyTorch index...
".venv\Scripts\python.exe" -m pip install --upgrade ^
  torch==2.11.0+cu130 torchaudio==2.11.0+cu130 ^
  --index-url https://download.pytorch.org/whl/cu130
if errorlevel 1 (
  echo CUDA PyTorch installation failed.
  pause
  exit /b 1
)
echo Installing FunASR and the remaining dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements-funasr.txt
if errorlevel 1 (
  echo FunASR installation failed.
  pause
  exit /b 1
)
echo FunASR installation complete. Restart Subtitle Overlay and select FunASR Paraformer.
pause
