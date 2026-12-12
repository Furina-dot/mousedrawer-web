# -*- coding: utf-8 -*-
"""生成发行版：
   1) release\鼠标路线绘制器_v1.0.0_便携版.zip   → 解压即用，配置文件写exe同级
   2) release\鼠标路线绘制器_v1.0.0_安装版.zip   → 含 install.bat / uninstall.bat / 主exe
      双击 install.bat → 装到 %LOCALAPPDATA%\Programs\MouseDrawer\
                        → 开始菜单 + 桌面快捷方式 + 添加/删除程序中可卸载
"""
import os, sys, zipfile, shutil, io, subprocess, datetime

ROOT   = os.path.dirname(os.path.abspath(__file__))
DIST   = os.path.join(ROOT, "dist")
OUT    = os.path.join(ROOT, "release")
os.makedirs(OUT, exist_ok=True)

EXE    = os.path.join(DIST, "鼠标点击器.exe")
VER    = "2.5.0"
APP_EN = "MouseDrawer"
APP_CN = "鼠标路线绘制器"

if not os.path.isfile(EXE):
    sys.exit("ERROR: 找不到 %s，先运行 PyInstaller 打包" % EXE)

print("构建版本 %s..." % VER)

# ------------------ 通用：install.bat ------------------
INSTALL_BAT = r"""@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

:: === 鼠标路线绘制器 安装脚本 ===
title 鼠标路线绘制器 - 安装 v{VER}
cd /d "%~dp0"

:: 目标安装目录（当前用户，不需要管理员）
set "TARGET=%LOCALAPPDATA%\Programs\MouseDrawer"
set "START_MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\MouseDrawer"
set "DESKTOP=%USERPROFILE%\Desktop"
set "EXENAME=鼠标点击器.exe"
set "UNINSTALL=uninstall.bat"

echo.
echo ================================================
echo   {APP_CN}  v{VER}  安装
echo ================================================
echo.
echo   安装位置: %TARGET%
echo   开始菜单: %START_MENU%
echo   桌面快捷方式: 是
echo.
echo   按 Ctrl+C 取消，或按任意键开始安装...
pause >nul

:: 1) 创建目录
echo [1/5] 创建目录...
if not exist "%TARGET%" mkdir "%TARGET%"
if not exist "%START_MENU%" mkdir "%START_MENU%"

:: 2) 复制文件
echo [2/5] 复制程序文件到安装目录...
copy /y "%EXENAME%" "%TARGET%\" >nul
copy /y "%UNINSTALL%" "%TARGET%\" >nul
echo       EXE  复制完成。
echo       卸载脚本 复制完成。

:: 3) 开始菜单快捷方式 (用 PowerShell 创建 .lnk 带图标)
echo [3/5] 创建开始菜单快捷方式...
powershell -NoProfile -Command ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%START_MENU%\{APP_CN}.lnk');" ^
  "$s.TargetPath='%TARGET%\%EXENAME%';" ^
  "$s.WorkingDirectory='%TARGET%';" ^
  "$s.IconLocation='%TARGET%\%EXENAME%,0';" ^
  "$s.WindowStyle=7;" ^
  "$s.Save()"
powershell -NoProfile -Command ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%START_MENU%\卸载 {APP_CN}.lnk');" ^
  "$s.TargetPath='%TARGET%\%UNINSTALL%';" ^
  "$s.WorkingDirectory='%TARGET%';" ^
  "$s.IconLocation='shell32.dll,31';" ^
  "$s.Save()"

:: 4) 桌面快捷方式
echo [4/5] 创建桌面快捷方式...
powershell -NoProfile -Command ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%DESKTOP%\{APP_CN}.lnk');" ^
  "$s.TargetPath='%TARGET%\%EXENAME%';" ^
  "$s.WorkingDirectory='%TARGET%';" ^
  "$s.IconLocation='%TARGET%\%EXENAME%,0';" ^
  "$s.WindowStyle=7;" ^
  "$s.Save()"

:: 5) 写卸载注册表
echo [5/5] 注册"添加或删除程序"...
set "REG=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_EN}"
reg add "%REG%" /v DisplayName     /t REG_SZ /d "{APP_CN} v{VER}" /f >nul
reg add "%REG%" /v DisplayVersion  /t REG_SZ /d "{VER}"        /f >nul
reg add "%REG%" /v Publisher       /t REG_SZ /d "MouseDrawer Studio" /f >nul
reg add "%REG%" /v InstallLocation /t REG_SZ /d "%TARGET%"     /f >nul
reg add "%REG%" /v UninstallString /t REG_SZ /d "\"%TARGET%\%UNINSTALL%\"" /f >nul
reg add "%REG%" /v QuietUninstallString /t REG_SZ /d "\"%TARGET%\%UNINSTALL%\"" /f >nul
for %%A in ("%TARGET%\%EXENAME%") do set "SZ=%%~zA"
set /a SZMB=%SZ%/1048576
reg add "%REG%" /v EstimatedSize   /t REG_DWORD /d %SZMB% /f >nul
reg add "%REG%" /v NoModify        /t REG_DWORD /d 1 /f >nul
reg add "%REG%" /v NoRepair        /t REG_DWORD /d 1 /f >nul
reg add "%REG%" /v URLInfoAbout    /t REG_SZ /d "https://example.com" /f >nul

echo.
echo ================================================
echo   安装完成 ✓
echo   开始菜单/桌面都已生成 "{APP_CN}" 快捷方式
echo   可在 设置 → 应用 → 安装的应用 中卸载
echo ================================================
echo.
pause
"""

# ------------------ 通用：uninstall.bat ------------------
UNINSTALL_BAT = r"""@echo off
chcp 65001 >nul
title 鼠标路线绘制器 - 卸载
echo.
echo ================================================
echo   {APP_CN}  卸载
echo ================================================
echo.

set "TARGET=%LOCALAPPDATA%\Programs\MouseDrawer"
set "START_MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\MouseDrawer"
set "DESKTOP=%USERPROFILE%\Desktop\{APP_CN}.lnk"
set "REG=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_EN}"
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

:: 删开始菜单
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

:: 删安装目录（自删除，需要用 cmd 异步删）
echo [4/4] 删除安装目录: %TARGET%
if exist "%TARGET%" (
    :: 用异步删除，避免自己正在运行 uninstall.bat 删不掉自身目录
    start "" /b cmd /c "ping 127.0.0.1 -n 2 >nul & rmdir /s /q "%TARGET%""
)

echo.
echo ================================================
echo   卸载完成 ✓
echo ================================================
echo.
pause
"""

INSTALL_BAT   = INSTALL_BAT.replace("{VER}", VER).replace("{APP_EN}", APP_EN).replace("{APP_CN}", APP_CN)
UNINSTALL_BAT = UNINSTALL_BAT.replace("{APP_EN}", APP_EN).replace("{APP_CN}", APP_CN)

# ------------------ 1) 便携版 zip ------------------
def mkzip(zip_path, items):
    """items = [(arcname, realpath_or_content_bytes)]"""
    os.makedirs(os.path.dirname(os.path.abspath(zip_path)), exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for arc, src in items:
            if isinstance(src, bytes):
                z.writestr(arc, src)
            elif isinstance(src, str) and os.path.isfile(src):
                z.write(src, arc)
            elif isinstance(src, str) and os.path.isdir(src):
                for root, _, files in os.walk(src):
                    for f in files:
                        fp = os.path.join(root, f)
                        rel = os.path.relpath(fp, src).replace(os.sep, "/")
                        z.write(fp, arc.rstrip("/") + "/" + rel)
    print("  +", zip_path, "(%d KB)" % (os.path.getsize(zip_path)//1024))

# 便携版：exe + portable.txt 标记（强制同级数据目录）+ 使用说明
portable_marker = "把此文件和 鼠标点击器.exe 放在同一目录，配置文件会保存在 exe 旁边。\r\n删掉此文件，exe 会改为自动写入 %%APPDATA%%\\MouseDrawer（安装模式）。\r\n"
portable_readme = (
    "【鼠标路线绘制器 v%s - 便携版】\r\n"
    "1. 双击 鼠标点击器.exe 直接运行，不需要安装。\r\n"
    "2. 所有配置（trajectories.json / auto_rule.json / USER_TEMPLATES.npy）保存在本目录。\r\n"
    "3. 热键：录制默认 F8，绘制停止 Esc。\r\n"
    "4. 建议把整个文件夹放到非系统盘，如 D:\\Tools\\MouseDrawer\\\r\n"
    "5. 卸载 = 直接删除整个文件夹即可。\r\n"
) % VER
portable_items = [
    ("鼠标点击器.exe", EXE),
    ("portable.txt", portable_marker.encode("utf-8-sig")),
    ("使用说明.txt", portable_readme.encode("utf-8-sig")),
]
mkzip(os.path.join(OUT, f"{APP_CN}_v{VER}_便携版.zip"), portable_items)

# ------------------ 2) 安装版 zip：exe + install.bat + uninstall.bat + 使用说明 ------------------
setup_readme = (
    "【鼠标路线绘制器 v%s - 安装版】\r\n"
    "\r\n"
    "★ 推荐安装方式：\r\n"
    "  右键 install.bat → 以当前用户身份运行（不需要管理员）\r\n"
    "  安装位置：%%LOCALAPPDATA%%\\Programs\\MouseDrawer\r\n"
    "  用户配置：%%APPDATA%%\\MouseDrawer\r\n"
    "  卸载：设置 → 应用 → 安装的应用 → 找到『鼠标路线绘制器』→ 卸载\r\n"
    "       或双击安装目录下的 uninstall.bat\r\n"
    "\r\n"
    "★ 也可以不用安装，直接双击 鼠标点击器.exe 当单文件便携版使用\r\n"
    "  （此时如果同目录没有 portable.txt，配置将写到 %%APPDATA%%\\MouseDrawer）\r\n"
) % VER
setup_items = [
    ("鼠标点击器.exe", EXE),
    ("install.bat",   INSTALL_BAT.encode("utf-8-sig")),
    ("uninstall.bat", UNINSTALL_BAT.encode("utf-8-sig")),
    ("使用说明.txt", setup_readme.encode("utf-8-sig")),
]
mkzip(os.path.join(OUT, f"{APP_CN}_v{VER}_安装版.zip"), setup_items)

# ------------------ 3) 纯单文件 exe（直接扔出去）------------------
shutil.copy2(EXE, os.path.join(OUT, f"{APP_CN}_v{VER}_单文件.exe"))
print("  +", os.path.join(OUT, f"{APP_CN}_v{VER}_单文件.exe"),
      "(%d MB)" % (os.path.getsize(EXE)//1048576))

print("\n全部发行版已生成在 release\\ 目录：")
for fn in sorted(os.listdir(OUT)):
    fp = os.path.join(OUT, fn)
    sz = os.path.getsize(fp)
    unit = "KB" if sz < 1048576 else "MB"
    v  = sz//1024 if unit == "KB" else sz//1048576
    print("    %-50s %d %s" % (fn, v, unit))
