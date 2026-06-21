@echo off
REM ========================================
REM  OCR Backend Server
REM ========================================
REM  Activates PaddleOCR-Server conda env and starts FastAPI on port 8080.
REM
REM  Conda path detection order:
REM    1. .conda_path cached file
REM    2. Common install locations
REM    3. Drive letter scan
REM    4. Manual prompt
REM ========================================

REM Force UTF-8 codepage to handle non-ASCII paths in env values.
chcp 65001 >nul 2>&1

setlocal enabledelayedexpansion

echo ========================================
echo   OCR Backend Server
echo ========================================
echo.

REM ============================================================
REM  Step 0: Resolve Anaconda path
REM ============================================================
set "CONDA_PATH_FILE=%~dp0.conda_path"
set "CONDA_ROOT="

REM 0a - Read cached path
if exist "%CONDA_PATH_FILE%" (
    for /f "usebackq delims=" %%i in ("%CONDA_PATH_FILE%") do (
        set "SAVED=%%i"
    )
    if exist "!SAVED!\condabin\conda.bat" set "CONDA_ROOT=!SAVED!"
    if not defined CONDA_ROOT if exist "!SAVED!\Scripts\conda.exe" set "CONDA_ROOT=!SAVED!"
    if defined CONDA_ROOT (
        echo   Using cached Anaconda: !CONDA_ROOT!
    ) else (
        echo   [WARN] Cached path invalid, re-detecting...
    )
)

REM 0b - Common paths
if not defined CONDA_ROOT if exist "%USERPROFILE%\Anaconda3\condabin\conda.bat" set "CONDA_ROOT=%USERPROFILE%\Anaconda3"
if not defined CONDA_ROOT if exist "%USERPROFILE%\miniconda3\condabin\conda.bat" set "CONDA_ROOT=%USERPROFILE%\miniconda3"
if not defined CONDA_ROOT if exist "%USERPROFILE%\Miniconda3\condabin\conda.bat" set "CONDA_ROOT=%USERPROFILE%\Miniconda3"
if not defined CONDA_ROOT if exist "D:\SOFTWARE\Anaconda\condabin\conda.bat" set "CONDA_ROOT=D:\SOFTWARE\Anaconda"
if not defined CONDA_ROOT if exist "%PROGRAMDATA%\Anaconda3\condabin\conda.bat" set "CONDA_ROOT=%PROGRAMDATA%\Anaconda3"
if not defined CONDA_ROOT if exist "%PROGRAMDATA%\miniconda3\condabin\conda.bat" set "CONDA_ROOT=%PROGRAMDATA%\miniconda3"
if not defined CONDA_ROOT if exist "%PROGRAMDATA%\Miniconda3\condabin\conda.bat" set "CONDA_ROOT=%PROGRAMDATA%\Miniconda3"

REM 0c - Scan drive roots
if not defined CONDA_ROOT (
    for %%D in (C D E F G H I J K) do (
        if not defined CONDA_ROOT if exist "%%D:\Anaconda3\condabin\conda.bat" set "CONDA_ROOT=%%D:\Anaconda3"
        if not defined CONDA_ROOT if exist "%%D:\Anaconda\condabin\conda.bat" set "CONDA_ROOT=%%D:\Anaconda"
        if not defined CONDA_ROOT if exist "%%D:\miniconda3\condabin\conda.bat" set "CONDA_ROOT=%%D:\miniconda3"
        if not defined CONDA_ROOT if exist "%%D:\Miniconda3\condabin\conda.bat" set "CONDA_ROOT=%%D:\Miniconda3"
    )
)

REM 0d - Manual prompt
if not defined CONDA_ROOT (
    echo.
    echo   Anaconda / Miniconda not found automatically.
    echo   Please enter your installation path.
    echo   Example: D:\SOFTWARE\Anaconda
    echo.
    :prompt_conda
    set "CONDA_ROOT="
    set /p "CONDA_ROOT=Path: "
    if "!CONDA_ROOT!"=="" goto :prompt_conda
    set "CONDA_ROOT=!CONDA_ROOT:"=!"
    if "!CONDA_ROOT:~-1!"=="\" set "CONDA_ROOT=!CONDA_ROOT:~0,-1!"
    if not exist "!CONDA_ROOT!\condabin\conda.bat" if not exist "!CONDA_ROOT!\Scripts\conda.exe" (
        echo   [ERROR] conda.bat / conda.exe not found at "!CONDA_ROOT!"
        goto :prompt_conda
    )
    echo !CONDA_ROOT!>"%CONDA_PATH_FILE%"
    echo   Path saved.
)

set "CONDA_CMD="
if exist "!CONDA_ROOT!\condabin\conda.bat" set "CONDA_CMD=!CONDA_ROOT!\condabin\conda.bat"
if not defined CONDA_CMD if exist "!CONDA_ROOT!\Scripts\conda.exe" set "CONDA_CMD=!CONDA_ROOT!\Scripts\conda.exe"

REM ============================================================
REM  Activate environment
REM ============================================================
call "%CONDA_CMD%" activate PaddleOCR-Server 2>nul
if errorlevel 1 (
    echo   [INFO] PaddleOCR-Server not found, trying base...
    call "%CONDA_CMD%" activate base 2>nul
    if errorlevel 1 (
        echo   [ERROR] Cannot activate any conda environment
        pause
        exit /b 1
    )
)

REM ============================================================
REM  Verify Python
REM ============================================================
python --version >nul 2>&1
if errorlevel 1 (
    echo   [ERROR] Python not found in active environment
    pause
    exit /b 1
)

python --version

cd /d "%~dp0backend"
echo   [OK] Working dir: %CD%

REM 从 .env 动态读取 PORT（避免与 vite.config.js 代理目标不一致）
set "BACKEND_PORT=8080"
for /f "usebackq tokens=1,2 delims==" %%P in (".env") do (
    if /i "%%P"=="PORT" set "BACKEND_PORT=%%Q"
)
echo.
echo   Starting backend at http://localhost:%BACKEND_PORT%
echo   Press Ctrl+C to stop
echo ========================================

python main.py

echo Backend stopped
pause
