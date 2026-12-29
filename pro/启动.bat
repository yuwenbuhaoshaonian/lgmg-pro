@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=%~dp0runtime\python.exe"
if exist "%PY%" goto portchk
where py >nul 2>nul
if %errorlevel%==0 (set "PY=py") else (set "PY=python")
:portchk
rem v1.2.1：8766 上已经有助手在跑，就直接把页面指过去，不再起第二个
rem （起两个会出现"一个窗口新版、一个窗口旧版"的糊涂账）
netstat -ano | findstr /r /c:"TCP.*:8766 .*LISTENING" >nul 2>nul
if %errorlevel%==0 (
  echo 已经有一个临工助手在运行，直接打开页面……
  start "" "http://127.0.0.1:8766/"
  timeout /t 2 >nul
  exit /b 0
)
echo ============================================
echo   临工助手 PRO - 设备管理
echo   启动后会自动打开浏览器，别关这个窗口
echo ============================================
echo.
"%PY%" server.py
echo.
echo 服务已停止，按任意键关闭窗口。
pause >nul
