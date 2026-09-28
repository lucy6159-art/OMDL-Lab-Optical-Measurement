@echo off
cd /d "%~dp0"
python omdl_csv_analyzer.py
if errorlevel 1 pause
