@echo off
chcp 65001 >nul
title 鼠标路线绘制器 - 卸载
setlocal
set "TARGET=%LOCALAPPDATA%\Programs\MouseDrawer"
set "START=%APPDATA%\Microsoft\Windows\Start Menu\Programs\MouseDrawer"
set "DESKTOP=%USERPROFILE%\Desktop\鼠标路线绘制器.lnk"
set "REG=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\MouseDrawer"
set "DATA=%APPDATA%\MouseDrawer"
echo.
echo ================================================
echo   鼠标路线绘制器  卸载
echo ================================================
echo.
echo   安装目录: %TARGET%
echo   用户数据: %DATA%
echo.
echo   按 Ctrl+C 取消，或按任意键继续...
pause >nul
taskkill /F /IM 鼠标点击器.exe /T 2>nul
timeout /t 1 /nobreak >nul
echo.
echo [1/4] 删除快捷方式...
if exist "%START%" rmdir /s /q "%START%"
if exist "%DESKTOP%" del /f /q "%DESKTOP%"
echo [2/4] 删除注册表...
reg delete "%REG%" /f 2>nul
echo.
set /p K="是否保留用户配置 (轨迹/识别规则)? (Y保留 默认) 输入N 删除: "
if /i "%K%"=="N" (
    echo [3/4] 删除用户数据 %DATA%
    if exist "%DATA%" rmdir /s /q "%DATA%"
) else (
    echo [3/4] 已保留用户数据 %DATA%
)
echo [4/4] 删除安装目录...
if exist "%TARGET%" (
    echo Y | del /f /q "%TARGET%\*.*" >nul 2>&1
    rmdir /s /q "%TARGET%" 2>nul
)
echo.
echo ================================================
echo   卸载完成
echo ================================================
pause
