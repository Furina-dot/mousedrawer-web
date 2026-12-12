@echo off
chcp 65001 >nul
title 鼠标路线绘制器 - 卸载
echo.
echo ================================================
echo   鼠标路线绘制器  卸载
echo ================================================
echo.

set "TARGET=%LOCALAPPDATA%\Programs\MouseDrawer"
set "START_MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\MouseDrawer"
set "DESKTOP=%USERPROFILE%\Desktop\鼠标路线绘制器.lnk"
set "REG=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\MouseDrawer"
set "DATA=%APPDATA%\MouseDrawer"

echo   安装目录: %TARGET%
echo   用户数据: %DATA%
echo   将卸载程序文件，用户配置是否保留请稍后选择。
echo.
echo   按 Ctrl+C 取消，或按任意键继续卸载...
pause >nul

:: 关程序
taskkill /F /IM 鼠标点击器.exe /T 2>nul
timeout /t 1 /nobreak >nul

:: 删注册表
echo [1/4] 删除卸载注册表...
reg delete "%REG%" /f 2>nul

:: 删开始菜单+桌面
echo [2/4] 删除开始菜单与桌面快捷方式...
if exist "%START_MENU%" rmdir /s /q "%START_MENU%"
if exist "%DESKTOP%" del /f /q "%DESKTOP%"

:: 问用户是否删数据
echo.
set /p KEEP="是否保留用户配置（轨迹/识别规则）? (Y=保留 默认) 输入 N 删除: "
if /i "%KEEP%"=="N" (
    echo [3/4] 删除用户数据目录: %DATA%
    if exist "%DATA%" rmdir /s /q "%DATA%"
) else (
    echo [3/4] 用户数据已保留: %DATA%
)

:: 删安装目录（自删除：异步删除，避免uninstall.bat自己锁住）
echo [4/4] 删除安装目录: %TARGET%
if exist "%TARGET%" (
    start "" /b cmd /c "ping 127.0.0.1 -n 2 >nul & rmdir /s /q "%TARGET%""
)

echo.
echo ================================================
echo   卸载完成 ✓
echo ================================================
echo.
pause
