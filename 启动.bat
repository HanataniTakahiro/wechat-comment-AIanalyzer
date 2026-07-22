@echo off
chcp 65001 >nul
title 舆情分析工具

cd /d "%~dp0\backend"

echo.
echo   ╔══════════════════════════════════════════╗
echo   ║  微信公众号舆情分析工具                   ║
echo   ║  浏览器打开: http://127.0.0.1:5000      ║
echo   ║  按 Ctrl+C 停止                          ║
echo   ╚══════════════════════════════════════════╝
echo.

:: 1s delay then open browser
start "" http://127.0.0.1:5000

python app.py
pause
