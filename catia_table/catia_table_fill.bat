@echo off
rem Sum Path [copy table] -> CATIA V5 drawing table. See README.md
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0catia_table_fill.ps1"
echo.
pause
