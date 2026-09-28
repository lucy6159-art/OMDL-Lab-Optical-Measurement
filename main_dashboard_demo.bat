@echo off
cd /d "%~dp0"
python main_dashboard.py --demo
if errorlevel 1 pause
