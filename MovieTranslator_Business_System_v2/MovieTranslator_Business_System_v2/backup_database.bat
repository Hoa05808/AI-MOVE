@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist backups mkdir backups
powershell -NoProfile -Command "$stamp=Get-Date -Format yyyyMMdd_HHmmss; Copy-Item 'data\database.sqlite3' ('backups\database_'+$stamp+'.sqlite3'); Write-Host 'Da sao luu database.'"
pause
