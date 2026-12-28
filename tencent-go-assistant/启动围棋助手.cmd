@echo off
setlocal
chcp 65001 >nul
title 腾讯围棋助手 - KataGo
cd /d "%~dp0" || exit /b 1
set "VENV=%~dp0..\.venv"
if exist "%~dp0.venv\Scripts\python.exe" set "VENV=%~dp0.venv"
if exist "%VENV%\tcl8.6\init.tcl" set "TCL_LIBRARY=%VENV%\tcl8.6"
if exist "%VENV%\tk8.6\tk.tcl" set "TK_LIBRARY=%VENV%\tk8.6"
if not exist "%VENV%\Scripts\python.exe" goto missing
if not exist "weiqi\assistant_go.py" goto missing
if not exist "weiqi\engine\katago.exe" goto missing
if not exist "weiqi\network.bin.gz" goto missing
if /i "%~1"=="/check" goto check
echo 正在启动腾讯围棋助手，测试结束时请从助手窗口退出。
"%VENV%\Scripts\python.exe" -B -X utf8 "weiqi\assistant_go.py"
if errorlevel 1 goto failed
exit /b 0
:check
"%VENV%\Scripts\python.exe" -B -X utf8 "weiqi\verify_panel.py"
exit /b %errorlevel%
:missing
echo 请检查 Python 环境、围棋助手源码、引擎和模型文件是否齐全。
:failed
if /i "%~1"=="/check" exit /b 1
echo 启动或运行失败，请查看上方报错。
pause
exit /b 1
