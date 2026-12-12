@echo off
chcp 65001 >nul
cd /d "%~dp0"
REM 启动纯坐标连点器（电脑版炸鱼）
REM pythonw 无控制台窗口；如需看错误信息，把下面这行的 pythonw 改成 python
start "" "C:\Users\Administrator\AppData\Local\Programs\Python\Python310\pythonw.exe" clicker.py
