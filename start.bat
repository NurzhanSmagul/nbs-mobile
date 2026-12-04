@echo off
cd /d "%~dp0"
where ffmpeg >nul 2>nul || echo [!] FFmpeg not found. Install it first: winget install Gyan.FFmpeg
python -m pip install --upgrade -r requirements.txt
python app.py
pause
