@echo off
REM ==========================================================================
REM  Lokale Transkription mit Sprecher-Erkennung - Starter
REM ==========================================================================
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo.
    echo [X] Keine Installation gefunden.
    echo     Bitte zuerst installieren:
    echo     Doppelklick auf install.bat
    echo.
    pause
    exit /b 1
)

REM HF-Token aus Datei laden, falls vorhanden
if exist "hf_token.txt" (
    set /p HF_TOKEN=<hf_token.txt
)

echo.
echo Starte Transkriptions-Oberflaeche...
echo Der Browser oeffnet sich gleich automatisch (http://127.0.0.1:7860).
echo Dieses Fenster bitte offen lassen, solange du die App nutzt.
echo Zum Beenden: dieses Fenster schliessen oder Strg+C.
echo.

"venv\Scripts\python.exe" sprecher_transkript_resemblyzer.py

pause
