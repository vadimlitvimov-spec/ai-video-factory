@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
set "VF_IMAGE="
for /f "delims=" %%i in ('docker compose images -q studio') do set "VF_IMAGE=%%i"
if not defined VF_IMAGE (
  echo Сначала запустите start.cmd и дождитесь открытия панели.
  pause
  exit /b 1
)
docker run --rm -it --network none --mount "type=bind,source=%CD%,target=/workspace" --entrypoint python "%VF_IMAGE%" -I -B /workspace/scripts/connect.py
if errorlevel 1 (
  echo Не удалось завершить настройку. См. docs\CONNECT.md.
  pause
  exit /b 1
)
echo Дождитесь окончания сборки заказов и заново откройте start.cmd.
pause
