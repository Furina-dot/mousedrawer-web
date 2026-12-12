@echo off
chcp 65001 >nul
cd /d "%~dp0"
REM 双击静默启动（隐藏 cmd 窗口），通过 VBS 调用 pythonw
start "" "run_hidden.vbs"
