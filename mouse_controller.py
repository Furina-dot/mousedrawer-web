"""鼠标控制模块：通过 Windows API 控制鼠标移动、点击与按键检测。

重要：
本模块一加载就尝试声明 PER-MONITOR DPI AWARE（System Aware 兜底）。
如果进程未声明 DPI 感知，125%/150% 缩放下：
  GetCursorPos/SetCursorPos/mouse_event/GetSystemMetrics 全都会用"96DPI 逻辑像素"，
但我们录制下来的坐标往往是物理像素（甚至 screen_ocr 在截图时才声明，造成录制和
绘制坐标域不一致）→ 录制的物理像素去驱动 SetCursorPos 逻辑像素，坐标超界，鼠标
直接飞到右下角→表现为"完全没画"。
尽早声明 DPI 感知，让所有 API 始终用"物理像素"一个坐标系，保证录制和绘制闭环。
"""
import ctypes
import ctypes.wintypes
import math
import random
import threading
import time

import logger_util
log = logger_util.get_logger("mouse_controller")

user32 = ctypes.windll.user32

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
# 轨迹绘制每 N 个相对移动事件强制 sleep 1ms，防止游戏消息队列溢出导致丢帧（断线）。
MAX_MOVE_BATCH = 32
VK_ESCAPE = 0x1B
VK_F8 = 0x77
VK_F9 = 0x78
VK_F10 = 0x79

RECORD_STOP_VK = {"F8": VK_F8, "F9": VK_F9, "F10": VK_F10, "Esc": VK_ESCAPE}

# 跟踪上一次 SetCursorPos 的位置，避免重复调用。
# 使用 threading.local 使每个线程有独立缓存，避免录制/绘制线程间竞态。
_pos_cache = threading.local()


def _get_last_pos():
    return getattr(_pos_cache, "last", (None, None))


def _set_last_pos(x, y):
    _pos_cache.last = (x, y)

# --- 模块级 DPI 感知：尽早声明，保证所有 win32 鼠标 API 始终按物理像素工作 ---
_DPI_APPLIED = False


def ensure_dpi_aware():
    """声明进程 DPI 感知。可重复调用，第二次起直接返回。
    返回 True 表示调用成功（哪怕是之前就成功调用过）。"""
    global _DPI_APPLIED
    if _DPI_APPLIED:
        return True
    ok = False
    try:
        try:
            # Win10+：per-monitor v2
            ctypes.windll.shcore.SetProcessDpiAwarenessContext(-4)
            ok = True
        except Exception:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)  # system aware
                ok = True
            except Exception:
                try:
                    user32.SetProcessDPIAware()
                    ok = True
                except Exception:
                    log.debug("ignored error", exc_info=True)
    except Exception:
        log.debug("ignored error", exc_info=True)
    # 关键：只有真正声明成功才标记，失败时保持 False 以便后续重试
    if ok:
        _DPI_APPLIED = True
    return ok


# 立即声明（import 时就做一次）。对已完成布局的 Tk 窗口，此调用不会触发控件尺寸重新计算。
ensure_dpi_aware()


def get_cursor_pos():
    """返回当前鼠标位置 (x, y)。"""
    point = ctypes.wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def set_cursor_pos(x, y):
    """移动鼠标到指定屏幕坐标。若与上次位置相同则跳过，减少 API 开销。"""
    ix, iy = int(x), int(y)
    if _get_last_pos() == (ix, iy):
        return
    user32.SetCursorPos(ix, iy)
    _set_last_pos(ix, iy)


def mouse_down():
    """按下鼠标左键。"""
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)


def mouse_up():
    """释放鼠标左键。"""
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def get_screen_size():
    """返回屏幕分辨率 (width, height)。"""
    SM_CXSCREEN = 0
    SM_CYSCREEN = 1
    return user32.GetSystemMetrics(SM_CXSCREEN), user32.GetSystemMetrics(SM_CYSCREEN)


def is_key_down(vk_code):
    """检测某虚拟键当前是否正按着（全局，无需窗口焦点）。
    用于"等待按键释放"等需要持续状态的场景。"""
    state = user32.GetAsyncKeyState(vk_code)
    return (state & 0x8000) != 0


def was_key_pressed(vk_code):
    """检测自上次调用以来该键是否被按下过（边沿触发，捕获快速点击）。
    高位=当前按着，低位=曾被按下；两者任一为真即返回 True。
    全局生效，无需窗口焦点。比 is_key_down 更可靠地捕获短按。"""
    state = user32.GetAsyncKeyState(vk_code)
    return (state & 0x8001) != 0


def consume_key_state(vk_code):
    """清空该键的"曾被按下"标志，避免开始监听前的历史误报。
    低位标志一次调用可能无法完全清空，故轮询调用多次直到稳定。"""
    for _ in range(10):
        state = user32.GetAsyncKeyState(vk_code)
        # 高位为0（已释放）且低位为0（无待处理按键事件）即清空完成
        if (state & 0x8001) == 0:
            return
        time.sleep(0.005)


def is_escape_pressed():
    """检测 Esc 当前是否正按着（状态检测，兼容旧调用）。"""
    return is_key_down(VK_ESCAPE)


def was_escape_pressed():
    """检测自上次调用以来 Esc 是否被按下过（边沿触发）。"""
    return was_key_pressed(VK_ESCAPE)


def wait_for_key_press(vk_code, total_seconds, step=0.02, stop_flag=None, escape=False):
    """等待 total_seconds，期间以 step 为粒度轮询按键事件。
    若在等待期间检测到按键被按下（边沿触发），返回 True；
    否则返回 False。stop_flag 置位也立即返回 False。
    escape=True 时同时监听 Esc 键，Esc 被按下也当作"被按下"返回 True（当作中断）。"""
    elapsed = 0.0
    while elapsed < total_seconds:
        if stop_flag is not None and stop_flag.is_set():
            return False
        if was_key_pressed(vk_code):
            return True
        if escape and was_escape_pressed():
            if stop_flag is not None:
                stop_flag.set()
            return True
        time.sleep(step)
        elapsed += step
    return False


def move_along_segment(x1, y1, x2, y2, step_interval, step_size,
                       stop_flag=None, on_step=None, humanize=False):
    """
    在两点之间插值移动鼠标（相对移动，派发 WM_MOUSEMOVE / raw 输入）。
    - 用 mouse_event(MOUSEEVENTF_MOVE, dx, dy) 相对移动，而非 SetCursorPos 绝对跳：
      每个 delta 都会被游戏接收，大步长也能保证轨迹连续（SetCursorPos 只派发被合并的
      WM_MOUSEMOVE，步长一大中间点被合并丢失 → 轨迹断裂）。
    - 两点间距 < step_size：单步相对移动到目标，不插值。
    - 否则按 step_size 细分，每步 sleep step_interval；极速模式(step_interval=0)下
      每 MAX_MOVE_BATCH 步强制 sleep 1ms，防止消息队列溢出丢帧。
    - humanize=True 时启用拟人化：微小随机抖动 + 加减速曲线 + 随机微延迟。
    - 基准点 (x1,y1) 由 draw_path 已用 SetCursorPos 定位，此处只发相对增量。
    """
    dx = x2 - x1
    dy = y2 - y1
    dist = math.hypot(dx, dy)
    last_x = int(round(x1))
    last_y = int(round(y1))
    batch = 0

    # 动态 batch：极速模式（step_interval=0）放大 batch 减少 sleep 次数；
    # 快速模式缩小 batch 提升跟手度
    if step_interval <= 0:
        cur_batch = MAX_MOVE_BATCH * 2
    elif step_interval < 0.001:
        cur_batch = MAX_MOVE_BATCH
    else:
        cur_batch = max(8, MAX_MOVE_BATCH // 2)

    def _emit(tx, ty):
        nonlocal last_x, last_y, batch
        itx = int(round(tx))
        ity = int(round(ty))
        ddx = itx - last_x
        ddy = ity - last_y
        if ddx or ddy:
            user32.mouse_event(MOUSEEVENTF_MOVE, ddx, ddy, 0, 0)
        if on_step:
            on_step(itx, ity)
        last_x = itx
        last_y = ity
        batch += 1
        # 同步更新线程级缓存，避免下一次 set_cursor_pos 因缓存陈旧而跳过必要的定位
        _set_last_pos(itx, ity)

    # 小于步长：单步相对移动到目标
    if dist <= step_size:
        _emit(x2, y2)
        return
    steps = int(dist / step_size)
    if steps < 1:
        steps = 1

    for i in range(1, steps + 1):
        if stop_flag is not None and stop_flag.is_set():
            return
        # 线性插值 + 拟人化抖动
        t = i / steps
        cx = x1 + dx * t
        cy = y1 + dy * t
        if humanize:
            # 微小随机抖动（±1 像素），不影响轨迹整体形状
            cx += random.uniform(-1.0, 1.0)
            cy += random.uniform(-1.0, 1.0)
        _emit(cx, cy)
        if batch >= cur_batch:
            time.sleep(0.001)
            batch = 0
        elif step_interval > 0:
            # 拟人化：加减速曲线 + 随机微延迟
            if humanize:
                # 正弦缓动：中间快、两头慢
                ease = 0.5 - 0.5 * math.cos(math.pi * t)
                actual_interval = step_interval * (0.6 + 0.8 * ease)
                actual_interval *= random.uniform(0.85, 1.15)
                time.sleep(max(0.0005, actual_interval))
            else:
                time.sleep(step_interval)
    # 终点对齐（补最后一步，多数情况 delta 为 0）
    _emit(x2, y2)


SMOOTH_LEVELS = {1: 8, 2: 16, 3: 24, 4: 32}  # 平滑等级 -> 每段采样数


def smooth_path(points, subdivisions=16):
    """用 Catmull-Rom 样条把折线轨迹平滑成曲线。

    points:       [(x, y), ...] 原始轨迹点（至少 2 个）
    subdivisions: 每个原始线段插入的采样数（越大越平滑，点也越多）
    返回新点列；首末点与原始完全一致（保证起终点落点精确），
    点数 = (len(points) - 1) * subdivisions + 1。
    点少于 3 个时无从平滑，原样返回副本。
    """
    pts = [(float(p[0]), float(p[1])) for p in points]
    n = len(pts)
    if n < 3 or subdivisions < 1:
        return pts

    out = [pts[0]]
    for i in range(n - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]       # 端点处夹紧复制
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[i + 2] if i + 2 < n else p2
        for s in range(1, subdivisions + 1):
            t = s / subdivisions
            t2, t3 = t * t, t * t * t
            # Catmull-Rom 均匀参数化（t=0 -> p1, t=1 -> p2）
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t
                       + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                       + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t
                       + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                       + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    return out


def draw_path(points, step_interval=0.002, step_size=5, stop_flag=None, on_step=None,
              humanize=False, smooth=False, smooth_level=2):
    """
    沿给定路径绘制：移动到起点 -> 按下左键 -> 沿路径移动 -> 释放。

    points:        [(x, y), ...] 屏幕坐标点列表
    step_interval: 每次微移间隔秒数（越小越快）
    step_size:     每次微移像素距离（越大步数越少、越快，但线条越不平滑）
    stop_flag:     threading.Event，置位时立即停止
    on_step:       可选回调 on_step(x, y)，鼠标每次移动到一个位置时调用
    humanize:      True 时启用拟人化绘制（抖动+加减速+随机延迟），防检测
    smooth:        True 时先用 Catmull-Rom 样条平滑轨迹再绘制（首末点不变）
    smooth_level:  平滑强度 1~4，对应每段采样 8/16/24/32（越大越平滑越慢）
    返回: True 表示正常完成，False 表示中途停止
    """
    if not points:
        return False
    if stop_flag is not None and stop_flag.is_set():
        return False

    if smooth and len(points) >= 3:
        points = smooth_path(points, SMOOTH_LEVELS.get(int(smooth_level), 16))

    sx, sy = points[0]
    set_cursor_pos(sx, sy)
    if on_step:
        on_step(sx, sy)
    mouse_down()

    for i in range(1, len(points)):
        if stop_flag is not None and stop_flag.is_set():
            break
        prev = points[i - 1]
        cur = points[i]
        move_along_segment(prev[0], prev[1], cur[0], cur[1],
                           step_interval, step_size, stop_flag, on_step, humanize)

    mouse_up()
    return not (stop_flag is not None and stop_flag.is_set())
