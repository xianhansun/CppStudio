@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\check.py"
set "RESULT=%errorlevel%"
if not "%RESULT%"=="0" echo 自检未通过，请查看 reports\selftest.txt
pause
exit /b %RESULT%
