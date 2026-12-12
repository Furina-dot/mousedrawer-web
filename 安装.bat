@echo off
chcp 65001 >nul
title 鼠标路线绘制器 - 一键安装 v1.0.0
setlocal EnableDelayedExpansion

:: ==== 路径 ====
set "EXE_SRC=%~dp0dist\鼠标点击器.exe"
set "TARGET=%LOCALAPPDATA%\Programs\MouseDrawer"
set "START=%APPDATA%\Microsoft\Windows\Start Menu\Programs\MouseDrawer"
set "DESKTOP=%USERPROFILE%\Desktop"
set "REG=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\MouseDrawer"
set "APP=鼠标路线绘制器"
set "VER=1.0.0"
set "EXE_NAME=鼠标点击器.exe"
set "UNINST_BAT=卸载.bat"

if not exist "%EXE_SRC%" (
    echo [错误] 找不到 %EXE_SRC%
    echo 请把本 bat 放在 项目根目录（和 dist\ 文件夹同级） 再运行。
    pause & exit /b 1
)

echo.
echo ================================================
echo   %APP%  v%VER%  一键安装
echo ================================================
echo   安装位置 : %TARGET%
echo   开始菜单 : %START%
echo   桌面快捷 : %DESKTOP%\%APP%.lnk
echo   注册表   : %REG%
echo.
echo   按 Ctrl+C 取消，或按任意键开始安装...
pause >nul

:: [1/5] 复制文件
echo [1/5] 复制程序与卸载脚本...
if not exist "%TARGET%" mkdir "%TARGET%"
copy /y "%EXE_SRC%" "%TARGET%\%EXE_NAME%" >nul
echo       主程序  OK
call :MakeUninstaller > "%TARGET%\%UNINST_BAT%"
echo       卸载脚本 OK

:: [2/5] 开始菜单
echo [2/5] 创建开始菜单...
if not exist "%START%" mkdir "%START%"
powershell -NoProfile -Command "$w=(New-Object -ComObject WScript.Shell).CreateShortcut('%START%\%APP%.lnk');$w.TargetPath='%TARGET%\%EXE_NAME%';$w.WorkingDirectory='%TARGET%';$w.IconLocation='%TARGET%\%EXE_NAME%,0';$w.WindowStyle=1;$w.Save()"
powershell -NoProfile -Command "$w=(New-Object -ComObject WScript.Shell).CreateShortcut('%START%\卸载 %APP%.lnk');$w.TargetPath='%TARGET%\%UNINST_BAT%';$w.WorkingDirectory='%TARGET%';$w.IconLocation='shell32.dll,31';$w.WindowStyle=1;$w.Save()"
echo       OK

:: [3/5] 桌面
echo [3/5] 创建桌面快捷方式...
powershell -NoProfile -Command "$w=(New-Object -ComObject WScript.Shell).CreateShortcut('%DESKTOP%\%APP%.lnk');$w.TargetPath='%TARGET%\%EXE_NAME%';$w.WorkingDirectory='%TARGET%';$w.IconLocation='%TARGET%\%EXE_NAME%,0';$w.WindowStyle=1;$w.Save()"
echo       OK

:: [4/5] 注册表
echo [4/5] 注册到"设置-应用"...
for %%A in ("%TARGET%\%EXE_NAME%") do set SZ=%%~zA
set /a SZMB=%SZ%/1048576
reg add "%REG%" /v DisplayName          /t REG_SZ    /d "%APP% v%VER%"            /f >nul
reg add "%REG%" /v DisplayVersion       /t REG_SZ    /d "%VER%"                   /f >nul
reg add "%REG%" /v Publisher            /t REG_SZ    /d "MouseDrawer Studio"       /f >nul
reg add "%REG%" /v InstallLocation      /t REG_SZ    /d "%TARGET%"                 /f >nul
reg add "%REG%" /v DisplayIcon          /t REG_SZ    /d "%TARGET%\%EXE_NAME%,0"    /f >nul
reg add "%REG%" /v UninstallString      /t REG_SZ    /d "\"%TARGET%\%UNINST_BAT%\"" /f >nul
reg add "%REG%" /v QuietUninstallString /t REG_SZ    /d "\"%TARGET%\%UNINST_BAT%\"" /f >nul
reg add "%REG%" /v EstimatedSize        /t REG_DWORD /d %SZMB%                     /f >nul
reg add "%REG%" /v NoModify             /t REG_DWORD /d 1                          /f >nul
reg add "%REG%" /v NoRepair             /t REG_DWORD /d 1                          /f >nul
reg add "%REG%" /v URLInfoAbout         /t REG_SZ    /d "about:blank"              /f >nul
echo       OK  %SZMB% MB

:: [5/5] 验证
echo.
echo [5/5] 验证...
set ERR=0
if exist "%TARGET%\%EXE_NAME%" (echo   主程序         OK) else (echo   主程序         FAIL & set ERR=1)
if exist "%TARGET%\%UNINST_BAT%" (echo   卸载脚本       OK) else (echo   卸载脚本       FAIL & set ERR=1)
if exist "%START%\%APP%.lnk"    (echo   开始菜单-启动  OK) else (echo   开始菜单-启动  FAIL & set ERR=1)
if exist "%DESKTOP%\%APP%.lnk"  (echo   桌面快捷方式   OK) else (echo   桌面快捷方式   FAIL & set ERR=1)
reg query "%REG%" /v DisplayName >nul 2>nul && (echo   卸载注册表     OK) || (echo   卸载注册表     FAIL & set ERR=1)
echo.
if "%ERR%"=="0" (
    echo ================================================
    echo   安装完成
    echo   桌面已出现 "%APP%" 图标，可双击启动。
    echo   设置 - 应用 - 安装的应用 中可见 "%APP% v%VER%"，可一键卸载。
    echo   开始菜单也有 "%APP%" 和 "卸载 %APP%" 两个快捷方式。
    echo ================================================
) else (
    echo   部分步骤失败，请滚动查看上方具体信息。
)
echo.
pause
exit /b 0

:: 内嵌卸载脚本（用 :MakeUninstaller 子程序输出，避免 cmd 转义地狱）
:MakeUninstaller
echo @echo off
echo chcp 65001 ^>nul
echo title %APP% - 卸载
echo setlocal
echo set "TARGET=%TARGET%"
echo set "START=%START%"
echo set "DESKTOP=%DESKTOP%\%APP%.lnk"
echo set "REG=%REG%"
echo set "DATA=%APPDATA%\MouseDrawer"
echo echo.
echo echo ================================================
echo echo   %APP%  卸载
echo echo ================================================
echo echo.
echo echo   安装目录: %%TARGET%%
echo echo   用户数据: %%DATA%%
echo echo.
echo echo   按 Ctrl+C 取消，或按任意键继续...
echo pause ^>nul
echo taskkill /F /IM 鼠标点击器.exe /T 2^>nul
echo timeout /t 1 /nobreak ^>nul
echo echo [1/4^] 删除快捷方式...
echo if exist "%%START%%" rmdir /s /q "%%START%%"
echo if exist "%%DESKTOP%%" del /f /q "%%DESKTOP%%"
echo echo [2/4^] 删除注册表...
echo reg delete "%%REG%%" /f 2^>nul
echo echo.
echo set /p K="是否保留用户配置 (轨迹/识别规则)? (Y保留 默认) 输入N 删除: "
echo if /i "%%K%%"=="N" ^(
echo     echo [3/4^] 删除用户数据 %%DATA%%
echo     if exist "%%DATA%%" rmdir /s /q "%%DATA%%"
echo ^) else ^(
echo     echo [3/4^] 已保留用户数据 %%DATA%%
echo ^)
echo echo [4/4^] 删除安装目录...
echo if exist "%%TARGET%%" (
echo     echo Y ^| del /f /q "%%TARGET%%\*.*" ^>nul 2^>^&1
echo     rmdir /s /q "%%TARGET%%" 2^>nul
echo ^)
echo echo.
echo echo ================================================
echo echo   卸载完成
echo echo ================================================
echo pause
exit /b
