@echo off
setlocal
title InvestDashboard - cerrando
echo Cerrando InvestDashboard...
taskkill /FI "WINDOWTITLE eq InvestDashboard API*" /T /F >nul 2>nul
taskkill /FI "WINDOWTITLE eq InvestDashboard Web*" /T /F >nul 2>nul
rem Por si quedo algo escuchando en los puertos 5000/5173 (solo procesos python o node)
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 5000,5173 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue; if ($p -and $p.Name -in 'python','node') { Stop-Process -Id $p.Id -Force } }"
echo Cerrado.
"%SystemRoot%\System32\timeout.exe" /t 2 >nul
