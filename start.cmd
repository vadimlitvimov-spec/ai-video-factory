@echo off
setlocal
cd /d "%~dp0" || exit /b 1
docker compose version >nul 2>&1 || goto :docker
docker info >nul 2>&1 || goto :docker
if not exist ".env" copy /-Y ".env.example" ".env" >nul || goto :failed
echo Starting AI Video Factory. The first build may take several minutes.
docker compose up -d --build --wait --wait-timeout 180 || goto :failed
docker compose exec -T studio vf-doctor || goto :failed
powershell.exe -NoProfile -Command "$url = docker compose exec -T studio vf-login; if ($LASTEXITCODE -ne 0 -or $url -notmatch '^http://(127\.0\.0\.1|localhost):[0-9]+/#ticket=[a-zA-Z0-9_-]+&next=#/own-broll$') {exit 1}; Start-Process -FilePath $url"
if errorlevel 1 goto :failed
exit /b 0
:docker
echo Install and start Docker Desktop with Linux containers. Then run start.cmd again.
pause
exit /b 1
:failed
echo Check Docker Desktop and read SETUP.md. For startup errors run docker compose logs --tail 60
pause
exit /b 1
