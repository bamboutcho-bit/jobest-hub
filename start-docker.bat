@echo off
rem JoBestHub with Docker for Windows: double-click. Needs Docker Desktop running.
cd /d "%~dp0"
if "%JOBESTHUB_PORT%"=="" set JOBESTHUB_PORT=8080
if /i "%1"=="stop" (docker compose -f docker-compose.local.yml --profile scheduler down & goto :end)
docker info >nul 2>nul || (echo Docker is not running. Start Docker Desktop and try again. & goto :end)
docker compose -f docker-compose.local.yml up -d --build || goto :end
echo Waiting for JoBestHub to start...
powershell -NoProfile -Command "for($i=0;$i -lt 90;$i++){try{Invoke-WebRequest -UseBasicParsing http://127.0.0.1:%JOBESTHUB_PORT%/health -TimeoutSec 2 ^| Out-Null; exit 0}catch{Start-Sleep 2}}; exit 1" || (echo Not up yet. Check: docker compose -f docker-compose.local.yml logs & goto :end)
echo JoBestHub is running at http://localhost:%JOBESTHUB_PORT%  - create your account with Sign up.
echo To stop it: start-docker.bat stop
start "" http://localhost:%JOBESTHUB_PORT%
:end
pause
