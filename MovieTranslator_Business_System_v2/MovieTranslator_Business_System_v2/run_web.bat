@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (
 echo Chua cai dat. Hay chay install.bat truoc.
 pause
 exit /b 1
)
call .venv\Scripts\activate.bat
start "Movie Translator" http://127.0.0.1:8765
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
pause
