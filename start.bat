@echo off
setlocal
cd /d "%~dp0"
title NetOps Quest - Lab Server

set "VENV_PY=%~dp0.venv\Scripts\python.exe"
if not exist "%VENV_PY%" (
    echo [INFO] Local .venv not found, will use system Python 3.12+ ^(64-bit^).
    set "VENV_PY="
    call :findpy
    if errorlevel 1 (
        echo [ERROR] Python 3.12+ ^(64-bit^) is required but not found.
        echo         Install 64-bit Python 3.12+ or run scripts\setup_env.ps1 first.
        pause
        exit /b 1
    )
)

call :runpy -c "import fastapi, uvicorn, websockets, yaml, cryptography" >nul 2>nul
if errorlevel 1 (
    echo [INFO] Installing dependencies from requirements.txt ...
    call :runpy -m pip install -r requirements.txt --prefer-binary
    if errorlevel 1 (
        echo [ERROR] Dependency installation failed. Check the messages above.
        pause
        exit /b 1
    )
)

echo.
echo  NetOps Quest is starting on http://127.0.0.1:8080
echo  Browser will open automatically. Keep this window open while playing.
echo  Press Ctrl+C to stop the server.
echo.

call :runpy -m game %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
    echo.
    echo [ERROR] Server exited with code %RC%. See the traceback above.
    pause
)
endlocal & exit /b %RC%

:findpy
where py >nul 2>nul
if not errorlevel 1 (
    for %%V in (3.13 3.12 3) do (
        py -%%V -c "import sys; assert sys.version_info >= (3, 12) and sys.maxsize > 2**32" >nul 2>nul
        if not errorlevel 1 (
            set "SYS_PY=py -%%V"
            exit /b 0
        )
    )
)
python -c "import sys; assert sys.version_info >= (3, 12) and sys.maxsize > 2**32" >nul 2>nul
if not errorlevel 1 (
    set "SYS_PY=python"
    exit /b 0
)
exit /b 1

:runpy
if defined VENV_PY (
    "%VENV_PY%" %*
) else (
    %SYS_PY% %*
)
exit /b %ERRORLEVEL%
