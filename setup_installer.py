# -*- coding: utf-8 -*-
"""Setup_鼠标路线绘制器 —— 一个 EXE 同时承担『安装』+『卸载』。

用法：
  Setup_鼠标路线绘制器.exe                  安装（图形化确认，完成后弹窗）
  Setup_鼠标路线绘制器.exe --silent         静默安装，无交互
  Setup_鼠标路线绘制器.exe --do-uninstall   卸载（默认图形化）
  Setup_鼠标路线绘制器.exe --do-uninstall --silent  静默卸载

打包方式：
  PyInstaller --onefile --console --name Setup_鼠标路线绘制器
              --icon app.ico setup_installer.py
  （console 子系统即可——安装/卸载过程以消息框为主，不需要 --windowed）
"""
import os, sys, shutil, subprocess, time, argparse, traceback, ctypes
import winreg  # stdlib on Windows

APP_CN       = "鼠标路线绘制器"
APP_EN       = "MouseDrawer"
VER          = "1.0.0"
PUBLISHER    = "MouseDrawer Studio"
EXE_MAIN     = "鼠标点击器.exe"
SETUP_FN     = "Setup_卸载.exe"          # 安装目录内的自身副本（供卸载入口用）
UNINST_REG   = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\%s" % APP_EN

# 常量
MB_OK            = 0x00000000
MB_YESNO         = 0x00000004
MB_ICONINFO      = 0x00000040
MB_ICONWARN      = 0x00000030
MB_ICONERR       = 0x00000010
MB_ICONQUESTION  = 0x00000020
IDOK, IDYES, IDNO, IDCANCEL = 1, 6, 7, 2


def msgbox(text, title=APP_CN, flags=MB_OK | MB_ICONINFO):
    return ctypes.windll.user32.MessageBoxW(0, str(text), title, flags)


# ---------------- 通用：建快捷方式（通过 PowerShell WScript.Shell COM） ----------------
def make_link(lnk_path, target, workdir, icon, desc="", window_style=1):
    """返回是否成功。"""
    def q(s):
        return str(s).replace("'", "''")
    script = (
        "$ErrorActionPreference = 'Stop'; "
        "$sh = New-Object -ComObject WScript.Shell; "
        f"$s = $sh.CreateShortcut('{q(lnk_path)}'); "
        f"$s.TargetPath = '{q(target)}'; "
        f"$s.WorkingDirectory = '{q(workdir)}'; "
        f"$s.IconLocation = '{q(icon)}'; "
        f"$s.WindowStyle = {int(window_style)}; "
    )
    if desc:
        script += f"$s.Description = '{q(desc)}'; "
    script += "$s.Save();"
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode == 0 and os.path.isfile(lnk_path):
            return True
        # 失败：打印 stderr 供查
        sys.stderr.write("make_link powershell rc=%s\nSTDERR=%s\n" % (r.returncode, r.stderr))
        return False
    except Exception as e:
        sys.stderr.write("make_link exception: %s\n" % e)
        return False


# ---------------- 安装侧 ----------------
def find_main_exe() -> str:
    """返回主程序（鼠标点击器.exe）绝对路径；找不到返回 ''。
    查找顺序：本 exe 同级 → 本 exe 同级 dist\ → 命令行 --exe 显式指定。"""
    # 命令行 --exe
    for i, a in enumerate(sys.argv):
        if a == "--exe" and i + 1 < len(sys.argv):
            p = sys.argv[i + 1]
            if os.path.isfile(p):
                return os.path.abspath(p)
    base = os.path.dirname(os.path.abspath(
        sys.executable if getattr(sys, "frozen", False) else __file__))
    candidates = [
        os.path.join(base, EXE_MAIN),
        os.path.join(base, "dist", EXE_MAIN),
        os.path.join(base, "..", "dist", EXE_MAIN),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return os.path.abspath(c)
    return ""


def write_registry(target_dir: str, main_exe: str, uninstaller_exe: str):
    sz_bytes = os.path.getsize(main_exe) if os.path.isfile(main_exe) else 0
    sz_mb = max(1, sz_bytes // 1048576)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINST_REG, 0,
                            winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY) as k:
        winreg.SetValueEx(k, "DisplayName",          0, winreg.REG_SZ,    f"{APP_CN} v{VER}")
        winreg.SetValueEx(k, "DisplayVersion",       0, winreg.REG_SZ,    VER)
        winreg.SetValueEx(k, "Publisher",            0, winreg.REG_SZ,    PUBLISHER)
        winreg.SetValueEx(k, "InstallLocation",      0, winreg.REG_SZ,    target_dir)
        winreg.SetValueEx(k, "DisplayIcon",          0, winreg.REG_SZ,    f"{main_exe},0")
        winreg.SetValueEx(k, "UninstallString",      0, winreg.REG_SZ,    f'"{uninstaller_exe}" --do-uninstall')
        winreg.SetValueEx(k, "QuietUninstallString", 0, winreg.REG_SZ,    f'"{uninstaller_exe}" --do-uninstall --silent')
        winreg.SetValueEx(k, "EstimatedSize",        0, winreg.REG_DWORD, sz_mb)
        winreg.SetValueEx(k, "NoModify",             0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair",             0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "URLInfoAbout",         0, winreg.REG_SZ,    "about:blank")


def registry_exists() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINST_REG, 0, winreg.KEY_READ):
            return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def do_install(silent: bool = False) -> int:
    target_dir   = os.path.join(os.environ.get("LOCALAPPDATA", os.getcwd()), "Programs", APP_EN)
    start_dir    = os.path.join(os.environ.get("APPDATA",    os.getcwd()),
                                "Microsoft", "Windows", "Start Menu", "Programs", APP_EN)
    desktop      = os.path.join(os.environ.get("USERPROFILE", os.getcwd()), "Desktop")
    data_dir     = os.path.join(os.environ.get("APPDATA",    os.getcwd()), APP_EN)

    main_src = find_main_exe()
    if not main_src:
        text = (
            f"找不到待安装的主程序『{EXE_MAIN}』。\n\n"
            f"请把本安装器放到以下任一位置后再运行：\n"
            f"  · 与『{EXE_MAIN}』同一目录\n"
            f"  · 项目根目录（其下需有『dist\\{EXE_MAIN}』）\n"
            f"  · 或通过命令行：Setup_鼠标路线绘制器.exe --exe \"C:\\完整路径\\{EXE_MAIN}\""
        )
        if silent:
            print("ERROR:", text)
        else:
            msgbox(text, f"{APP_CN} 安装失败", MB_OK | MB_ICONERR)
        return 2

    main_dst     = os.path.join(target_dir, EXE_MAIN)
    uninst_dst   = os.path.join(target_dir, SETUP_FN)
    self_source  = os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__)

    summary = (
        f"{APP_CN}  v{VER}  安装确认\n\n"
        f"  主程序源：\n    {main_src}\n\n"
        f"  安装到：\n    {target_dir}\n\n"
        f"  开始菜单：\n    {start_dir}\n\n"
        f"  桌面快捷方式：\n    {desktop}\\{APP_CN}.lnk\n\n"
        f"  用户数据：\n    {data_dir}\n\n"
        f"点击『是』开始安装，『否』取消。"
    )
    if not silent and msgbox(summary, f"{APP_CN} 安装", MB_YESNO | MB_ICONQUESTION) != IDYES:
        return 0

    step = [0]
    def s(x): step[0] += 1; print(f"[{step[0]}/5] {x}", flush=True)

    try:
        # [1] 复制文件
        os.makedirs(target_dir, exist_ok=True)
        shutil.copy2(main_src, main_dst)
        if getattr(sys, "frozen", False):
            shutil.copy2(self_source, uninst_dst)
        else:
            # 开发态：生成一个极小的卸载器 .cmd 占位（也能跑）
            with open(os.path.join(target_dir, SETUP_FN.replace(".exe", ".cmd")),
                      "w", encoding="utf-8") as f:
                f.write("@echo off\r\nchcp 65001 >nul\r\n"
                        f"python \"{self_source}\" --do-uninstall %*\r\npause\r\n")
        s(f"复制程序 → {target_dir}")

        # [2] 注册表
        actual_uninst = uninst_dst if getattr(sys, "frozen", False) else \
                        os.path.join(target_dir, SETUP_FN.replace(".exe", ".cmd"))
        write_registry(target_dir, main_dst, actual_uninst)
        s("写卸载注册表（设置 → 应用可见）")

        # [3] 开始菜单
        os.makedirs(start_dir, exist_ok=True)
        r1 = make_link(os.path.join(start_dir, f"{APP_CN}.lnk"),
                       main_dst, target_dir, f"{main_dst},0",
                       f"{APP_CN} v{VER}", window_style=1)
        r2 = make_link(os.path.join(start_dir, f"卸载 {APP_CN}.lnk"),
                       actual_uninst, target_dir, "shell32.dll,31",
                       f"卸载 {APP_CN}", window_style=1)
        s(f"创建开始菜单 ({'✓✓' if r1 and r2 else '部分失败'})")

        # [4] 桌面
        r3 = make_link(os.path.join(desktop, f"{APP_CN}.lnk"),
                       main_dst, target_dir, f"{main_dst},0",
                       f"{APP_CN} v{VER}", window_style=1)
        s(f"创建桌面快捷 ({'✓' if r3 else '失败'})")

        # [5] 验证
        checks = [
            ("主程序",        os.path.isfile(main_dst)),
            ("开始菜单-启动", os.path.isfile(os.path.join(start_dir, f"{APP_CN}.lnk"))),
            ("开始菜单-卸载", os.path.isfile(os.path.join(start_dir, f"卸载 {APP_CN}.lnk"))),
            ("桌面快捷",      os.path.isfile(os.path.join(desktop, f"{APP_CN}.lnk"))),
            ("卸载注册表",    registry_exists()),
        ]
        passed = sum(1 for _, v in checks if v)
        s(f"验证：{passed}/{len(checks)} 通过")

        ok = passed == len(checks)
        body = (
            f"{'✓ 安装完成' if ok else f'⚠ 安装结束（{passed}/{len(checks)} 项通过）'}\n\n"
            f"  · 桌面、开始菜单已生成『{APP_CN}』图标\n"
            f"  · 设置 → 应用 → 安装的应用  中可见『{APP_CN} v{VER}』\n"
            f"  · 卸载入口：设置中一键卸载，或开始菜单『卸载 {APP_CN}』\n\n"
            + "\n".join(f"    {'✓' if v else '✗'} {k}" for k, v in checks)
        )
        if silent:
            print(body)
        else:
            msgbox(body, APP_CN, MB_OK | (MB_ICONINFO if ok else MB_ICONWARN))
        return 0 if ok else 3
    except Exception as e:
        tb = traceback.format_exc()
        sys.stderr.write("INSTALL ERROR: %s\n%s\n" % (e, tb))
        if not silent:
            msgbox(f"安装过程中出现错误：\n\n{e}",
                   f"{APP_CN} 安装", MB_OK | MB_ICONERR)
        return 2


# ---------------- 卸载侧 ----------------
def read_reg_safe(name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINST_REG, 0, winreg.KEY_READ) as k:
            v, _ = winreg.QueryValueEx(k, name)
            return v
    except Exception:
        return None


def do_uninstall(silent: bool = False) -> int:
    target   = read_reg_safe("InstallLocation") or \
               os.path.join(os.environ.get("LOCALAPPDATA", os.getcwd()), "Programs", APP_EN)
    start    = os.path.join(os.environ.get("APPDATA", os.getcwd()),
                            "Microsoft", "Windows", "Start Menu", "Programs", APP_EN)
    desk_lnk = os.path.join(os.environ.get("USERPROFILE", os.getcwd()), "Desktop", f"{APP_CN}.lnk")
    data     = os.path.join(os.environ.get("APPDATA", os.getcwd()), APP_EN)

    summary = (
        f"{APP_CN}  卸载确认\n\n"
        f"  安装目录：{target}\n"
        f"  开始菜单：{start}\n"
        f"  桌面快捷：{desk_lnk}\n"
        f"  用户数据：{data}\n\n"
        f"点击『是』开始卸载。\n（随后会询问是否保留用户轨迹/识别规则）"
    )
    if not silent and msgbox(summary, f"{APP_CN} 卸载",
                             MB_YESNO | MB_ICONQUESTION) != IDYES:
        return 0

    step = [0]
    def s(x): step[0] += 1; print(f"[{step[0]}/4] {x}", flush=True)

    try:
        # [1] 关进程
        try:
            subprocess.run(["taskkill", "/F", "/IM", EXE_MAIN, "/T"],
                           capture_output=True, timeout=15)
            time.sleep(1)
        except Exception:
            pass
        s(f"关闭进程 {EXE_MAIN}")

        # [2] 删快捷方式
        if os.path.isdir(start):
            shutil.rmtree(start, ignore_errors=True)
        if os.path.isfile(desk_lnk):
            try: os.remove(desk_lnk)
            except OSError: pass
        s("删除开始菜单 + 桌面快捷方式")

        # [3] 删注册表 + 选择用户数据
        try:
            winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, UNINST_REG,
                               winreg.KEY_WOW64_64KEY)
        except FileNotFoundError:
            pass
        except OSError as e:
            sys.stderr.write("删除注册表失败: %s\n" % e)

        # 选择是否删数据
        if not silent:
            keep = (msgbox(f"是否保留用户配置？\n\n"
                           f"  保留 → 之后重装 {APP_CN}，轨迹/识别规则仍然在\n"
                           f"  不保留 → 永久删除以下目录：\n    {data}\n\n"
                           f"『是』= 保留（推荐）\n『否』= 删除数据",
                           f"{APP_CN} 卸载",
                           MB_YESNO | MB_ICONQUESTION) == IDYES)
        else:
            keep = True
        if keep:
            s("已保留用户数据目录")
        else:
            if os.path.isdir(data):
                shutil.rmtree(data, ignore_errors=True)
            s("已删除用户数据目录")

        # [4] 删安装目录（自删：先把自己挪到 %TEMP% 运行；简单处理：让批处理在 1.5 秒后异步删）
        if os.path.isdir(target):
            tmp_bat = os.path.join(os.environ.get("TEMP", os.getcwd()),
                                   f"_md_{APP_EN}_rm_{int(time.time()*1000)}.cmd")
            with open(tmp_bat, "w", encoding="utf-8") as f:
                f.write("@echo off\r\n"
                        "ping 127.0.0.1 -n 3 >nul\r\n"
                        f"rmdir /s /q \"{target}\"\r\n"
                        f'del /f /q "%0"\r\n')
            try:
                subprocess.Popen([tmp_bat], shell=True,
                                 close_fds=True,
                                 stdin=None, stdout=None, stderr=None)
            except Exception:
                shutil.rmtree(target, ignore_errors=True)
        s(f"删除安装目录 → {target}")

        body = (f"✓ 卸载完成\n\n"
                f"  · 程序、快捷方式、卸载注册表已移除\n"
                f"  · 用户数据：{'已保留' if keep else '已删除'}\n")
        if silent:
            print(body)
        else:
            msgbox(body, APP_CN, MB_OK | MB_ICONINFO)
        return 0
    except Exception as e:
        tb = traceback.format_exc()
        sys.stderr.write("UNINSTALL ERROR: %s\n%s\n" % (e, tb))
        if not silent:
            msgbox(f"卸载过程中出现错误：\n\n{e}", f"{APP_CN} 卸载", MB_OK | MB_ICONERR)
        return 2


# ---------------- 入口 ----------------
def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--do-uninstall", action="store_true")
    ap.add_argument("--silent",       action="store_true")
    ap.add_argument("--exe",          default=None)
    try:
        args, _ = ap.parse_known_args()
    except Exception:
        args = argparse.Namespace(do_uninstall=False, silent=False, exe=None)

    # 额外兼容：如果本 exe 文件名本身就包含 "Uninstall" / "卸载" 字样 → 卸载模式
    name = os.path.basename(sys.executable if getattr(sys, "frozen", False) else __file__)
    if "uninstall" in name.lower() or "卸载" in name:
        args.do_uninstall = True

    if args.do_uninstall:
        return do_uninstall(silent=args.silent)
    return do_install(silent=args.silent)


if __name__ == "__main__":
    sys.exit(main())
