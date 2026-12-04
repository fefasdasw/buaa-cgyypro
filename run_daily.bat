@echo off
chcp 65001 >nul
REM ===== BH_cgyy 纯API加速版 : 每日任务 =====
REM 使用前请设置环境变量 BUAA_SSO_USER / BUAA_SSO_PASSWORD（不要在此写真实值）
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if "%BUAA_SSO_USER%"=="" set BUAA_SSO_USER=YOUR_STUDENT_ID
if "%BUAA_SSO_PASSWORD%"=="" set BUAA_SSO_PASSWORD=YOUR_PASSWORD
REM 可选：推送地址(Server酱/Bark等)，留空则不推送
if "%CGYY_NOTIFY_URL%"=="" set CGYY_NOTIFY_URL=
echo ===== BH_cgyy 纯API加速版 TASK START %date% %time% =====
python scheduled_booking.py --config artifacts\web\config.yaml --daily --payment-qr --captcha-repo artifacts\Text_select_captcha --captcha-font C:\Windows\Fonts\msyh.ttc
echo ===== BH_cgyy 纯API加速版 TASK END exit=%ERRORLEVEL% =====
