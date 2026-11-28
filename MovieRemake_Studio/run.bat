@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Chua cai dat. Hay chay install.bat truoc.
  pause
  exit /b 1
)
start "" http://127.0.0.1:8770
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8770
pause
