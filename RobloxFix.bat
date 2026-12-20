@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set "HERE=%~dp0"
chcp 65001 >nul
title Roblox Fix Tool
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

:: ---------- admin ----------
net session >nul 2>&1
if errorlevel 1 (
    echo Requesting administrator rights...
    powershell start -verb runas '%0' %*
    exit /b
)

:: ---------- requirements ----------
if not exist "%~dp0requirements.txt" goto :no_requirements
if not exist "%~dp0bootstrap.py" goto :no_bootstrap

:: ---------- logs dir (создаём до pip, чтобы pip_install.log лёг туда) ----------
if not exist "%~dp0logs" mkdir "%~dp0logs"

:: ---------- strip BOM ----------
powershell -NoProfile -Command ^
  "$p='%~dp0requirements.txt'; $b=[IO.File]::ReadAllBytes($p); if ($b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF) { [IO.File]::WriteAllBytes($p, $b[3..($b.Length-1)]) }" >nul 2>&1

:: ---------- bootstrap (ищет python и создаёт .venv) ----------
echo [INFO] Bootstrapping virtual environment...
call :run_bootstrap
set "BOOT_RC=!errorlevel!"
if "!BOOT_RC!"=="10" goto :restart_with_path
if not "!BOOT_RC!"=="0" goto :no_python

:bootstrap_ok
set "VENV_PY=%~dp0.venv\Scripts\python.exe"
if not exist "%VENV_PY%" goto :venv_failed

:: ---------- ensure pip ----------
"%VENV_PY%" -m pip --version >nul 2>&1
if not errorlevel 1 goto :pip_ok
echo [WARN] pip missing in venv. Running ensurepip ...
"%VENV_PY%" -m ensurepip --upgrade
"%VENV_PY%" -m pip --version >nul 2>&1
if errorlevel 1 goto :pip_failed

:pip_ok

:: ---------- check rich + textual ----------
"%VENV_PY%" -c "import rich, textual" >nul 2>&1
if not errorlevel 1 goto :deps_ok

echo.
echo [INFO] Installing dependencies from requirements.txt ...
echo        Full log: logs\pip_install.log
echo ------------------------------------------------------------
"%VENV_PY%" -m pip install --disable-pip-version-check --no-input --retries 3 --timeout 30 -r "%~dp0requirements.txt" > "%~dp0logs\pip_install.log" 2>&1
set "PIP_ERR=!errorlevel!"
type "%~dp0logs\pip_install.log"
echo ------------------------------------------------------------
if not "!PIP_ERR!"=="0" goto :pip_install_failed
echo [OK] Dependencies installed.

:deps_ok
echo [OK] Dependencies ready.

:: ---------- run ----------
echo [OK] Running from .venv ...
echo.
"%VENV_PY%" "%~dp0main.py" %*
set "EXITCODE=!errorlevel!"

if not "!EXITCODE!"=="0" goto :run_error
echo.
echo Completed successfully.
timeout /t 10 /nobreak >nul
exit /b 0

:run_error
echo.
echo ============================================================
echo   SCRIPT FINISHED WITH ERRORS (code !EXITCODE!).
echo   Check logs\ folder.
echo ============================================================
timeout /t 10 /nobreak >nul
exit /b !EXITCODE!

:: ====================================================
:: run_bootstrap - нужен ЛЮБОЙ рабочий python.exe (3.8+), чтобы
:: запустить bootstrap.py. Он сам создаёт .venv.
:: Порядок: py launcher -> PATH -> where -> find_python.ps1
:: (реестр, известные папки на ВСЕХ дисках) -> глубокий скан
:: всех дисков. Вывод bootstrap.py ВСЕГДА виден.
:: ====================================================
:run_bootstrap
set "PY_FOUND=0"

:: 1) py launcher
call :try_py "py" "-3"
if "!errorlevel!"=="10" exit /b 10
if not errorlevel 1 exit /b 0

:: 2) PATH
call :try_py "python"
if "!errorlevel!"=="10" exit /b 10
if not errorlevel 1 exit /b 0
call :try_py "python3"
if "!errorlevel!"=="10" exit /b 10
if not errorlevel 1 exit /b 0

:: 3) все результаты where
for /f "delims=" %%P in ('where python 2^>nul') do (
    call :try_py "%%P"
    if "!errorlevel!"=="10" exit /b 10
    if not errorlevel 1 exit /b 0
)
for /f "delims=" %%P in ('where python3 2^>nul') do (
    call :try_py "%%P"
    if "!errorlevel!"=="10" exit /b 10
    if not errorlevel 1 exit /b 0
)

:: 4) PowerShell: реестр + известные папки на всех дисках + все профили
if exist "%HERE%find_python.ps1" (
    echo [INFO] Python не в PATH. Ищу по реестру и всем дискам...
    for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%find_python.ps1"`) do (
        call :try_py "%%P"
        if "!errorlevel!"=="10" exit /b 10
        if not errorlevel 1 exit /b 0
    )
    echo [INFO] Не нашёл. Глубокий скан всех дисков ^(до ~20 сек на диск^)...
    for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%find_python.ps1" -Wide`) do (
        call :try_py "%%P"
        if "!errorlevel!"=="10" exit /b 10
        if not errorlevel 1 exit /b 0
    )
) else (
    echo [WARN] find_python.ps1 не найден рядом с RobloxFix.bat - поиск по дискам пропущен.
)

exit /b 1

:: ----------------------------------------------------
:: try_py EXE [EXTRA-ARG]
::   1) тихо проверяет, что это рабочий Python 3.8+
::      (заглушка Microsoft Store и мусор отсеиваются)
::   2) если папки Python нет в PATH — добавляет её в
::      пользовательский PATH и возвращает 10 (автоперезапуск)
::   3) запускает bootstrap.py с ВИДИМЫМ выводом
:: Возвращает 0 только если bootstrap.py создал .venv.
:: ----------------------------------------------------
:try_py
"%~1" %~2 -c "import sys; sys.exit(0 if sys.version_info>=(3,8) else 1)" >nul 2>&1
if errorlevel 1 exit /b 1
set "PY_FOUND=1"
echo [INFO] Python найден: %~1 %~2
if exist "%HERE%ensure_python_path.py" (
    "%~1" %~2 "%HERE%ensure_python_path.py"
    if "!errorlevel!"=="10" if not defined ROBLOXFIX_PATH_RESTARTED exit /b 10
)
"%~1" %~2 "%HERE%bootstrap.py"
exit /b !errorlevel!

:: ---------- умный автоперезапуск после добавления Python в PATH ----------
:restart_with_path
if defined ROBLOXFIX_PATH_RESTARTED goto :bootstrap_ok
set "ROBLOXFIX_PATH_RESTARTED=1"
echo [INFO] PATH обновлён. Перезапускаю запуск с новым окружением...
setlocal DisableDelayedExpansion
set "NEW_PATH="
for /f "usebackq delims= eol=#" %%A in (`powershell -NoProfile -Command "[Environment]::ExpandEnvironmentVariables((([Environment]::GetEnvironmentVariable('Path','Machine'),[Environment]::GetEnvironmentVariable('Path','User') | Where-Object { $_ }) -join ';'))"`) do set "NEW_PATH=%%A"
if defined NEW_PATH set "PATH=%NEW_PATH%"
call "%~f0" %*
set "RC=%errorlevel%"
endlocal & exit /b %RC%

:: ---------- errors ----------
:no_requirements
echo [ERROR] requirements.txt not found next to RobloxFix.bat
pause
exit /b 1

:no_bootstrap
echo [ERROR] bootstrap.py not found next to RobloxFix.bat
pause
exit /b 1

:no_python
echo.
if "!PY_FOUND!"=="1" (
    echo [ERROR] Python найден, но создать .venv не получилось.
    echo         Причина указана в строках [bootstrap] выше.
    echo.
    echo Частые причины:
    echo   * В установке Python нет модуля venv / ensurepip
    echo     ^(переустановите Python, отметьте pip и "py launcher"^)
    echo   * Антивирус блокирует создание папки .venv
    echo   * Нет прав на запись в папку проекта
) else (
    echo [ERROR] Не удалось найти рабочий Python 3.8+ на этой машине.
    echo         Проверены: py launcher, PATH, реестр, все диски, все профили.
    echo.
    echo Установите Python 3.8+ с https://www.python.org/downloads/
    echo При установке отметьте:
    echo    - Add Python to PATH
    echo    - pip
    echo    - tcl/tk ^(для диалогов выбора файлов^)
)
echo.
pause
exit /b 1

:venv_failed
echo [ERROR] bootstrap.py закончил, но .venv не работает.
echo Удалите папку .venv и запустите снова.
pause
exit /b 1

:pip_failed
echo [ERROR] pip отсутствует, ensurepip не помог.
echo Переустановите Python 3.8+ с python.org (отметьте "pip").
pause
exit /b 1

:pip_install_failed
echo.
echo [ERROR] pip install упал (code !PIP_ERR!).
echo Полный лог: logs\pip_install.log
echo.
echo Частые причины:
echo   * Нет интернета / прокси / файрвол
echo   * Корпоративный SSL-перехват
echo   * Антивирус блокирует pip
echo.
pause
exit /b 1