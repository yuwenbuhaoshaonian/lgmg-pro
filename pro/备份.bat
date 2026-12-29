@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在备份数据库（VACUUM INTO，完整一致副本）...
set "PY=%~dp0runtime\python.exe"
if exist "%PY%" goto run
where py >nul 2>nul
if %errorlevel%==0 (set "PY=py") else (set "PY=python")
:run
"%PY%" -c "import server;print('已备份到 db\\backup\\', server.bak())"
echo.
echo 当前备份列表：
dir /b /o-d db\backup\*.db
echo.
pause