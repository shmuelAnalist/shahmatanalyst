@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Running ShahmatAnalyst with Python 3.12 so errors are visible...
echo.
py -3.12 -X faulthandler shahmatanalyst.py
echo.
echo ---- ShahmatAnalyst stopped. Take a screenshot of this window. ----
pause
