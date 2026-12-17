@echo off
rem ============================================================
rem  Roblox: очистка кэша + запуск свежего клиента
rem  Без MKLink. Без подтверждений. Без TUI. Без ожидания.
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
rem set "ROBLOX_EXE=C:\Program Files\Roblox\Versions\version-2c6fd5e09aaf4cfa\RobloxPlayerBeta.exe"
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

:main
>>"%LOG%" echo.
>>"%LOG%" echo ===== %date% %time% start =====
if "%HIDDEN%"=="0" (
    echo ============================================================
    echo  Roblox cache cleanup + launch
    echo ============================================================
)

rem ---- 1. Закрываем Roblox, чтобы освободить кэш ----
if "%DRY_RUN%"=="1" (
    >>"%LOG%" echo [dry-run] would kill Roblox processes
    if "%HIDDEN%"=="0" echo   [dry-run] kill Roblox processes
) else (
    for %%P in (RobloxPlayerBeta.exe RobloxStudioBeta.exe RobloxPlayerBeacon.exe RobloxCrashHandler.exe RobloxPlayerLauncher.exe RobloxStudioLauncherBeta.exe RobloxStudioLauncher.exe RobloxPlayerInstaller.exe RobloxStudioInstaller.exe) do (
        taskkill /f /t /im "%%P" >nul 2>&1
    )
    call :wait_exit
)

rem ---- 2. Чистим кэш (как cleanup() в проекте, без MKLink) ----
if defined TEMP call :remove "%TEMP%\Roblox"

if defined LOCALAPPDATA (
    for %%D in ("%LOCALAPPDATA%\Roblox\*") do call :clean_entry "%%~fD" "%%~nxD" "%%~xD"
)
rem Защищены только: LocalStorage (RobloxCookies.dat = логин),
rem ClientSettings и XML-файлы (настройки лаунчера/плеера), Versions
rem (установленный Roblox), Plugins/InstalledPlugins (плагины Studio).
rem Остальное в %LOCALAPPDATA%\Roblox чистится. %APPDATA%\Roblox и
rem %PROGRAMDATA%\Roblox целиком не удаляем.

if "%DRY_RUN%"=="1" (
    >>"%LOG%" echo [dry-run] would delete "%SystemRoot%\Prefetch\*ROBLOX*.pf"
) else (
    del /f /q "%SystemRoot%\Prefetch\*ROBLOX*.pf" >nul 2>&1
)

rem ---- 3. Ищем RobloxPlayerBeta.exe ----
if defined ROBLOX_EXE (
    if exist "%ROBLOX_EXE%" goto :launch
    >>"%LOG%" echo [warn] ROBLOX_EXE not found: %ROBLOX_EXE%
    if "%HIDDEN%"=="0" echo   [warn] ROBLOX_EXE not found: %ROBLOX_EXE%
    set "ROBLOX_EXE="
)

if defined PREFER_VERSION call :find_by_version
if not defined ROBLOX_EXE call :find_newest
if not defined ROBLOX_EXE goto :no_roblox

:launch
for %%I in ("%ROBLOX_EXE%") do set "ROBLOX_DIR=%%~dpI"
if "%ROBLOX_DIR:~-1%"=="\" set "ROBLOX_DIR=%ROBLOX_DIR:~0,-1%"

>>"%LOG%" echo [roblox] "%ROBLOX_EXE%"
if "%HIDDEN%"=="0" echo   [ok] Roblox: "%ROBLOX_EXE%"

if "%DRY_RUN%"=="1" (
    >>"%LOG%" echo [dry-run] would launch Roblox
    if "%HIDDEN%"=="0" echo   [dry-run] launch skipped
    exit /b 0
)
if "%NO_LAUNCH%"=="1" (
    >>"%LOG%" echo [no-launch] launch skipped
    exit /b 0
)

rem ---- 3.5. Проверяем доступность Roblox settings CDN ----
rem Ошибка «Failed to download or apply critical settings» часто приходит,
rem когда CDN не отвечает с первого раза. Пробуем несколько раз, между
rem попытками сбрасываем DNS-кэш.
if "%HIDDEN%"=="0" echo   [cdn] checking Roblox settings CDN...
set "CDN_TRY=0"
:cdn_check
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'https://clientsettingscdn.roblox.com/v2/settings/application/PCDesktopClient' -TimeoutSec 6; if ($r.StatusCode -ge 400) { exit 1 } } catch { exit 1 }" >nul 2>&1
if not errorlevel 1 goto :cdn_ok
ipconfig /flushdns >nul 2>&1
set /a CDN_TRY+=1
if %CDN_TRY% GEQ 3 goto :cdn_fail
>>"%LOG%" echo [warn] CDN check failed, attempt %CDN_TRY%, DNS flushed
if "%HIDDEN%"=="0" echo   [warn] CDN retry %CDN_TRY%/3, DNS flushed
ping -n 2 127.0.0.1 >nul
goto :cdn_check
:cdn_fail
>>"%LOG%" echo [warn] Roblox CDN unreachable after 3 attempts
if "%HIDDEN%"=="0" echo   [warn] Roblox CDN unreachable (check VPN/proxy/DNS/firewall)
:cdn_ok

rem ---- 4. Запускаем Roblox и ждём появления его окна ----
rem Окно cmd не закрываем, пока у RobloxPlayerBeta.exe не появится
rem настоящее окно (MainWindowHandle != 0), максимум 60 секунд.
start "" /d "%ROBLOX_DIR%" "%ROBLOX_EXE%"
if errorlevel 1 goto :launch_failed

powershell -NoProfile -Command "$deadline = (Get-Date).AddSeconds(60); while ((Get-Date) -lt $deadline) { $p = Get-Process RobloxPlayerBeta -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 }; if ($p) { exit 0 }; Start-Sleep -Milliseconds 500 }; exit 1"
if errorlevel 1 goto :launch_failed

rem окно Roblox уже на экране — держим консоль ещё 3 секунды
ping -n 4 127.0.0.1 >nul

>>"%LOG%" echo [done] Roblox launched, window visible
if "%HIDDEN%"=="0" echo   [ok] Roblox launched
exit /b 0

:launch_failed
>>"%LOG%" echo [error] Roblox window did not appear, see log
if "%HIDDEN%"=="0" (
    echo   [error] Roblox window did not appear. Log: "%LOG%"
    pause
)
exit /b 1

rem ============================================================
rem  ОЖИДАНИЕ ЗАВЕРШЕНИЯ ПРОЦЕССОВ (до 15 сек)
rem ============================================================
:wait_exit
set "WAIT_N=0"
:wait_exit_loop
rem Один tasklist на итерацию (а не 9), максимум ~15 секунд ожидания.
tasklist /fo csv /nh 2>nul | findstr /i /c:"RobloxPlayerBeta.exe" /c:"RobloxStudioBeta.exe" /c:"RobloxPlayerBeacon.exe" /c:"RobloxCrashHandler.exe" /c:"RobloxPlayerLauncher.exe" /c:"RobloxStudioLauncherBeta.exe" /c:"RobloxStudioLauncher.exe" /c:"RobloxPlayerInstaller.exe" /c:"RobloxStudioInstaller.exe" >nul
if errorlevel 1 exit /b 0
set /a WAIT_N+=1
if %WAIT_N% GEQ 15 (
    >>"%LOG%" echo [warn] Roblox processes still running after 15s
    exit /b 0
)
ping -n 2 127.0.0.1 >nul
goto :wait_exit_loop

rem ============================================================
rem  ПОИСК
rem ============================================================
:find_by_version
for %%R in (
    "C:\Program Files\Roblox\Versions"
    "C:\Program Files (x86)\Roblox\Versions"
    "%LOCALAPPDATA%\Roblox\Versions"
    "D:\games\Roblox\Roblox Versions"
) do (
    if not defined ROBLOX_EXE if exist "%%~R\version-%PREFER_VERSION%\RobloxPlayerBeta.exe" set "ROBLOX_EXE=%%~R\version-%PREFER_VERSION%\RobloxPlayerBeta.exe"
    if not defined ROBLOX_EXE if exist "%%~R\%PREFER_VERSION%\RobloxPlayerBeta.exe" set "ROBLOX_EXE=%%~R\%PREFER_VERSION%\RobloxPlayerBeta.exe"
)
exit /b 0

:find_newest
for %%R in (
    "C:\Program Files\Roblox\Versions"
    "C:\Program Files (x86)\Roblox\Versions"
    "%LOCALAPPDATA%\Roblox\Versions"
    "D:\games\Roblox\Roblox Versions"
) do (
    if not defined ROBLOX_EXE if exist "%%~R\RobloxPlayerBeta.exe" set "ROBLOX_EXE=%%~R\RobloxPlayerBeta.exe"
    if not defined ROBLOX_EXE if exist "%%~R\" (
        for /f "delims=" %%D in ('dir /b /ad /o-d "%%~R" 2^>nul') do (
            if not defined ROBLOX_EXE if exist "%%~R\%%D\RobloxPlayerBeta.exe" set "ROBLOX_EXE=%%~R\%%D\RobloxPlayerBeta.exe"
        )
    )
)
exit /b 0

rem ============================================================
rem  УДАЛЕНИЕ ПАПКИ
rem ============================================================
:remove
if not exist "%~1\" exit /b 0

if "%DRY_RUN%"=="1" (
    >>"%LOG%" echo [dry-run] would remove: %~1
    if "%HIDDEN%"=="0" echo   [dry-run] %~1
    exit /b 0
)

rem rd /s /q на junction удаляет только ссылку, но не содержимое цели.
rd /s /q "%~1" >nul 2>&1

if exist "%~1\" (
    >>"%LOG%" echo [warn] locked or access denied: %~1
    if "%HIDDEN%"=="0" echo   [warn] %~1
) else (
    >>"%LOG%" echo [ok] removed: %~1
    if "%HIDDEN%"=="0" echo   [ok] %~1
)
exit /b 0

rem ============================================================
rem  ОЧИСТКА ОДНОГО ЭЛЕМЕНТА (папка или файл), КРОМЕ ЗАЩИЩЁННЫХ
rem  %~1 = полный путь, %~2 = имя, %~3 = расширение
rem ============================================================
:clean_entry
if /i "%~2"=="LocalStorage" exit /b 0
if /i "%~2"=="ClientSettings" exit /b 0
if /i "%~2"=="Versions" exit /b 0
if /i "%~2"=="Plugins" exit /b 0
if /i "%~2"=="InstalledPlugins" exit /b 0
if /i "%~3"==".xml" exit /b 0
if not exist "%~1" exit /b 0

if "%DRY_RUN%"=="1" (
    >>"%LOG%" echo [dry-run] would remove: %~1
    if "%HIDDEN%"=="0" echo   [dry-run] %~1
    exit /b 0
)

if exist "%~1\" (
    rd /s /q "%~1" >nul 2>&1
) else (
    attrib -r -h -s "%~1" >nul 2>&1
    del /f /q "%~1" >nul 2>&1
)

if exist "%~1" (
    >>"%LOG%" echo [warn] locked or access denied: %~1
    if "%HIDDEN%"=="0" echo   [warn] %~1
) else (
    >>"%LOG%" echo [ok] removed: %~1
    if "%HIDDEN%"=="0" echo   [ok] %~1
)
exit /b 0

rem ============================================================
rem  ОШИБКИ
rem ============================================================
:no_roblox
>>"%LOG%" echo [error] RobloxPlayerBeta.exe not found
if "%HIDDEN%"=="0" echo   [error] RobloxPlayerBeta.exe not found
powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('RobloxPlayerBeta.exe не найден. Укажи путь в ROBLOX_EXE в начале Roblox_Clean_Launch.bat.','Roblox Clean Launch','OK','Warning')" >nul 2>&1
if "%HIDDEN%"=="0" pause
exit /b 2
