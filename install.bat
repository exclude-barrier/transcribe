@echo off
REM ==========================================================================
REM  Lokale Transkription mit Sprecher-Erkennung - Installer (Doppelklick)
REM  Startet install.ps1 ohne ExecutionPolicy-Probleme.
REM ==========================================================================
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
echo.
pause
