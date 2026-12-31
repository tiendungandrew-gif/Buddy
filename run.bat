@echo off
setlocal enabledelayedexpansion

:: ==============================================================================
:: Buddy Project - Windows Launcher (CMD / Batch)
:: ==============================================================================

cd /d "%~dp0"

:: Kiem tra neu co Git Bash, chay truc tiep run.sh de dong bo tinh nang
:: Disabled `where bash` because it catches broken WSL bash on some systems.

:: Disabled Git Bash fallback — run.sh needs grep/mkdir/uname which are
:: missing from this machine's Git Bash. Use native Windows path below.
:: if exist "C:\Program Files\Git\bin\bash.exe" (
::     "C:\Program Files\Git\bin\bash.exe" "%~dp0run.sh" %*
::     exit /b %ERRORLEVEL%
:: )

:: Neu khong co Git Bash, chay native Windows Batch setup
echo ======================================================
echo           Buddy Agent - Windows Native Setup
echo ======================================================

set "ACTION=%~1"
if "%ACTION%"=="" set "ACTION=run"

:: Kiem tra Python
set "PY_CMD="
if exist ".venv\Scripts\activate.bat" (
    set "PY_CMD=.venv\Scripts\python.exe"
) else (
    where py >nul 2>&1
    if !ERRORLEVEL! equ 0 (
        py -3.11 -c "import sys" >nul 2>&1
        if !ERRORLEVEL! equ 0 (
            set "PY_CMD=py -3.11"
        ) else (
            py -3 -c "import sys; exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
            if !ERRORLEVEL! equ 0 set "PY_CMD=py -3"
        )
    )

    if "!PY_CMD!"=="" (
        where python >nul 2>&1
        if !ERRORLEVEL! equ 0 (
            python -c "import sys; exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
            if !ERRORLEVEL! equ 0 set "PY_CMD=python"
        )
    )

    if "!PY_CMD!"=="" (
        echo [ERROR] Khong tim thay Python 3.11+ tren he thong!
        echo Vui long tai va cai dat Python 3.11 tu: https://www.python.org/downloads/windows/
        echo Nho tick chon Add Python to PATH
        pause
        exit /b 1
    )
)

:: Tao .venv neu chua co
if not exist ".venv\Scripts\activate.bat" (
    echo [1/3] Dang khoi tao moi truong ao Python .venv...

    !PY_CMD! -m venv .venv
    if %ERRORLEVEL% neq 0 (
        echo [ERROR] Khong the tao virtual environment.
        exit /b 1
    )
    echo [SUCCESS] Da tao .venv thanh cong.
)

:: Kich hoat .venv
call .venv\Scripts\activate.bat

:: Cai dat dependencies
echo [2/3] Dang cai dat thu vien tu requirements.txt...
python -m pip install --upgrade --quiet --disable-pip-version-check pip
python -m pip install --disable-pip-version-check -r requirements.txt

:: Cau hinh .env
echo [3/3] Kiem tra file cau hinh .env...
if not exist ".env" (
    if exist ".env.example" (
        copy .env.example .env >nul
        echo [SUCCESS] Da tao file .env tu .env.example
    )
)

if /i "%ACTION%"=="setup" (
    echo [SUCCESS] Cai dat hoan tat!
    exit /b 0
)

if /i "%ACTION%"=="test" (
    pytest -v
    exit /b %ERRORLEVEL%
)

:: Chay FastAPI Server
echo ======================================================
echo        DANG KHOI DONG FASTAPI BACKEND SERVER...
echo ======================================================
echo Local:        http://localhost:8000
echo Swagger UI:   http://localhost:8000/docs
echo Nhan Ctrl+C de dung server
echo ======================================================

uvicorn backend.main:app --reload --app-dir src --host 0.0.0.0 --port 8000
