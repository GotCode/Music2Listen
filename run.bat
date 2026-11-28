@echo off
REM Music2Listen launcher for Windows
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv || python -m venv .venv
)
call .venv\Scripts\activate.bat
pip install -q --upgrade -r requirements.txt
where ffmpeg >nul 2>nul || echo WARNING: ffmpeg not found - install it (see README).
python app.py
