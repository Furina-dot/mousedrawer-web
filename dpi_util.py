"""
Windows DPI 缩放转换工具：
- 全局不设 DPI 感知，避免 Tk 布局比例被二次放大
- 所有需要屏幕像素精确坐标的地方（选区→截图），用下面函数统一转换

坐标系定义：
  logical  = Tk "96DPI 虚拟像素"（默认状态下 win32 给出）
  physical = 显示器真实像素 = logical × 显示器 DPI / 96
截图（PIL.ImageGrab / mss）默认总是用 physical 像素。
"""

import ctypes

import logger_util
log = logger_util.get_logger("dpi_util")


def get_scale_factor(hwnd=None):
    """返回当前主监视器或指定窗口句柄的 DPI 缩放比例（如 1.25 表示 125%）。"""
    # 先确保 DPI 感知已开，否则 shcore 返回的仍然是 96，scale 恒为 1.0。
    try:
        import mouse_controller as _mc
        _mc.ensure_dpi_aware()
    except Exception:
        log.debug("ignored error", exc_info=True)
    try:
        # 优先 per-monitor DPI（Win8.1+ 的 shcore）
        shcore = ctypes.windll.shcore
        if hwnd is not None:
            # GetDpiForWindow (Win10+)
            try:
                dpi = ctypes.windll.user32.GetDpiForWindow(int(hwnd))
                if dpi > 0:
                    return dpi / 96.0
            except Exception:
                log.debug("ignored error", exc_info=True)
            try:
                mon = ctypes.windll.user32.MonitorFromWindow(
                    int(hwnd), 2)  # MONITOR_DEFAULTTONEAREST
                dpi_x = ctypes.c_uint()
                dpi_y = ctypes.c_uint()
                hr = shcore.GetDpiForMonitor(
                    mon, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
                if hr == 0 and dpi_x.value > 0:
                    return dpi_x.value / 96.0
            except Exception:
                log.debug("ignored error", exc_info=True)
        # 回退：系统整体 DPI（注册表 / GetDeviceCaps）
        try:
            user32 = ctypes.windll.user32
            hdc = user32.GetDC(0)
            try:
                gdi32 = ctypes.windll.gdi32
                LOGPIXELSX = 88
                dpi = gdi32.GetDeviceCaps(hdc, LOGPIXELSX)
                if dpi > 0:
                    return dpi / 96.0
            finally:
                user32.ReleaseDC(0, hdc)
        except Exception:
            log.debug("ignored error", exc_info=True)
    except Exception:
        log.debug("ignored error", exc_info=True)
    return 1.0


def logical_to_physical(x=None, y=None, hwnd=None, scale=None):
    """Tk 逻辑像素 → 屏幕物理像素。
    用法：
      px, py = logical_to_physical(x, y)
      (L,T,R,B) = logical_to_physical((L,T,R,B))  # 单参数四元组
    """
    if scale is None:
        scale = get_scale_factor(hwnd)
    # 单参数打包版本：tuple/list of 4
    if isinstance(x, (tuple, list)) and len(x) == 4 and y is None:
        L, T, R, B = x
        return (int(round(L * scale)), int(round(T * scale)),
                int(round(R * scale)), int(round(B * scale)))
    if x is None and y is None:
        return scale
    px = None if x is None else int(round(x * scale))
    py = None if y is None else int(round(y * scale))
    if x is None:
        return py
    if y is None:
        return px
    return px, py


def physical_to_logical(x=None, y=None, hwnd=None, scale=None):
    """屏幕物理像素 → Tk 逻辑像素。"""
    if scale is None:
        scale = get_scale_factor(hwnd)
    if isinstance(x, (tuple, list)) and len(x) == 4 and y is None:
        L, T, R, B = x
        return (int(round(L / scale)), int(round(T / scale)),
                int(round(R / scale)), int(round(B / scale)))
    if x is None and y is None:
        return scale
    px = None if x is None else int(round(x / scale))
    py = None if y is None else int(round(y / scale))
    if x is None:
        return py
    if y is None:
        return px
    return px, py


if __name__ == "__main__":
    print("DPI scale factor =", get_scale_factor())
