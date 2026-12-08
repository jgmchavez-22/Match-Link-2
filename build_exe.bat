@echo off
cd /d "%~dp0"
title Build MatchLink2.exe
echo Building the portable MatchLink2.exe ...

where python >nul 2>&1
if %errorlevel% equ 0 (set "PY=python") else (set "PY=py")

%PY% -m pip install -r requirements.txt "pyinstaller>=6.16"
if %errorlevel% neq 0 goto fail
%PY% -m PyInstaller matchlink2.spec --noconfirm --clean
if %errorlevel% neq 0 goto fail

echo.
echo Done: dist\MatchLink2.exe
echo Copy it anywhere and double-click it. No Python needed on that computer.
pause
exit /b 0

:fail
echo.
echo ERROR: the build failed. See the messages above.
pause
exit /b 1
