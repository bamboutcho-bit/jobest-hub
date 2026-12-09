@echo off
rem JoBestHub launcher for Windows: double-click this file.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 start.py %* & goto :end)
where python >nul 2>nul && (python start.py %* & goto :end)
echo JoBestHub needs Python 3.10 or newer: https://www.python.org/downloads/
echo Tick "Add python.exe to PATH" during installation.
:end
pause
