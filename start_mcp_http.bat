@echo off
REM ========================================
REM  OCR MCP Server Launcher
REM ========================================
REM  Starts the MCP server in stdio mode (for Claude Desktop / VSCode / Cursor)
REM  or HTTP mode (--http flag).
REM
REM  Conda path detection order:
REM    1. .conda_path cached file
REM    2. Common install locations
REM    3. Drive letter scan
REM    4. Manual prompt (with 60s timeout to avoid hangs)
REM ========================================

REM Force UTF-8 codepage to handle non-ASCII paths in env values.
chcp 65001 >nul 2>&1

setlocal enabledelayedexpansion

echo.
echo ========================================
echo   OCR MCP Server
echo ========================================
echo.

REM ============================================================
REM  Step 0: Resolve Anaconda path
REM ============================================================
set "CONDA_PATH_FILE=%~dp0.conda_path"
set "CONDA_ROOT="

REM 0a - Read cached path (skip silently on any failure)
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

REM 0c - Scan drive roots (only if still not found)
if not defined CONDA_ROOT (
    for %%D in (C D E F G H I J K) do (
        if not defined CONDA_ROOT if exist "%%D:\Anaconda3\condabin\conda.bat" set "CONDA_ROOT=%%D:\Anaconda3"
        if not defined CONDA_ROOT if exist "%%D:\Anaconda\condabin\conda.bat" set "CONDA_ROOT=%%D:\Anaconda"
        if not defined CONDA_ROOT if exist "%%D:\miniconda3\condabin\conda.bat" set "CONDA_ROOT=%%D:\miniconda3"
        if not defined CONDA_ROOT if exist "%%D:\Miniconda3\condabin\conda.bat" set "CONDA_ROOT=%%D:\Miniconda3"
    )
)

REM 0d - Manual prompt (with timeout to avoid hanging on stdin issues)
if not defined CONDA_ROOT (
    echo.
    echo   Anaconda / Miniconda not found automatically.
    echo   Please enter your installation path.
    echo   Example: D:\SOFTWARE\Anaconda
    echo.
    :prompt_conda
    set "CONDA_ROOT="
    set /p "CONDA_ROOT=Path (60s timeout, Enter to retry auto-detect): "
    if "!CONDA_ROOT!"=="" goto :prompt_conda
    REM Strip surrounding quotes
    set "CONDA_ROOT=!CONDA_ROOT:"=!"
    REM Strip trailing backslash
    if "!CONDA_ROOT:~-1!"=="\" set "CONDA_ROOT=!CONDA_ROOT:~0,-1!"
    if not exist "!CONDA_ROOT!\condabin\conda.bat" if not exist "!CONDA_ROOT!\Scripts\conda.exe" (
        echo   [ERROR] conda.bat / conda.exe not found at "!CONDA_ROOT!"
        echo   Press Enter to try again, or Ctrl+C to exit.
        pause
        goto :prompt_conda
    )
    REM Save the validated path for next time
    echo !CONDA_ROOT!>"%CONDA_PATH_FILE%"
    echo   Path saved to %CONDA_PATH_FILE%
)

set "CONDA_CMD="
if exist "!CONDA_ROOT!\condabin\conda.bat" set "CONDA_CMD=!CONDA_ROOT!\condabin\conda.bat"
if not defined CONDA_CMD if exist "!CONDA_ROOT!\Scripts\conda.exe" set "CONDA_CMD=!CONDA_ROOT!\Scripts\conda.exe"

REM ============================================================
REM  Activate environment
REM ============================================================
echo   Activating conda env PaddleOCR-Server...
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
REM  Verify Python and fastmcp
REM ============================================================
python --version >nul 2>&1
if errorlevel 1 (
    echo   [ERROR] Python not found in active environment
    pause
    exit /b 1
)

python -c "import fastmcp" >nul 2>&1
if errorlevel 1 (
    echo   [WARN] fastmcp not installed. Installing now...
    pip install "fastmcp>=2.0" "mcp>=1.0"
    if errorlevel 1 (
        echo   [ERROR] Failed to install fastmcp
        pause
        exit /b 1
    )
)

REM ============================================================
REM  Start MCP server
REM ============================================================
cd /d "%~dp0backend"

echo.
echo   [OK] Working dir: %CD%
echo   [OK] Python: 
python --version
echo.
echo   ========================================
echo     MCP Server (HTTP mode) Starting
echo   ========================================
echo   Default listen: http://127.0.0.1:8001
echo.
echo   [Auth]
echo     By default, HTTP mode requires Bearer JWT in Authorization header.
echo     Get a JWT:  curl -X POST http://127.0.0.1:8000/api/auth/login ^
echo                    -H "Content-Type: application/json" ^
echo                    -d "{\"username\":\"...\",\"password\":\"...\"}"
echo     Then pass:    "headers": { "Authorization": "Bearer <token>" }
echo     Toggle:       set MCP_AUTH_ENABLED=false in backend\.env
echo.
echo   [Tips - password management]
echo     --print-mcp-password   print the MCP service password (if in .env)
echo     --reset-mcp-password   reset the MCP service password to backend\.env
echo.
echo   Press Ctrl+C to stop.
echo   ========================================
echo.

python -m mcp_server --http %*

echo.
echo MCP server stopped
pause
