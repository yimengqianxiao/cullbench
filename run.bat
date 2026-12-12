@echo off
rem Launch SelectionDesk from source (requires: pip install -r requirements.txt)
cd /d "%~dp0"
python selection_desk.py %*
if errorlevel 1 pause
