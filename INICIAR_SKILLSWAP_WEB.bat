@echo off
setlocal
cd /d "%~dp0"
title SkillSwap Campus - Servidor web unificado
set "SKILLSWAP_API_URL=http://127.0.0.1:8000/api"
if not exist ".venv\Scripts\python.exe" (
 echo ERROR: falta .venv. Ejecuta desde la carpeta original del proyecto.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -c "import websockets" >nul 2>nul
if errorlevel 1 (
 echo Instalando la dependencia WebSocket del chat...
 ".venv\Scripts\python.exe" -m pip install "websockets>=12,<17"
 if errorlevel 1 (
  echo No se pudo instalar websockets. Comprueba la conexion a Internet.
  pause
  exit /b 1
 )
)
echo.
echo SkillSwap Campus: http://127.0.0.1:8000
 echo Deja esta ventana abierta mientras uses la web.
echo.
".venv\Scripts\python.exe" -m uvicorn deploy_web:app --host 127.0.0.1 --port 8000
if errorlevel 1 (
 echo.
 echo Si el puerto 8000 esta ocupado, detiene primero el otro servidor (Ctrl+C).
 pause
)
