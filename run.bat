@echo off
cd /d "%~dp0"
python shahmatanalyst.py %* || py shahmatanalyst.py %*
