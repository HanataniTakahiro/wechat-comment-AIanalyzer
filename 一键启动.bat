@echo off
chcp 65001 >nul
title 舆情分析工具 - 环境安装与启动

:: ============================================================
::  微信公众号舆情分析工具 — 一键安装 & 启动
::  适用: Windows 10/11
:: ============================================================

echo.
echo   ╔══════════════════════════════════════════╗
echo   ║    微信公众号评论区舆情分析工具          ║
echo   ║    v1.2 — 一键安装与启动                 ║
echo   ╚══════════════════════════════════════════╝
echo.

cd /d "%~dp0"

:: ---------- Step 1: Check Python ----------
echo [1/5] 检查 Python 环境...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo   [错误] 未找到 Python，请先安装 Python 3.9+
    echo   下载地址: https://www.python.org/downloads/
    echo   安装时请勾选 "Add Python to PATH"
    echo.
    pause
    exit /b 1
)
for /f "tokens=2 delims= " %%v in ('python --version 2^>^&1') do set PYVER=%%v
echo    ✓ 已检测到 Python %PYVER%

:: ---------- Step 2: Install pip dependencies ----------
echo.
echo [2/5] 安装 Python 依赖包...
cd backend
python -m pip install --quiet --upgrade pip >nul 2>&1
python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
if %errorlevel% neq 0 (
    echo   [警告] 清华源安装失败，尝试默认源...
    python -m pip install -r requirements.txt
    if %errorlevel% neq 0 (
        echo   [错误] 依赖安装失败，请检查网络连接
        pause
        exit /b 1
    )
)
echo   ✓ 依赖包安装完成

:: ---------- Step 3: Install Playwright browsers ----------
echo.
echo [3/5] 安装 Playwright 浏览器（首次约需下载 100MB）...
python -m playwright install chromium
if %errorlevel% neq 0 (
    echo   [警告] Playwright 浏览器安装失败
    echo   可稍后手动执行: python -m playwright install chromium
) else (
    echo   ✓ Playwright 浏览器安装完成
)

:: ---------- Step 4: Check .env config ----------
echo.
echo [4/5] 检查配置文件...
if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        echo   ! .env 已从 .env.example 创建，请编辑填入 API Key:
    ) else (
        echo   ! 请创建 backend\.env 文件并填入 API Key
    )
    echo.
    echo   必填配置:
    echo     DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxx
    echo.
    echo   可选配置:
    echo     DASHSCOPE_API_KEY=sk-xxxxxxxxxxxxxxxx  ^(通义千问免费^)
    echo.
    echo   编辑文件: backend\.env
    echo   ─────────────────────────────────
    echo   配置完成后按任意键继续启动...
    pause >nul
) else (
    echo   ✓ .env 配置文件已存在
)

:: ---------- Step 5: Start server ----------
echo.
echo [5/5] 启动分析工具...
echo.
echo   ╔══════════════════════════════════════════╗
echo   ║  服务启动中...                           ║
echo   ║  浏览器打开: http://127.0.0.1:5000      ║
echo   ║  按 Ctrl+C 停止服务                      ║
echo   ╚══════════════════════════════════════════╝
echo.

start "" http://127.0.0.1:5000
python app.py

:: If Flask exits, wait for user
echo.
echo 服务已停止。
pause
