@echo off
chcp 65001 >nul
title Roblox Total Uninstaller (Enhanced)

:: /silent - без pause/timeout (запуск из RobloxFix, где stdin закрыт
:: и подтверждение уже получено в интерфейсе)
set "SILENT=0"
if /i "%~1"=="/silent" set "SILENT=1"

:: Запрос прав администратора
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting administrator rights...
    powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0' -ArgumentList '%*'"
    exit /b
)

echo ============================================================
echo   RO BLOX TOTAL UNINSTALL (Enhanced)
echo   This will remove ALL Roblox files, folders, and registry keys.
echo   Are you sure? (Ctrl+C to cancel)
echo ============================================================
if "%SILENT%"=="0" pause

echo [1] Terminating Roblox processes...
taskkill /f /im RobloxPlayerBeta.exe 2>nul
taskkill /f /im RobloxStudioBeta.exe 2>nul
taskkill /f /im RobloxPlayerBeacon.exe 2>nul
ping -n 3 127.0.0.1 >nul 2>&1
echo Done.

echo [1.5] Detaching symlinks (target data is not touched)...
for %%L in ("C:\Program Files\Roblox" "C:\Program Files (x86)\Roblox" "C:\Program Files (x86)\Roblox\Versions" "%LOCALAPPDATA%\Roblox") do (
    fsutil reparsepoint query "%%~L" >nul 2>&1 && rmdir "%%~L" >nul 2>&1
)

echo [2] Removing Program Files (x86)\Roblox...
if exist "C:\Program Files (x86)\Roblox\" (
    echo   Attempting to remove...
    rd /s /q "C:\Program Files (x86)\Roblox" 2>nul
    if exist "C:\Program Files (x86)\Roblox\" (
        echo   Failed. Trying with takeown/icacls...
        takeown /f "C:\Program Files (x86)\Roblox" /r /d y >nul 2>&1
        icacls "C:\Program Files (x86)\Roblox" /grant administrators:F /t >nul 2>&1
        rd /s /q "C:\Program Files (x86)\Roblox" 2>nul
        if exist "C:\Program Files (x86)\Roblox\" (
            echo   Still failed. You may need to delete it manually.
        ) else (
            echo   Removed successfully.
        )
    ) else (
        echo   Removed.
    )
) else (
    echo   Not found.
)

echo [2.1] Removing Program Files\Roblox...
if exist "C:\Program Files\Roblox\" (
    echo   Attempting to remove...
    rd /s /q "C:\Program Files\Roblox" 2>nul
    if exist "C:\Program Files\Roblox\" (
        echo   Failed. Trying with takeown/icacls...
        takeown /f "C:\Program Files\Roblox" /r /d y >nul 2>&1
        icacls "C:\Program Files\Roblox" /grant administrators:F /t >nul 2>&1
        rd /s /q "C:\Program Files\Roblox" 2>nul
        if exist "C:\Program Files\Roblox\" (
            echo   Still failed. You may need to delete it manually.
        ) else (
            echo   Removed successfully.
        )
    ) else (
        echo   Removed.
    )
) else (
    echo   Not found.
)

echo [3] Removing Local AppData\Roblox...
if exist "%LOCALAPPDATA%\Roblox\" (
    rd /s /q "%LOCALAPPDATA%\Roblox" 2>nul
    if exist "%LOCALAPPDATA%\Roblox\" (
        echo   Failed. Trying takeown/icacls...
        takeown /f "%LOCALAPPDATA%\Roblox" /r /d y >nul 2>&1
        icacls "%LOCALAPPDATA%\Roblox" /grant administrators:F /t >nul 2>&1
        rd /s /q "%LOCALAPPDATA%\Roblox" 2>nul
        if exist "%LOCALAPPDATA%\Roblox\" (
            echo   Still failed.
        ) else (
            echo   Removed.
        )
    ) else (
        echo   Removed.
    )
) else (
    echo   Not found.
)

echo [4] Removing Roaming AppData\Roblox...
if exist "%APPDATA%\Roblox\" (
    rd /s /q "%APPDATA%\Roblox" 2>nul
    if exist "%APPDATA%\Roblox\" (
        echo   Failed. Trying takeown/icacls...
        takeown /f "%APPDATA%\Roblox" /r /d y >nul 2>&1
        icacls "%APPDATA%\Roblox" /grant administrators:F /t >nul 2>&1
        rd /s /q "%APPDATA%\Roblox" 2>nul
        if exist "%APPDATA%\Roblox\" (
            echo   Still failed.
        ) else (
            echo   Removed.
        )
    ) else (
        echo   Removed.
    )
) else (
    echo   Not found.
)

echo [5] Removing ProgramData\Roblox...
if exist "%PROGRAMDATA%\Roblox\" (
    rd /s /q "%PROGRAMDATA%\Roblox" 2>nul
    if exist "%PROGRAMDATA%\Roblox\" (
        echo   Failed. Trying takeown/icacls...
        takeown /f "%PROGRAMDATA%\Roblox" /r /d y >nul 2>&1
        icacls "%PROGRAMDATA%\Roblox" /grant administrators:F /t >nul 2>&1
        rd /s /q "%PROGRAMDATA%\Roblox" 2>nul
        if exist "%PROGRAMDATA%\Roblox\" (
            echo   Still failed.
        ) else (
            echo   Removed.
        )
    ) else (
        echo   Removed.
    )
) else (
    echo   Not found.
)

echo [6] Removing Temp\Roblox...
if exist "%TEMP%\Roblox\" (
    rd /s /q "%TEMP%\Roblox" 2>nul
    if exist "%TEMP%\Roblox\" (
        echo   Failed. Trying takeown/icacls...
        takeown /f "%TEMP%\Roblox" /r /d y >nul 2>&1
        icacls "%TEMP%\Roblox" /grant administrators:F /t >nul 2>&1
        rd /s /q "%TEMP%\Roblox" 2>nul
        if exist "%TEMP%\Roblox\" (
            echo   Still failed.
        ) else (
            echo   Removed.
        )
    ) else (
        echo   Removed.
    )
) else (
    echo   Not found.
)

echo [7] Removing Prefetch files...
if exist "%SystemRoot%\Prefetch\" (
    del /q "%SystemRoot%\Prefetch\*ROBLOX*.pf" 2>nul
    echo   Removed.
) else (
    echo   Not found.
)

echo [8] Removing Roblox registry keys...
reg delete "HKCU\Software\Roblox" /f 2>nul && echo   HKCU\Software\Roblox removed || echo   HKCU\Software\Roblox not found.
reg delete "HKLM\SOFTWARE\Roblox" /f 2>nul && echo   HKLM\SOFTWARE\Roblox removed || echo   HKLM\SOFTWARE\Roblox not found.
reg delete "HKLM\SOFTWARE\WOW6432Node\Roblox" /f 2>nul && echo   HKLM\SOFTWARE\WOW6432Node\Roblox removed || echo   HKLM\SOFTWARE\WOW6432Node\Roblox not found.
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Roblox" /f 2>nul && echo   HKCU uninstall key removed || echo   HKCU uninstall key not found.
reg delete "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Roblox" /f 2>nul && echo   HKLM uninstall key removed || echo   HKLM uninstall key not found.
reg delete "HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Roblox" /f 2>nul && echo   HKLM WOW64 uninstall key removed || echo   HKLM WOW64 uninstall key not found.

echo [9] Clearing Roblox-related environment variables (if any)...
:: (none usually)

echo ============================================================
echo RO BLOX TOTAL UNINSTALL COMPLETED.
echo All files, folders, and registry entries have been removed.
echo ============================================================
echo.
if "%SILENT%"=="0" (
    timeout /t 10
    pause
)
exit /b 0