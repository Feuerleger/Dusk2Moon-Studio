@echo off
cd /d "%~dp0"

set "SCRIPT=Dusk2Moon_Studio.py"
if not exist "%SCRIPT%" set "SCRIPT=studio\Dusk2Moon_Studio.py"

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 "%SCRIPT%"
    goto :check_error
)

where python >nul 2>&1
if %errorlevel%==0 (
    python "%SCRIPT%"
    goto :check_error
)

echo [FEHLER / ERROR] Python 3 wurde nicht gefunden!
echo Bitte installiere Python 3.10+ (https://python.org) und aktiviere "Add Python to PATH".
pause
exit /b 1

:check_error
if errorlevel 1 (
    echo.
    echo [HINWEIS] Das Studio wurde mit einem Fehler beendet.
    pause
)
