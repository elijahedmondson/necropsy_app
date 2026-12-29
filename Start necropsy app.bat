@echo off
REM Start the necropsy application and open it in the default browser.
REM For local use on one machine. On a shared server, run it as a service
REM instead - see DEPLOYMENT.md.

cd /d "%~dp0"
title NASA GCR Necropsy and Pathology

where py >nul 2>nul
if %errorlevel%==0 (set PY=py) else (set PY=python)

%PY% --version >nul 2>nul
if errorlevel 1 (
  echo.
  echo Python was not found on this machine.
  echo Install Python 3.10 or newer, then run this again.
  echo.
  pause
  exit /b 1
)

%PY% -c "import fastapi" >nul 2>nul
if errorlevel 1 (
  echo.
  echo Installing the required packages, one moment...
  %PY% -m pip install -r requirements.txt
  if errorlevel 1 (
    echo.
    echo The install failed. If this is a network or proxy problem, see the
    echo "Getting started" section of README.md.
    echo.
    pause
    exit /b 1
  )
)

echo.
echo ===============================================================
echo   NASA GCR Necropsy and Pathology
echo.
echo   Opening http://127.0.0.1:8000 in your browser.
echo   Leave this window open. Closing it stops the application.
echo   Press Ctrl+C to stop.
echo ===============================================================
echo.

REM Give the server a moment to bind before the browser asks for the page.
start "" /b cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000"

%PY% run.py

echo.
echo The application has stopped.
pause
