@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Movie Translator Business System v2 - Cai dat ===
where py >nul 2>nul
if errorlevel 1 (
  echo Khong tim thay Python Launcher. Cai Python 3.11 x64 va chon Add Python to PATH.
  pause
  exit /b 1
)
py -3.11 --version
if errorlevel 1 (
  echo Can Python 3.11. Cai tu python.org va chon Add Python to PATH.
  pause
  exit /b 1
)
py -3.11 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
  echo Cai dat gap loi. Xem loi o tren va docs\USER_GUIDE_VI.md.
  pause
  exit /b 1
)
if not exist .env copy .env.example .env
if not exist data\projects mkdir data\projects
if not exist data\license_documents mkdir data\license_documents
echo.
echo Cai dat xong. Hay cai FFmpeg va Ollama theo huong dan, sau do chay run_web.bat.
pause
