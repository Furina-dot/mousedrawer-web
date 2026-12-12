"""应用数据目录与文件路径常量。
供 main.py 与各 Mixin 共用，避免循环导入。
"""
import os
import sys

APP_DIR_NAME = "MouseDrawer"  # %APPDATA% 下的英文目录名（避免中文编码困扰）


def _get_app_base_dir() -> str:
    """返回存放 trajectories.json / auto_rule.json / USER_TEMPLATES.npy 的数据目录。

    选择策略（首次写权限校验，稳定优先）：
      1) 源码运行（非 frozen）：脚本同级（方便调试）
      2) portable.txt 存在（exe_dir 或 cwd）：exe_dir 同级 → 便携免安装
      3) %APPDATA%\MouseDrawer 能创建且能写 → 安装版数据目录
      4) exe_dir 能写 → 降级为便携模式（即使没有 portable.txt 标记）
      5) %TEMP%\MouseDrawer → 兜底（U 盘只读/Program Files 只读等极端场景）
    """
    frozen = getattr(sys, "frozen", False) or hasattr(sys, "_MEIPASS")
    if frozen:
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    else:
        exe_dir = os.path.dirname(os.path.abspath(__file__))

    def _can_write(d: str) -> bool:
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, f"._wprobe_{os.getpid()}.tmp")
            with open(probe, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(probe)
            return True
        except (OSError, PermissionError):
            return False

    if not frozen:
        return exe_dir

    portable_mark = "portable.txt"
    if os.path.isfile(os.path.join(exe_dir, portable_mark)) or \
       os.path.isfile(os.path.join(os.getcwd(), portable_mark)):
        if _can_write(exe_dir):
            return exe_dir

    appdata = os.environ.get("APPDATA")
    if appdata:
        d = os.path.join(appdata, APP_DIR_NAME)
        if _can_write(d):
            return d

    if _can_write(exe_dir):
        return exe_dir

    fallback = os.path.join(os.environ.get("TEMP", os.getcwd()), APP_DIR_NAME)
    try:
        os.makedirs(fallback, exist_ok=True)
    except Exception:
        fallback = os.getcwd()
    return fallback


DATA_DIR = _get_app_base_dir()
TRAJ_FILE = os.path.join(DATA_DIR, "trajectories.json")
AUTO_FILE = os.path.join(DATA_DIR, "auto_rule.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
LOG_DIR = os.path.join(DATA_DIR, "logs")
