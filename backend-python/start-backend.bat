@echo off
cd /d %~dp0
if exist "%~dp0.env.push" set "VAPID_ENV_FILE=%~dp0.env.push"
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
pause
