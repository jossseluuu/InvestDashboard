@echo off
setlocal
cd /d "%~dp0"
title InvestDashboard - iniciando

where python >nul 2>nul || (echo [ERROR] No se encuentra Python 3.11 o superior. Instalalo desde https://www.python.org & pause & exit /b 1)
where npm >nul 2>nul || (echo [ERROR] No se encuentra Node.js. Instalalo desde https://nodejs.org & pause & exit /b 1)

rem --- Si ya esta en marcha, solo abre el navegador ---
curl -s -o nul http://127.0.0.1:5173 && (echo InvestDashboard ya estaba en marcha. & start "" http://localhost:5173 & exit /b 0)

rem --- Entorno Python (solo la primera vez o si cambian las dependencias) ---
if not exist "backend\.venv\Scripts\python.exe" (
  echo Creando entorno Python...
  python -m venv backend\.venv || goto :fail
)
fc /b backend\requirements.txt backend\.venv\req.stamp >nul 2>nul || (
  echo Instalando dependencias de Python, puede tardar unos minutos...
  backend\.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r backend\requirements.txt || goto :fail
  copy /y backend\requirements.txt backend\.venv\req.stamp >nul
)

rem --- Dependencias del frontend ---
fc /b frontend\package-lock.json frontend\node_modules\lock.stamp >nul 2>nul || (
  echo Instalando dependencias del frontend...
  pushd frontend
  call npm install --no-audit --no-fund || (popd & goto :fail)
  copy /y package-lock.json node_modules\lock.stamp >nul
  popd
)

rem --- Claves de seguridad en backend\.env (solo rellena las que esten vacias) ---
backend\.venv\Scripts\python.exe backend\scripts\init_env.py || goto :fail

rem --- Arranque: dos ventanas minimizadas (API y web) ---
start "InvestDashboard API" /min /D "%~dp0backend" cmd /k ".venv\Scripts\python.exe app.py"
start "InvestDashboard Web" /min /D "%~dp0frontend" cmd /k "npm run dev -- --strictPort"

echo Esperando a que arranque...
for /l %%i in (1,1,60) do (
  curl -s -o nul http://127.0.0.1:5000/api/health && curl -s -o nul http://127.0.0.1:5173 && goto :ready
  "%SystemRoot%\System32\timeout.exe" /t 1 /nobreak >nul
)
echo [AVISO] Tarda mas de lo normal. Revisa las ventanas "InvestDashboard API" y "InvestDashboard Web" en la barra de tareas.
pause
exit /b 1

:ready
echo Listo: http://localhost:5173   (para parar: Cerrar.bat)
start "" http://localhost:5173
"%SystemRoot%\System32\timeout.exe" /t 3 >nul
exit /b 0

:fail
echo [ERROR] No se pudo preparar el entorno. Revisa el mensaje de arriba.
pause
exit /b 1
