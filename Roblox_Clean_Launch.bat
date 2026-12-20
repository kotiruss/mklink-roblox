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
set "SELF=%~f0"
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
    powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -WindowStyle Hidden -FilePath $env:ComSpec -ArgumentList '/d /c \"\"%SELF%\"\" --hidden'" >nul 2>&1
    exit /b 0
)

rem ---- Ищем Python: .venv проекта, затем py -3, python, python3 ----
set "PY_EXE="
set "PY_LAUNCH="
set "PY_FOUND=0"
if exist "%HERE%\.venv\Scripts\python.exe" (
    set "PY_EXE=%HERE%\.venv\Scripts\python.exe"
    goto :python_found
)

call :try_py "py" "-3"
if errorlevel 10 goto :restart_with_path
if defined PY_LAUNCH goto :python_found
call :try_py "python"
if errorlevel 10 goto :restart_with_path
if defined PY_EXE goto :python_found
call :try_py "python3"
if errorlevel 10 goto :restart_with_path
if defined PY_EXE goto :python_found

rem ---- Python не в PATH: ищем по реестру/дискам и автодобавляем в PATH ----
if exist "%HERE%\find_python.ps1" (
    for /f "usebackq delims= eol=#" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%\find_python.ps1"`) do (
        call :try_py "%%P"
        if errorlevel 10 goto :restart_with_path
        if defined PY_EXE goto :python_found
    )
    for /f "usebackq delims= eol=#" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%\find_python.ps1" -Wide`) do (
        call :try_py "%%P"
        if errorlevel 10 goto :restart_with_path
        if defined PY_EXE goto :python_found
    )
)
if not defined PY_EXE if not defined PY_LAUNCH goto :no_python

:python_found
rem ---- Автодобавление папки Python в пользовательский PATH ----
if defined PY_LAUNCH goto :ensure_with_launcher
if exist "%HERE%\ensure_python_path.py" "%PY_EXE%" "%HERE%\ensure_python_path.py"
if errorlevel 10 if not defined ROBLOX_CLEAN_PATH_RESTARTED goto :restart_with_path
goto :run_clean

:ensure_with_launcher
if exist "%HERE%\ensure_python_path.py" %PY_LAUNCH% "%HERE%\ensure_python_path.py"
if errorlevel 10 if not defined ROBLOX_CLEAN_PATH_RESTARTED goto :restart_with_path

:run_clean
if defined PY_LAUNCH (
    %PY_LAUNCH% "%HERE%\clean_launch.py" %*
) else (
    "%PY_EXE%" "%HERE%\clean_launch.py" %*
)
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" if "%HIDDEN%"=="0" pause
exit /b %RC%

:try_py
"%~1" %~2 -c "import sys; sys.exit(0 if sys.version_info>=(3,8) else 1)" >nul 2>&1
if errorlevel 1 exit /b 1
set "PY_FOUND=1"
if "%~2"=="" (
    set "PY_EXE=%~1"
    set "PY_LAUNCH="
) else (
    set "PY_LAUNCH=%~1 %~2"
)
exit /b 0

rem ---- умный автоперезапуск после добавления Python в PATH ----
:restart_with_path
if defined ROBLOX_CLEAN_PATH_RESTARTED goto :run_clean
set "ROBLOX_CLEAN_PATH_RESTARTED=1"
echo [INFO] PATH обновлён. Перезапускаю запуск с новым окружением...
setlocal DisableDelayedExpansion
set "NEW_PATH="
for /f "usebackq delims= eol=#" %%A in (`powershell -NoProfile -Command "[Environment]::ExpandEnvironmentVariables((([Environment]::GetEnvironmentVariable('Path','Machine'),[Environment]::GetEnvironmentVariable('Path','User') | Where-Object { $_ }) -join ';'))"`) do set "NEW_PATH=%%A"
if defined NEW_PATH set "PATH=%NEW_PATH%"
call "%SELF%" %*
set "RC=%ERRORLEVEL%"
endlocal & exit /b %RC%

:no_python
>>"%LOG%" echo [error] Python not found (need Python 3.8+ or project .venv)
echo [error] Python not found. Install Python 3.8+ or run RobloxFix.bat first.
if "%HIDDEN%"=="0" pause
exit /b 9009
