@echo off
chcp 65001 >nul
title Roblox Installer

set "INSTALL_DIR=%~dp0..\install_roblox"
if defined ROBLOX_INSTALL_DIR set "INSTALL_DIR=%ROBLOX_INSTALL_DIR%"

if not exist "%INSTALL_DIR%" (
    echo [ERROR] Folder %INSTALL_DIR% does not exist.
    pause
    exit /b 1
)

:: Ищем первый exe с "Roblox" в имени
for %%f in ("%INSTALL_DIR%\*Roblox*.exe") do (
    set INSTALLER=%%f
    goto :found
)

:not_found
echo [ERROR] No Roblox installer (.exe) found in %INSTALL_DIR%.
echo Make sure the file name contains "Roblox".
pause
exit /b 1

:found
echo Found installer: %INSTALLER%
echo Running...
start "" "%INSTALLER%"
echo If the installer did not start, try running it manually.
pause
exit /b 0