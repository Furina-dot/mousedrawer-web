"""痕迹覆盖层：在屏幕上叠加一个透明、置顶、点击穿透的窗口，
用于在鼠标绘制路径的位置留下可视化痕迹（彩色轨迹线 + 起点/终点标记）。

工作线程通过 add_point() 投递坐标到队列，主线程定时消费并绘制到 Canvas，
避免 tkinter 跨线程调用的问题。
"""
import ctypes
import queue
import tkinter as tk

import logger_util
log = logger_util.get_logger("overlay")

user32 = ctypes.windll.user32

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
GA_ROOT = 2

# 64 位 Python 用 SetWindowLongPtrW，32 位回退到 SetWindowLongW
if hasattr(user32, "SetWindowLongPtrW"):
    _SetWindowLong = user32.SetWindowLongPtrW
    _GetWindowLong = user32.GetWindowLongPtrW
else:
    _SetWindowLong = user32.SetWindowLongW
    _GetWindowLong = user32.GetWindowLongW

START_COLOR = "#00E676"
END_COLOR = "#FF3D00"
POINT_COLOR = "#FFD600"
PROGRESS_BG = "#20242E"
PROGRESS_FG = "#FFFFFF"

# 覆盖层消费速度有限（15ms 轮询），极速绘制时队列会无限积压，设上限丢弃旧点
_MAX_QUEUE = 5000


class TraceOverlay:
    """透明置顶 + 点击穿透的全屏覆盖层，沿路径留下痕迹。"""

    def __init__(self, width, height, color="#FF00FF",
                 line_width=3, mark_points=True):
        self.width = width
        self.height = height
        self.color = color
        self.line_width = max(1, int(line_width))
        self.mark_points = mark_points
        self.last_point = None
        self._q = queue.Queue()
        self._running = True
        self._progress_ids = []

        # 背景色用 magenta，配合 -transparentcolor 让背景完全透明，
        # 绘制的彩色线条保持原色显示在屏幕上（线条避免用纯洋红）
        self._bg_key = "#FF00FF"
        # 若用户轨迹色恰好是背景色，换成另一个鲜亮色作背景键
        if color.upper() == self._bg_key:
            self._bg_key = "#00FF00"

        self.top = tk.Toplevel()
        self.top.overrideredirect(True)
        self.top.geometry(f"{width}x{height}+0+0")
        self.top.attributes("-topmost", True)
        self.top.attributes("-transparentcolor", self._bg_key)
        self.canvas = tk.Canvas(self.top, width=width, height=height,
                                bg=self._bg_key,
                                highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.top.update_idletasks()
        self._make_click_through()

        self._poll()

    def _make_click_through(self):
        """设置覆盖窗口点击穿透，鼠标点击直达下层窗口。
        -transparentcolor 已让背景透明；WS_EX_TRANSPARENT 保证点击穿透。"""
        hwnd = user32.GetAncestor(self.top.winfo_id(), GA_ROOT)
        ex = _GetWindowLong(hwnd, GWL_EXSTYLE)
        ex |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW
        _SetWindowLong(hwnd, GWL_EXSTYLE, ex)

    def add_point(self, x, y):
        """工作线程安全调用：把坐标塞进队列，由主线程消费绘制。"""
        # 积压保护：消费跟不上时丢点保内存，痕迹略变稀疏但不会卡死
        if self._q.qsize() >= _MAX_QUEUE:
            return
        self._q.put((x, y))

    def new_segment(self):
        """开始一条新轨迹：断开与上一条的连线，避免画出"跳跃连线"。
        下一个点会重新画起点标记。"""
        self.last_point = None

    def finish(self):
        """在当前轨迹末点画终点标记（橙红方环），与起点绿环区分。"""
        if self.last_point is None:
            return
        x, y = self.last_point
        r = 8
        self.canvas.create_rectangle(x - r, y - r, x + r, y + r,
                                     outline=END_COLOR, width=3)

    def set_progress(self, text):
        """左上角显示进度徽标（深色底白字小条）。重复调用会刷新内容。"""
        if not self._running:
            return
        try:
            for cid in self._progress_ids:
                self.canvas.delete(cid)
            self._progress_ids = []
            if not text:
                return
            # 估算文字宽度：ASCII ~6.5px，CJK ~11px，加内边距
            w = 16
            for ch in text:
                w += 11 if ord(ch) > 0x2E80 else 6.5
            h = 22
            self._progress_ids.append(self.canvas.create_rectangle(
                10, 10, 10 + int(w), 10 + h,
                fill=PROGRESS_BG, outline=""))
            self._progress_ids.append(self.canvas.create_text(
                10 + int(w) / 2, 10 + h / 2, text=text,
                fill=PROGRESS_FG, anchor="center",
                font=("Microsoft YaHei", 10, "bold")))
        except Exception:
            log.debug("progress badge failed", exc_info=True)

    def clear_progress(self):
        self.set_progress("")

    def _poll(self):
        """主线程定时消费队列中的点，绘制到 Canvas。"""
        if not self._running:
            return
        try:
            while True:
                item = self._q.get_nowait()
                self._draw_point(item[0], item[1])
        except queue.Empty:
            pass
        self.top.after(15, self._poll)

    def _draw_point(self, x, y):
        xi, yi = int(x), int(y)
        if self.last_point is None:
            r = 9
            self.canvas.create_oval(xi - r, yi - r, xi + r, yi + r,
                                    outline=START_COLOR, width=3)
        else:
            lx, ly = self.last_point
            if (lx - xi) ** 2 + (ly - yi) ** 2 > 0:
                self.canvas.create_line(lx, ly, xi, yi,
                                        fill=self.color, width=self.line_width)
            if self.mark_points:
                self.canvas.create_oval(xi - 2, yi - 2, xi + 2, yi + 2,
                                        fill=POINT_COLOR, outline=POINT_COLOR)
        self.last_point = (xi, yi)

    def close(self):
        self._running = False
        # 强制清空画布并销毁窗口，确保覆盖层从屏幕消失
        try:
            self.canvas.delete("all")
        except Exception:
            log.debug("ignored error", exc_info=True)
        try:
            self.top.destroy()
        except Exception:
            log.debug("ignored error", exc_info=True)
        try:
            self.top.update()
        except Exception:
            log.debug("ignored error", exc_info=True)


# ---- 区域高亮覆盖层 ----
REGION_COLOR_A = "#00E5FF"   # A 区：青色
REGION_COLOR_B = "#FF9100"   # B 区：橙色
REGION_COLORS = {
    "A": REGION_COLOR_A, "B": REGION_COLOR_B,
}


class RegionHighlightOverlay:
    """全屏透明、置顶、点击穿透的覆盖层，用于在屏幕上高亮显示 OCR 识别区域框。

    支持同时显示 A / B 两个区域，用不同颜色区分。可随时 update_rects() 刷新位置。
    """

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self._bg_key = "#FF00FF"
        self._rect_ids = {}   # tag -> canvas id
        self._label_ids = {}  # tag -> canvas id

        self.top = tk.Toplevel()
        self.top.overrideredirect(True)
        self.top.geometry(f"{width}x{height}+0+0")
        self.top.attributes("-topmost", True)
        self.top.attributes("-transparentcolor", self._bg_key)
        self.canvas = tk.Canvas(self.top, width=width, height=height,
                                bg=self._bg_key, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.top.update_idletasks()
        self._make_click_through()

    def _make_click_through(self):
        try:
            hwnd = user32.GetAncestor(self.top.winfo_id(), GA_ROOT)
            ex = _GetWindowLong(hwnd, GWL_EXSTYLE)
            ex |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW
            _SetWindowLong(hwnd, GWL_EXSTYLE, ex)
        except Exception:
            log.debug("ignored error", exc_info=True)

    def update_rects(self, rects):
        """rects: dict {tag: (L,T,R,B,color)}  坐标为物理屏幕坐标。"""
        if rects is None:
            rects = {}
        # 删除已移除的
        for tag in list(self._rect_ids.keys()):
            if tag not in rects:
                try:
                    self.canvas.delete(self._rect_ids[tag])
                except Exception:
                    log.debug("ignored error", exc_info=True)
                try:
                    self.canvas.delete(self._label_ids.get(tag))
                except Exception:
                    log.debug("ignored error", exc_info=True)
                self._rect_ids.pop(tag, None)
                self._label_ids.pop(tag, None)
        # 绘制/更新
        # 注意：本覆盖层会被 BitBlt 截屏捕获，若画在 ROI 内部会污染 OCR 输入，
        # 因此边框向外偏移、标签放到 ROI 上方（贴边时改放下方），保证不侵入 ROI。
        m = 4
        for tag, info in rects.items():
            L, T, R, B, color = info
            L = max(0, min(self.width - 1, int(L)))
            R = max(0, min(self.width - 1, int(R)))
            T = max(0, min(self.height - 1, int(T)))
            B = max(0, min(self.height - 1, int(B)))
            if R - L < 2 or B - T < 2:
                continue
            dL = max(0, L - m)
            dT = max(0, T - m)
            dR = min(self.width - 1, R + m)
            dB = min(self.height - 1, B + m)
            if tag in self._rect_ids:
                try:
                    self.canvas.coords(self._rect_ids[tag], dL, dT, dR, dB)
                    self.canvas.itemconfig(self._rect_ids[tag], outline=color)
                except Exception:
                    log.debug("ignored error", exc_info=True)
            else:
                self._rect_ids[tag] = self.canvas.create_rectangle(
                    dL, dT, dR, dB, outline=color, width=2)
            # 标签放在框外：优先框上方，顶部空间不足则放框下方
            label = str(tag)
            if dT >= 18:
                lx, ly, anchor = dL, dT - 2, "sw"
            else:
                lx, ly, anchor = dL, dB + 2, "nw"
            if tag in self._label_ids:
                try:
                    self.canvas.coords(self._label_ids[tag], lx, ly)
                    self.canvas.itemconfig(self._label_ids[tag], fill=color)
                except Exception:
                    log.debug("ignored error", exc_info=True)
            else:
                self._label_ids[tag] = self.canvas.create_text(
                    lx, ly, text=label, fill=color, anchor=anchor,
                    font=("Microsoft YaHei", 12, "bold"))

    def close(self):
        try:
            self.canvas.delete("all")
        except Exception:
            log.debug("ignored error", exc_info=True)
        try:
            self.top.destroy()
        except Exception:
            log.debug("ignored error", exc_info=True)
        try:
            self.top.update()
        except Exception:
            log.debug("ignored error", exc_info=True)
