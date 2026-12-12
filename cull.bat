@echo off
chcp 65001 >nul
rem Drag a folder onto this file, or run: cull.bat "C:\Photos\shoot" -r
python "%~dp0cull.py" %* -r
echo.
pause
