@echo off
rem ============================================================
rem  Roblox: очистка кэша + запуск свежего клиента
rem  Тонкая обёртка: вся логика — в clean_launch.py / cleanup_core.py.
rem  В этом файле НЕТ удаления файлов и НЕТ зашитых путей Roblox.
rem ============================================================
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
title Roblox Clean + Launch

rem ---------------- НАСТРОЙКИ ----------------
rem 0 = показывать окно и держать его до успешного запуска Roblox
rem 1 = тихий режим (для ярлыка/автозапуска)
set "HIDE_WINDOW=0"

rem Явный путь к RobloxPlayerBeta.exe.
rem Пусто = автоматически найти самый свежий.
rem Пример:
rem set "ROBLOX_EXE=%ProgramFiles%\Roblox\Versions\version-XXXX\RobloxPlayerBeta.exe"
set "ROBLOX_EXE="

rem Если задано, берётся именно эта версия (хэш из имени version-XXXX).
rem Пусто = самый свежий по дате.
rem Пример: set "PREFER_VERSION=2c6fd5e09aaf4cfa"
set "PREFER_VERSION="

rem 1 = ничего не удалять и не запускать, только показать план
set "DRY_RUN=0"
rem -------------------------------------------

set "HERE=%~dp0"
if "%HERE:~-1%"=="\" set "HERE=%HERE:~0,-1%"
set "LOG_DIR=%HERE%\logs"
set "LOG=%LOG_DIR%\clean_launch.log"
if not exist "%LOG_DIR%\" mkdir "%LOG_DIR%" >nul 2>&1

set "HIDDEN=0"
set "NO_LAUNCH=0"
set "DROP_EXE="

:parse_args
if "%~1"=="" goto :args_done
if /i "%~1"=="--hidden" set "HIDDEN=1"
if /i "%~1"=="--show" set "HIDE_WINDOW=0"
if /i "%~1"=="--dry-run" set "DRY_RUN=1"
if /i "%~1"=="--no-launch" set "NO_LAUNCH=1"
if /i "%~x1"==".exe" set "DROP_EXE=%~1"
shift
goto :parse_args
:args_done

if defined DROP_EXE set "ROBLOX_EXE=%DROP_EXE%"

rem --- при обычном двойном клике перезапускаемся без окна ---
if "%HIDE_WINDOW%"=="1" if "%HIDDEN%"=="0" if not defined DROP_EXE if "%DRY_RUN%"=="0" if "%NO_LAUNCH%"=="0" (
    powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -WindowStyle Hidden -FilePath $env:ComSpec -ArgumentList '/d /c \"\"%~f0\"\" --hidden'" >nul 2>&1
    exit /b 0
)

rem ---- Ищем Python: .venv проекта, затем py -3, python, python3 ----
set "PY_EXE="
set "PY_LAUNCH="
if exist "%HERE%\.venv\Scripts\python.exe" set "PY_EXE=%HERE%\.venv\Scripts\python.exe"
if not defined PY_EXE (
    py -3 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY_LAUNCH=py -3"
)
if not defined PY_EXE if not defined PY_LAUNCH (
    python -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY_LAUNCH=python"
)
if not defined PY_EXE if not defined PY_LAUNCH (
    python3 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY_LAUNCH=python3"
)
if not defined PY_EXE if not defined PY_LAUNCH goto :no_python

if defined PY_EXE (
    "%PY_EXE%" "%HERE%\clean_launch.py" %*
) else (
    %PY_LAUNCH% "%HERE%\clean_launch.py" %*
)
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" if "%HIDDEN%"=="0" pause
exit /b %RC%

:no_python
>>"%LOG%" echo [error] Python not found (need Python 3.8+ or project .venv)
echo [error] Python not found. Install Python 3.8+ or run RobloxFix.bat first.
if "%HIDDEN%"=="0" pause
exit /b 9009
