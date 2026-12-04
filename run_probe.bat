@echo off
chcp 65001 >nul
REM ===== BH_cgyy 纯API加速版 : 纯 API 自检(只读,不下单) =====
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if "%BUAA_SSO_USER%"=="" set BUAA_SSO_USER=YOUR_STUDENT_ID
if "%BUAA_SSO_PASSWORD%"=="" set BUAA_SSO_PASSWORD=YOUR_PASSWORD
python fast_api.py --user %BUAA_SSO_USER% --password %BUAA_SSO_PASSWORD% --site 38 --captcha-repo artifacts\Text_select_captcha --captcha-font C:\Windows\Fonts\msyh.ttc
echo.
echo ==== probe finished (no order) ====
pause
