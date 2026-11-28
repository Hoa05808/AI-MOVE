@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Cai dat MovieRemake Studio ===
where ffmpeg >nul 2>nul || echo [CANH BAO] Chua tim thay ffmpeg trong PATH.
if not exist .venv (
  py -3.14 -m venv .venv 2>nul || python -m venv .venv
)
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if not exist .env copy .env.example .env >nul
echo.
echo Xong. Chay run.bat roi mo http://127.0.0.1:8770
pause
