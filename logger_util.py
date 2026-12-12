"""日志工具模块：统一配置日志输出，支持控制台 + 文件按天轮转 + 崩溃日志。

用法：
    from logger_util import get_logger, setup_logging, install_crash_handler
    setup_logging(log_dir)
    log = get_logger(__name__)
    log.info("...")
    install_crash_handler()  # 捕获未处理异常写入 crash.log
"""
import logging
import os
import sys
import traceback
from logging.handlers import TimedRotatingFileHandler

_LOG_DIR = None
_LOGGERS = {}


def setup_logging(log_dir, level=logging.INFO):
    """初始化日志系统。log_dir 为日志目录（会自动创建）。"""
    global _LOG_DIR
    try:
        os.makedirs(log_dir, exist_ok=True)
    except Exception:
        log_dir = os.getcwd()
    _LOG_DIR = log_dir

    root = logging.getLogger()
    root.setLevel(level)

    # 避免重复添加 handler（重复调用 setup_logging 时）
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # 控制台
    try:
        ch = logging.StreamHandler(sys.stdout)
        ch.setLevel(level)
        ch.setFormatter(fmt)
        root.addHandler(ch)
    except Exception:
        pass

    # 文件按天轮转，保留 7 天
    try:
        log_file = os.path.join(log_dir, "mousedrawer.log")
        fh = TimedRotatingFileHandler(
            log_file, when="midnight", interval=1, backupCount=7,
            encoding="utf-8",
        )
        fh.setLevel(level)
        fh.setFormatter(fmt)
        root.addHandler(fh)
    except Exception:
        pass


def get_logger(name):
    """获取命名 logger。"""
    if name not in _LOGGERS:
        _LOGGERS[name] = logging.getLogger(name)
    return _LOGGERS[name]


def install_crash_handler():
    """安装全局异常钩子，未捕获异常写入 crash.log。"""
    def _hook(exc_type, exc_value, exc_tb):
        tb = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            if _LOG_DIR:
                crash_file = os.path.join(_LOG_DIR, "crash.log")
                with open(crash_file, "a", encoding="utf-8") as f:
                    f.write("=" * 60 + "\n")
                    f.write(tb)
                    f.write("\n")
        except Exception:
            pass
        # 同时输出到 stderr
        sys.stderr.write(tb)

    sys.excepthook = _hook
