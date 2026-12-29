@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   临工助手 PRO - 设备管理
echo   启动后会自动打开浏览器，别关这个窗口
echo ============================================
echo.
set "PY=%~dp0runtime\python.exe"
if exist "%PY%" goto run
where py >nul 2>nul
if %errorlevel%==0 (set "PY=py") else (set "PY=python")
:run
"%PY%" server.py
echo.
echo 服务已停止，按任意键关闭窗口。
pause >nul