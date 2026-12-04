@echo off
chcp 65001 >nul
REM ===== BH_cgyy 纯API加速版 : 网页控制台 http://127.0.0.1:8765 =====
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
REM 可选推送地址，留空不推送
if "%CGYY_NOTIFY_URL%"=="" set CGYY_NOTIFY_URL=
python web_app.py
pause
