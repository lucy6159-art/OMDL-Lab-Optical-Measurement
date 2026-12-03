@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE="
if exist "C:\ProgramData\anaconda3\python.exe" set "PYTHON_EXE=C:\ProgramData\anaconda3\python.exe"
if not defined PYTHON_EXE if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PYTHON_EXE=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PYTHON_EXE for /f "delims=" %%P in ('where python 2^>nul') do if not defined PYTHON_EXE set "PYTHON_EXE=%%P"

if not defined PYTHON_EXE (
  echo [ERROR] Python executable not found.
  echo Install Python/Anaconda or add python.exe to PATH.
  pause
  exit /b 1
)

"%PYTHON_EXE%" "%~dp0main_dashboard.py" --demo
if errorlevel 1 (
  echo.
  echo [ERROR] Demo failed to start.
  pause
)
endlocal
