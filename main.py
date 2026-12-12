"""
鼠标路线绘制器 - GUI 主程序
功能：
  1. 自定义坐标点路线（每行 x,y）
  2. 录制鼠标轨迹并回放绘制
  3. 存储多个轨迹，按指定次序依次绘制，可设间隔
  4. 可调速度 / 倒计时
  5. 录制时在该位置留下痕迹
  6. Esc 全局热键或停止按钮中断绘制
  7. 炸鱼自动识别：截屏读两个数字比较大小 → if/else 分别执行对应轨迹
运行：py main.py
"""
import json
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import mouse_controller as mc
import region_picker
import screen_ocr
from dpi_util import logical_to_physical, physical_to_logical
from app_paths import DATA_DIR, TRAJ_FILE, AUTO_FILE, SETTINGS_FILE, LOG_DIR
import logger_util

# 初始化日志 + 崩溃捕获
logger_util.setup_logging(LOG_DIR)
logger_util.install_crash_handler()
log = logger_util.get_logger("main")

import tkinter.font as tkfont

FONT = "Microsoft YaHei"
FONT_BOLD = (FONT, 10, "bold")
FONT_TITLE = (FONT, 17, "bold")
FONT_SUBTITLE = (FONT, 9)
FONT_SECTION = (FONT, 11, "bold")
FONT_BODY = (FONT, 9)
FONT_SMALL = (FONT, 8)
FONT_MONO = ("Consolas", 10)
FONT_MONO_BOLD = ("Consolas", 10, "bold")
FONT_BTN = (FONT, 11, "bold")
FONT_BTN_SM = (FONT, 9)

# 现代浅色设计系统
C_BG = "#EEF1F8"
C_CARD = "#FFFFFF"
C_CARD_BORDER = "#E4E8F2"
C_ACCENT = "#4F7CF6"
C_ACCENT_DK = "#3A63D8"
C_ACCENT_SOFT = "#EAF0FF"
C_SUCCESS = "#22C55E"
C_SUCCESS_DK = "#16A34A"
C_DANGER = "#EF4444"
C_DANGER_DK = "#DC2626"
C_WARN = "#F59E0B"
C_WARN_DK = "#D97706"
C_TEXT = "#1F2430"
C_TEXT_SEC = "#5B6472"
C_TEXT_HINT = "#9AA3B2"
C_TEXT_INV = "#FFFFFF"
C_INPUT_BG = "#F4F6FB"
C_INPUT_BORDER = "#D8DEEA"
C_HOVER = "#EDF1FA"
C_DIVIDER = "#EAEEF5"

R_CARD = 14
R_BTN = 10

# 图标尺寸
ICON = 16
ICON_GAP = 7

# ---------------- 主题（浅色 / 暗色） ----------------
# 切换时由 apply_theme 重赋值下面的 C_* 全局常量，再重建界面即可换肤。
_THEMES = {
    "light": dict(
        C_BG="#EEF1F8", C_CARD="#FFFFFF", C_CARD_BORDER="#E4E8F2",
        C_ACCENT="#4F7CF6", C_ACCENT_DK="#3A63D8", C_ACCENT_SOFT="#EAF0FF",
        C_SUCCESS="#22C55E", C_SUCCESS_DK="#16A34A",
        C_DANGER="#EF4444", C_DANGER_DK="#DC2626",
        C_WARN="#F59E0B", C_WARN_DK="#D97706",
        C_TEXT="#1F2430", C_TEXT_SEC="#5B6472", C_TEXT_HINT="#7B8494",
        C_TEXT_INV="#FFFFFF", C_INPUT_BG="#F4F6FB", C_INPUT_BORDER="#D8DEEA",
        C_HOVER="#EDF1FA", C_DIVIDER="#EAEEF5", C_SHADOW="#DCE1EE",
        HDR_A="#5B86F7", HDR_B="#3A63D8",
    ),
    "dark": dict(
        C_BG="#161922", C_CARD="#21262F", C_CARD_BORDER="#2E343F",
        C_ACCENT="#5B86F7", C_ACCENT_DK="#3A63D8", C_ACCENT_SOFT="#27314F",
        C_SUCCESS="#22C55E", C_SUCCESS_DK="#16A34A",
        C_DANGER="#F0584F", C_DANGER_DK="#C0392B",
        C_WARN="#F5A623", C_WARN_DK="#C77F12",
        C_TEXT="#E6E9EF", C_TEXT_SEC="#9AA3B2", C_TEXT_HINT="#8089A0",
        C_TEXT_INV="#FFFFFF", C_INPUT_BG="#2A303B", C_INPUT_BORDER="#3A4150",
        C_HOVER="#2C323D", C_DIVIDER="#2E343F", C_SHADOW="#0C0E13",
        HDR_A="#33407A", HDR_B="#1B2238",
    ),
}
C_SHADOW = "#DCE1EE"      # 卡片阴影色，apply_theme 会覆盖
HDR_A, HDR_B = "#5B86F7", "#3A63D8"
THEME_NAME = "light"


def apply_theme(name):
    """重赋值所有颜色全局常量，使其反映目标主题。"""
    t = _THEMES[name]
    g = globals()
    for k, v in t.items():
        g[k] = v
    global THEME_NAME
    THEME_NAME = name


def _rgb(hexc):
    h = hexc.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _clamp(v):
    return max(0, min(255, int(v)))


def _mix(a, b, t):
    return _clamp(a + (b - a) * t)


def _shade(hexc, f):
    h = hexc.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return "#%02x%02x%02x" % (_clamp(r * f), _clamp(g * f), _clamp(b * f))


def _lighten(hexc, amt):
    h = hexc.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r = _clamp(r + (255 - r) * amt)
    g = _clamp(g + (255 - g) * amt)
    b = _clamp(b + (255 - b) * amt)
    return "#%02x%02x%02x" % (r, g, b)


def _safe_bg(w):
    try:
        v = w.cget("bg")
        if v:
            return v
    except Exception:
        pass
    return C_BG


def _draw_icon(c, name, x, y, col):
    """在 16×16 框（左上角 x,y）内绘制矢量图标，图元统一打 mb 标签便于重绘。"""
    S = "mb"
    P = dict(fill=col, width=1.6, tags=S)          # 线条
    F = dict(fill=col, outline="", tags=S)          # 填充形状
    O = dict(outline=col, width=1.5, tags=S)        # 描边形状
    if name == "crosshair":
        c.create_oval(x + 3, y + 3, x + 13, y + 13, **O)
        for a, b in [((8, 0), (8, 4)), ((8, 12), (8, 16)),
                     ((0, 8), (4, 8)), ((12, 8), (16, 8))]:
            c.create_line(x + a[0], y + a[1], x + b[0], y + b[1], **P)
    elif name == "scan":
        for cx, cy in [(2, 2), (14, 2), (2, 14), (14, 14)]:
            if cx == 2:
                c.create_line(x + cx, y + cy, x + cx + 4, y + cy, **P)
                c.create_line(x + cx, y + cy, x + cx, y + cy + 4, **P)
            else:
                c.create_line(x + cx, y + cy, x + cx - 4, y + cy, **P)
                c.create_line(x + cx, y + cy, x + cx, y + cy - 4, **P)
    elif name == "record":
        c.create_oval(x + 3, y + 3, x + 13, y + 13, **F)
    elif name == "stop":
        c.create_rectangle(x + 4, y + 4, x + 12, y + 12, **F)
    elif name == "play":
        c.create_polygon(x + 4, y + 3, x + 4, y + 13, x + 13, y + 8, **F)
    elif name == "save":
        c.create_rectangle(x + 2, y + 3, x + 14, y + 13, **O)
        c.create_rectangle(x + 5, y + 1, x + 11, y + 5, **F)
    elif name == "trash":
        c.create_line(x + 4, y + 4, x + 12, y + 4, **P)
        c.create_line(x + 8, y + 2, x + 8, y + 4, **P)
        c.create_rectangle(x + 5, y + 5, x + 11, y + 13, **O)
        c.create_line(x + 7, y + 7, x + 7, y + 11, **P)
        c.create_line(x + 9, y + 7, x + 9, y + 11, **P)
    elif name == "clear":
        c.create_line(x + 4, y + 4, x + 12, y + 12, **P)
        c.create_line(x + 12, y + 4, x + 4, y + 12, **P)
    elif name == "up":
        c.create_line(x + 8, y + 13, x + 8, y + 4, **P)
        c.create_polygon(x + 8, y + 3, x + 4, y + 8, x + 12, y + 8, **F)
    elif name == "down":
        c.create_line(x + 8, y + 3, x + 8, y + 12, **P)
        c.create_polygon(x + 8, y + 13, x + 4, y + 8, x + 12, y + 8, **F)
    elif name == "load":
        c.create_line(x + 8, y + 2, x + 8, y + 9, **P)
        c.create_polygon(x + 8, y + 10, x + 4, y + 5, x + 12, y + 5, **F)
        c.create_line(x + 3, y + 12, x + 13, y + 12, **P)
        c.create_line(x + 3, y + 14, x + 13, y + 14, **P)
    elif name == "bolt":
        c.create_polygon(x + 9, y + 2, x + 4, y + 9, x + 8, y + 9, x + 6, y + 14,
                         x + 12, y + 6, x + 8, y + 6, **F)


def _round_rect(c, x, y, w, h, r, fill):
    r = min(r, w / 2.0, h / 2.0)
    kw = dict(outline="", width=0, fill=fill, tags=("mb",))
    c.create_arc(x, y, x + 2 * r, y + 2 * r, start=90, extent=90,
                 style="pieslice", **kw)
    c.create_arc(x + w - 2 * r, y, x + w, y + 2 * r, start=0, extent=90,
                 style="pieslice", **kw)
    c.create_arc(x + w - 2 * r, y + h - 2 * r, x + w, y + h, start=270, extent=90,
                 style="pieslice", **kw)
    c.create_arc(x, y + h - 2 * r, x + 2 * r, y + h, start=180, extent=90,
                 style="pieslice", **kw)
    c.create_rectangle(x + r, y, x + w - r, y + h, **kw)
    c.create_rectangle(x, y + r, x + w, y + h - r, **kw)


class RoundedCard(tk.Frame):
    """卡片容器：白底 + 1px 描边 + 柔和阴影。内容放在 .body 中。"""

    def __init__(self, parent, radius=R_CARD, bg=None, border=None,
                 shadow=True):
        if bg is None:
            bg = C_CARD
        if border is None:
            border = C_CARD_BORDER
        pbg = _safe_bg(parent)
        super().__init__(parent, bg=pbg, bd=0, highlightthickness=0)
        if shadow:
            sh = tk.Frame(self, bg=C_SHADOW, bd=0)
            sh.place(x=1, y=3, relwidth=1, relheight=1)
        self.body = tk.Frame(self, bg=bg, bd=0, highlightbackground=border,
                             highlightthickness=1)
        self.body.pack(fill="both", expand=True)
        if shadow:
            sh.lower()


class ModernButton(tk.Frame):
    """圆角按钮：悬浮 / 按压有反馈，兼容 .config(text/bg/fg/state/command)。"""

    def __init__(self, parent, text="", bg=C_ACCENT, fg=C_TEXT_INV, command=None,
                 font=FONT_BTN_SM, state="normal", radius=R_BTN, padx=18, height=36,
                 icon=None, icon_col=None, **kwargs):
        pbg = _safe_bg(parent)
        super().__init__(parent, bg=pbg, bd=0, highlightthickness=0)
        self._bg = bg
        self._fg = fg
        self._text = text
        self._cmd = kwargs.get("cmd", command)
        self._radius = radius
        self._state = state
        self._icon = icon
        self._icon_col = icon_col or fg
        self._press = None
        self._hover = None
        f = tkfont.Font(font=font)
        tw = (f.measure(text) if text else 0)
        iw = ICON + (ICON_GAP if (icon and text) else 0) if icon else 0
        total = iw + tw + 2 * padx
        hh = max(height, f.metrics("linespace") + 16)
        self.canvas = tk.Canvas(self, width=total, height=hh, bg=pbg, bd=0,
                                highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self._txt = self.canvas.create_text(0, 0, text=text, fill=fg, font=font,
                                            anchor="center")
        self.bind("<Configure>", self._redraw)
        for w in (self, self.canvas):
            w.bind("<Enter>", self._enter)
            w.bind("<Leave>", self._leave)
            w.bind("<Button-1>", self._down)
            w.bind("<ButtonRelease-1>", self._up)

    def _redraw(self, e=None):
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 2 or h < 2:
            return
        if self._state == "disabled":
            col = C_HOVER
            icol = C_TEXT_HINT
        elif self._press:
            col = self._press
            icol = self._icon_col
        elif self._hover:
            col = self._hover
            icol = self._icon_col
        else:
            col = self._bg
            icol = self._icon_col
        self.canvas.delete("mb")
        _round_rect(self.canvas, 1, 1, w - 2, h - 2, self._radius, col)
        # 文字与图标整体居中
        f = self.canvas.itemcget(self._txt, "font")
        _ = f
        tw = self.canvas.bbox(self._txt)
        tw_w = (tw[2] - tw[0]) if tw else 0
        iw = ICON + (ICON_GAP if (self._icon and self._text) else 0) \
            if self._icon else 0
        content = iw + tw_w
        start = (w - content) / 2.0
        if self._icon:
            _draw_icon(self.canvas, self._icon, start, (h - ICON) / 2.0, icol)
            tx = start + iw + tw_w / 2.0
        else:
            tx = w / 2.0
        self.canvas.coords(self._txt, tx, h / 2)
        self.canvas.tag_raise(self._txt)

    def _enter(self, e=None):
        if self._state == "disabled":
            return
        self._hover = _shade(self._bg, 0.93)
        self._redraw()

    def _leave(self, e=None):
        self._hover = None
        self._press = None
        self._redraw()

    def _down(self, e=None):
        if self._state == "disabled":
            return
        self._press = _shade(self._bg, 0.82)
        self._redraw()

    def _up(self, e=None):
        if self._state == "disabled":
            return
        was = self._press
        self._press = None
        self._redraw()
        if was is not None and self._cmd:
            self._cmd()

    def config(self, **kw):
        known = {"text", "fg", "bg", "state", "command"}
        for k in known:
            if k not in kw:
                continue
            v = kw[k]
            if k == "text":
                self._text = v
                self.canvas.itemconfig(self._txt, text=v)
            elif k == "fg":
                self._fg = v
                self.canvas.itemconfig(self._txt, fill=v)
            elif k == "bg":
                self._bg = v
                self._hover = None
                self._press = None
                self._redraw()
            elif k == "state":
                self._state = v
                self._redraw()
            elif k == "command":
                self._cmd = v
        rest = {k: v for k, v in kw.items() if k not in known}
        if rest:
            try:
                super().config(**rest)
            except Exception:
                pass

    def cget(self, key):
        d = {"text": self._text, "bg": self._bg, "fg": self._fg, "state": self._state}
        if key in d:
            return d[key]
        try:
            return super().cget(key)
        except Exception:
            return None


class Toggle(tk.Frame):
    """开关切换控件。"""

    def __init__(self, parent, variable=None, text="", command=None,
                 on_color=None, label_fg=None, font=FONT_BODY, state="normal"):
        if on_color is None:
            on_color = C_ACCENT
        if label_fg is None:
            label_fg = C_TEXT
        pbg = _safe_bg(parent)
        super().__init__(parent, bg=pbg, bd=0, highlightthickness=0)
        if variable is None:
            variable = tk.BooleanVar()
        self._var = variable
        self._cmd = command
        self._on = on_color
        self._state = state
        self.canvas = tk.Canvas(self, width=44, height=24, bg=pbg, bd=0,
                                highlightthickness=0)
        self.canvas.pack(side="left")
        self._widgets = [self, self.canvas]
        if text:
            lbl = tk.Label(self, text=text, bg=pbg, fg=label_fg, font=font)
            lbl.pack(side="left", padx=(8, 0))
            self._widgets.append(lbl)
        self._draw()
        self._var.trace_add("write", lambda *a: self._draw())
        for w in self._widgets:
            w.bind("<Button-1>", self._toggle)

    def _draw(self):
        self.canvas.delete("all")
        on = bool(self._var.get())
        col = self._on if on else "#C9D0DE"
        _round_rect(self.canvas, 1, 1, 42, 22, 11, col)
        kx = 24 if on else 5
        self.canvas.create_oval(kx, 4, kx + 16, 20, fill="#FFFFFF", outline="")

    def _toggle(self, e=None):
        if self._state == "disabled":
            return
        self._var.set(not self._var.get())
        if self._cmd:
            self._cmd()


class Segmented(tk.Frame):
    """分段选择器。"""

    def __init__(self, parent, variable, options, font=FONT_BODY, bg=None,
                 active=None, fg=None, active_fg=None):
        if bg is None:
            bg = C_INPUT_BG
        if active is None:
            active = C_ACCENT
        if fg is None:
            fg = C_TEXT_SEC
        if active_fg is None:
            active_fg = C_TEXT_INV
        pbg = _safe_bg(parent)
        super().__init__(parent, bg=pbg, bd=0, highlightthickness=0)
        self._var = variable
        self._bg = bg
        self._fg = fg
        self._active = active
        self._active_fg = active_fg
        self._btns = []
        for label, val in options:
            b = tk.Label(self, text=label, font=font, bg=bg, fg=fg, padx=12,
                         pady=4, cursor="hand2")
            b.pack(side="left", padx=2)
            b.bind("<Button-1>", lambda e, v=val: self._set(v))
            self._btns.append((b, val))
        self._draw()
        self._var.trace_add("write", lambda *a: self._draw())

    def _set(self, v):
        self._var.set(v)

    def _draw(self):
        cur = str(self._var.get())
        for b, val in self._btns:
            if str(val) == cur:
                b.config(bg=self._active, fg=self._active_fg)
            else:
                b.config(bg=self._bg, fg=self._fg)

class Tooltip:
    """轻量 Tooltip：悬停约 0.45s 后在控件下方弹出圆角提示气泡。"""

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tw = None
        self._after = None
        widget.bind("<Enter>", self._schedule)
        widget.bind("<Leave>", self._hide)
        widget.bind("<ButtonPress>", self._hide)

    def _schedule(self, e=None):
        self._after = self.widget.after(450, self._show)

    def _show(self):
        self._after = None
        if self.tw or not self.text:
            return
        try:
            x = self.widget.winfo_rootx()
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except Exception:
            return
        tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry("+%d+%d" % (x, y))
        tw.config(bg=C_TEXT)
        pad = 8
        lbl = tk.Label(tw, text=self.text, bg=C_TEXT, fg=C_TEXT_INV,
                       font=FONT_SMALL, justify="left", padx=pad, pady=pad)
        lbl.pack()
        tw.update_idletasks()
        # 限制在屏幕内
        sw = tw.winfo_screenwidth()
        if x + tw.winfo_width() > sw:
            tw.wm_geometry("+%d+%d" % (sw - tw.winfo_width() - 8, y))
        self.tw = tw

    def _hide(self, e=None):
        if self._after:
            try:
                self.widget.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        if self.tw:
            try:
                self.tw.destroy()
            except Exception:
                pass
            self.tw = None


APP_NAME = "鼠标路线绘制器"
APP_VERSION = "2.0.1"
APP_DIR_NAME = "MouseDrawer"

screen_ocr.set_user_templates_path(os.path.join(DATA_DIR, "USER_TEMPLATES.npy"))

from auto_mixin import AutoMixin
from draw_mixin import DrawMixin


class MouseDrawerApp(AutoMixin, DrawMixin):
    # recording 用 threading.Event 驱动，保证主线程与录制线程间读写安全
    @property
    def recording(self):
        return self.recording_event.is_set()

    @recording.setter
    def recording(self, value):
        if value:
            self.recording_event.set()
        else:
            self.recording_event.clear()

    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_NAME}  v{APP_VERSION}")
        self.root.geometry("1120x960")
        self.root.minsize(760, 640)
        self.root.resizable(True, True)

        self.stop_flag = threading.Event()
        self.draw_thread = None
        self.recording_event = threading.Event()
        self.record_thread = None
        self.recorded_points = []
        self.trajectories = []
        self.overlay = None
        self.region_overlay = None

        self.speed_var = tk.DoubleVar(value=1.0)
        self.step_size_var = tk.IntVar(value=10)
        self.countdown_var = tk.IntVar(value=5)
        self.traj_interval_var = tk.DoubleVar(value=0.5)
        self.record_interval_var = tk.IntVar(value=30)
        self.record_countdown_var = tk.IntVar(value=3)
        self.record_stop_key_var = tk.StringVar(value="F8")
        self.trace_var = tk.BooleanVar(value=True)
        self.trace_color_var = tk.StringVar(value="#00FFFF")
        self.loop_var = tk.BooleanVar(value=False)
        self.humanize_var = tk.BooleanVar(value=False)
        self.smooth_var = tk.BooleanVar(value=False)
        self.smooth_level_var = tk.IntVar(value=2)
        self.order_var = tk.StringVar(value="顺序")
        self.trace_width_var = tk.IntVar(value=3)
        self.trace_mark_var = tk.BooleanVar(value=True)
        self.name_var = tk.StringVar(value="轨迹1")
        self.status_var = tk.StringVar(value="就绪。填入坐标、录制或保存轨迹后点击「开始绘制」")
        self.countdown_display_var = tk.StringVar(value="")

        # 炸鱼自动识别
        self.roi_a = None
        self.roi_b = None
        self.roi_a_var = tk.StringVar(value="")
        self.roi_b_var = tk.StringVar(value="")
        self.auto_cmp_var = tk.StringVar(value="A > B")
        self.auto_inv_var = tk.StringVar(value="auto")
        self.auto_interval_var = tk.DoubleVar(value=0.1)
        self.mad_dog_var = tk.BooleanVar(value=False)
        self.auto_jump_detect_var = tk.BooleanVar(value=True)
        self.auto_max_draw_rate_var = tk.IntVar(value=3)
        self.auto_hide_digits_var = tk.BooleanVar(value=False)
        self.auto_target_var = tk.StringVar(value="全部轨迹")
        self.auto_else_var = tk.StringVar(value="不执行")
        self.auto_running = False
        self.auto_thread = None
        self.auto_stop_event = threading.Event()

        self._build_ui()
        self._load_trajectories()
        self._load_auto_rule()
        self._load_settings()
        # 若之前已保存过识别区域，启动时直接显示高亮框
        self._show_region_highlight()
        self.root.bind("<Escape>", self._on_escape)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------------- UI 辅助 ----------------
    def _card(self, parent, text=None, pad=14):
        """卡片容器。返回 (card, body)。"""
        card = RoundedCard(parent)
        if text:
            head = tk.Frame(card.body, bg=C_CARD)
            head.pack(fill="x", padx=pad, pady=(pad, 0))
            accent = tk.Frame(head, bg=C_ACCENT, width=4, height=16)
            accent.pack(side="left", padx=(0, 8))
            tk.Label(head, text=text, font=FONT_SECTION, bg=C_CARD,
                     fg=C_TEXT).pack(side="left")
            body = tk.Frame(card.body, bg=C_CARD)
            body.pack(fill="both", expand=True, padx=pad, pady=(10, pad))
            return card, body
        body = tk.Frame(card.body, bg=C_CARD)
        body.pack(fill="both", expand=True, padx=pad, pady=pad)
        return card, body

    def _field(self, parent, label, var, frm, to, width, inc=None):
        row = tk.Frame(parent, bg=C_CARD)
        row.pack(fill="x", padx=4, pady=4)
        tk.Label(row, text=label, font=FONT_SMALL, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left")
        kw = dict(from_=frm, to=to, textvariable=var, width=width, font=FONT_BODY)
        if inc is not None:
            kw["increment"] = inc
        ttk.Spinbox(row, **kw).pack(side="right")
        return row

    def _flat_btn(self, parent, text, bg, fg=C_TEXT_INV, cmd=None, font=FONT_BTN_SM,
                  width=None):
        return ModernButton(parent, text=text, bg=bg, fg=fg, command=cmd, font=font)

    def _tip(self, widget, text):
        """为控件挂 Tooltip（悬停提示）。"""
        if text:
            Tooltip(widget, text)
        return widget

    def _focusable(self, widget):
        """给 tk.Entry / tk.Text 加聚焦高亮环。"""
        widget.config(highlightbackground=C_INPUT_BORDER,
                      highlightcolor=C_ACCENT, highlightthickness=1)
        try:
            widget.bind("<FocusIn>", lambda e: widget.config(
                highlightbackground=C_ACCENT))
            widget.bind("<FocusOut>", lambda e: widget.config(
                highlightbackground=C_INPUT_BORDER))
        except Exception:
            pass
        return widget

    def _sub_header(self, parent, text):
        """卡片内的子分组标题 + 细分隔线。"""
        h = tk.Frame(parent, bg=C_CARD)
        h.pack(fill="x", padx=4, pady=(8, 4))
        tk.Label(h, text=text, font=FONT_BODY, fg=C_TEXT_SEC, bg=C_CARD).pack(
            side="left")
        line = tk.Frame(h, bg=C_DIVIDER, height=1)
        line.pack(side="left", fill="x", expand=True, padx=(8, 0))
        return h

    # ---------------- UI 构建 ----------------
    def _build_ui(self):
        self._setup_styles()
        self.root.config(bg=C_BG)
        self._build_header()

        # 可滚动主体：容纳全部配置卡片，窗口不随内容无限增高
        self._body_canvas = tk.Canvas(self.root, bg=C_BG, bd=0,
                                      highlightthickness=0)
        self._body_vsb = ttk.Scrollbar(self.root, orient="vertical",
                                       command=self._body_canvas.yview)
        self._body_canvas.configure(yscrollcommand=self._body_vsb.set)
        self._body_vsb.pack(side="right", fill="y")
        self._body_canvas.pack(side="top", fill="both", expand=True)
        self._body = tk.Frame(self._body_canvas, bg=C_BG)
        self._body_canvas.create_window(
            (0, 0), window=self._body, anchor="nw", tags="body_win")
        self._body.bind("<Configure>", lambda e: self._body_canvas.configure(
            scrollregion=self._body_canvas.bbox("all")))
        self._body_canvas.bind(
            "<MouseWheel>",
            lambda e: self._body_canvas.yview_scroll(
                int(-1 * (e.delta / 120)), "units"))

        self._build_top_params()
        self._build_trace_card()
        self._build_auto_panel()
        self._build_mid_section()
        tk.Label(self._body,
                 text="提示：录制 / 绘制中按「停止键」或 Esc 随时停止",
                 fg=C_TEXT_HINT, font=FONT_SMALL, bg=C_BG).pack(pady=(6, 2))

        self._bottom = tk.Frame(self.root, bg=C_BG)
        self._bottom.pack(side="bottom", fill="x")
        self._build_control_bar(self._bottom)
        self._build_status_bar(self._bottom)

        self._wrap_action_buttons()
        self._refresh_run_state()

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TSpinbox", fieldbackground=C_INPUT_BG, background=C_CARD,
                        bordercolor=C_INPUT_BORDER, borderwidth=1, relief="flat",
                        arrowcolor=C_TEXT_SEC, foreground=C_TEXT)
        style.configure("TCombobox", fieldbackground=C_INPUT_BG, background=C_CARD,
                        bordercolor=C_INPUT_BORDER, borderwidth=1, relief="flat",
                        foreground=C_TEXT, arrowcolor=C_TEXT_SEC)
        style.map("TCombobox", fieldbackground=[("readonly", C_INPUT_BG)])
        style.map("TSpinbox", fieldbackground=[("readonly", C_INPUT_BG)])
        style.configure("TScale", background=C_ACCENT, troughcolor="#E2E8F2",
                        bordercolor=C_INPUT_BORDER, lightcolor=C_ACCENT,
                        darkcolor=C_ACCENT_DK)
        style.configure("Vertical.TScrollbar", background=C_INPUT_BG,
                        bordercolor=C_INPUT_BORDER, arrowcolor=C_TEXT_SEC)

    def _build_header(self):
        header = tk.Frame(self.root, bg=HDR_B, height=60, bd=0)
        header.pack(fill="x")
        header.pack_propagate(False)
        cv = tk.Canvas(header, bg=HDR_B, bd=0, highlightthickness=0, height=60)
        cv.place(relx=0, rely=0, relwidth=1, relheight=1)
        ra, ga, ba = _rgb(HDR_A)
        rb, gb, bb = _rgb(HDR_B)
        for i in range(60):
            t = i / 59.0
            col = "#%02x%02x%02x" % (_mix(ra, rb, t), _mix(ga, gb, t),
                                     _mix(ba, bb, t))
            cv.create_line(0, i, 4000, i, fill=col)
        cv.create_rectangle(16, 14, 46, 44, fill="#FFFFFF", outline="", width=0)
        cv.create_rectangle(20, 18, 42, 40, fill=C_ACCENT, outline="")
        cv.create_text(31, 29, text="M", font=(FONT, 16, "bold"), fill="#FFFFFF",
                       anchor="center")
        tk.Label(header, text=APP_NAME, font=FONT_TITLE, bg=HDR_B,
                 fg=C_TEXT_INV).place(x=58, y=9)
        tk.Label(header, text="控制鼠标按指定路线移动并绘制", font=FONT_SMALL,
                 bg=HDR_B, fg="#DCE6FF").place(x=58, y=36)

        # 运行态胶囊（空闲 / 录制中 / 绘制中 / 自动识别中）
        pill = tk.Frame(header, bg="#FFFFFF")
        pill.place(relx=1.0, x=-430, y=18, width=150, height=24)
        self._pill_dot = tk.Canvas(pill, width=14, height=14, bg="#FFFFFF",
                                   bd=0, highlightthickness=0)
        self._pill_dot.pack(side="left", padx=(10, 4))
        self._pill_lbl = tk.Label(pill, text="空闲", bg="#FFFFFF", fg="#1F2430",
                                  font=FONT_SMALL)
        self._pill_lbl.pack(side="left")

        # 暗色 / 浅色切换
        self._theme_btn = ModernButton(
            header, "暗色" if THEME_NAME == "light" else "浅色",
            bg="#FFFFFF", fg=C_ACCENT_DK, font=FONT_SMALL,
            cmd=self._toggle_theme, height=24, padx=12)
        self._theme_btn.place(relx=1.0, x=-272, y=18)

        ver = tk.Frame(header, bg="#FFFFFF")
        ver.place(relx=1.0, x=-92, y=18, width=80, height=24)
        tk.Label(ver, text="v%s" % APP_VERSION, font=FONT_SMALL, bg="#FFFFFF",
                 fg=C_ACCENT_DK).pack(expand=True)

        self._set_pill("idle")

    def _build_top_params(self):
        top = tk.Frame(self._body, bg=C_BG)
        top.pack(fill="x", padx=14, pady=(12, 6))
        self._top_params_frame = top

        card_s, body_s = self._card(top, "绘制速度")
        card_c, body_c = self._card(top, "倒计时 / 步长 / 平滑")
        card_i, body_i = self._card(top, "轨迹间隔 / 顺序")
        self._top_cards = (card_s, card_c, card_i)

        s_style = ttk.Style()
        s_style.configure("Horizontal.TScale", background=C_ACCENT,
                          troughcolor=C_DIVIDER, bordercolor=C_INPUT_BORDER,
                          lightcolor=C_ACCENT, darkcolor=C_ACCENT_DK)
        row_sl = tk.Frame(body_s, bg=C_CARD)
        row_sl.pack(fill="x", padx=4, pady=(8, 2))
        ttk.Scale(row_sl, from_=0.1, to=15, variable=self.speed_var,
                  orient="horizontal", length=200, style="Horizontal.TScale").pack(
            side="left", fill="x", expand=True)
        self.speed_val_lbl = tk.Label(row_sl, text="1.0", font=FONT_BTN_SM,
                                      fg=C_ACCENT_DK, bg=C_CARD, width=5,
                                      anchor="e")
        self.speed_val_lbl.pack(side="right", padx=(6, 0))

        def _upd_speed(*a):
            try:
                self.speed_val_lbl.config(text="%.1f" % self.speed_var.get())
            except Exception:
                pass

        self.speed_var.trace_add("write", _upd_speed)
        _upd_speed()
        tk.Label(body_s, text="ms/步 · 越小越快（0.1 = 极速）", font=FONT_SMALL,
                 fg=C_TEXT_HINT, bg=C_CARD).pack(pady=(2, 6))
        presets = tk.Frame(body_s, bg=C_CARD)
        presets.pack(pady=(0, 6))
        for txt, val in [("极速", 0.1), ("快速", 0.5), ("平滑", 2.0)]:
            ModernButton(presets, txt, bg=C_HOVER, fg=C_TEXT,
                         cmd=lambda v=val: self.speed_var.set(v),
                         font=FONT_SMALL).pack(side="left", padx=4)

        self._field(body_c, "倒计时(秒)", self.countdown_var, 0, 30, 4)
        self._field(body_c, "步长(px)", self.step_size_var, 1, 80, 4)
        tk.Label(body_c, text="步长越大越快", font=FONT_SMALL, fg=C_TEXT_HINT,
                 bg=C_CARD).pack(pady=(2, 6))

        row_sm = tk.Frame(body_c, bg=C_CARD)
        row_sm.pack(fill="x", padx=4, pady=(0, 4))
        Toggle(row_sm, variable=self.smooth_var, text="轨迹平滑(曲线)",
               font=FONT_SMALL, label_fg=C_TEXT).pack(side="left")
        tk.Label(row_sm, text="强度", font=FONT_SMALL, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left", padx=(10, 2))
        ttk.Spinbox(row_sm, from_=1, to=4, textvariable=self.smooth_level_var,
                    width=3, font=FONT_BODY).pack(side="left")
        self._tip(row_sm, "平滑：用 Catmull-Rom 样条把折线轨迹变成曲线，起终点不变。"
                     "强度 1~4 越高越平滑、点越多、绘制越慢。疯狗模式下自动关闭。")

        self._field(body_i, "间隔(秒)", self.traj_interval_var, 0, 60, 5, 0.5)
        Toggle(body_i, variable=self.loop_var, text="循环绘制直到按停止键",
               font=FONT_SMALL, label_fg=C_TEXT).pack(anchor="w", padx=4, pady=(4, 2))
        row_od = tk.Frame(body_i, bg=C_CARD)
        row_od.pack(fill="x", padx=4, pady=(0, 4))
        tk.Label(row_od, text="顺序", font=FONT_SMALL, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left")
        ttk.Combobox(row_od, textvariable=self.order_var, width=6,
                     values=["顺序", "随机"], state="readonly").pack(
                         side="left", padx=6)
        self._tip(row_od, "多轨迹绘制次序：按列表顺序，或随机（循环时每轮重新随机）。")

        self._tip(card_s, "绘制速度：每步间隔毫秒，越小鼠标移动越快（0.1 ≈ 极速）。")
        self._tip(card_c, "倒计时：开始绘制前的倒数秒数；步长：每次移动的像素距离，"
                     "越大越快。")
        self._tip(card_i, "间隔：每条轨迹之间的等待秒数；勾选循环后不停轮询绘制，"
                     "直到按停止键。")

        # 窄屏弹性布局：宽度足够时三卡并排，过窄则每卡独占一行
        self._top_params_mode = None
        top.bind("<Configure>", self._relayout_top_params)
        self._relayout_top_params()

    def _relayout_top_params(self, e=None):
        try:
            w = self._top_params_frame.winfo_width() if e is None else e.width
        except Exception:
            w = 0
        mode = "row" if w >= 1000 else "col"
        if mode == self._top_params_mode:
            return
        self._top_params_mode = mode
        for c in self._top_cards:
            c.pack_forget()
        if mode == "row":
            for i, c in enumerate(self._top_cards):
                if i == 1:
                    c.pack(side="left", padx=8)
                else:
                    c.pack(side="left", fill="x", expand=True,
                           padx=((0, 8) if i == 0 else (8, 0)))
        else:
            for c in self._top_cards:
                c.pack(fill="x", pady=4)

    def _build_trace_card(self):
        card_t, body_t = self._card(self._body, "录制痕迹")
        card_t.pack(fill="x", padx=14, pady=6)
        row = tk.Frame(body_t, bg=C_CARD)
        row.pack(fill="x")
        Toggle(row, variable=self.trace_var, text="录制时留下轨迹痕迹",
               font=FONT_BODY, label_fg=C_TEXT).pack(side="left")
        tk.Label(row, text="颜色", font=FONT_SMALL, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left", padx=(16, 4))
        ttk.Combobox(row, textvariable=self.trace_color_var, width=10,
                     values=["#00FFFF", "#FFFF00", "#FF9800", "#FF66CC", "#FFFFFF"],
                     state="readonly").pack(side="left")
        ModernButton(row, "清除痕迹", bg=C_HOVER, fg=C_TEXT_SEC, icon="trash",
                     cmd=self._clear_trace, font=FONT_SMALL).pack(side="right")

        row2 = tk.Frame(body_t, bg=C_CARD)
        row2.pack(fill="x", pady=(6, 0))
        tk.Label(row2, text="线宽", font=FONT_SMALL, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left")
        ttk.Spinbox(row2, from_=1, to=10, textvariable=self.trace_width_var,
                    width=3, font=FONT_BODY).pack(side="left", padx=4)
        Toggle(row2, variable=self.trace_mark_var, text="标记采样点",
               font=FONT_SMALL, label_fg=C_TEXT).pack(side="left", padx=(16, 0))
        self._tip(row2, "痕迹设置同时作用于录制和「开始绘制」：绿环=起点，"
                       "橙红方环=终点，左上角小条显示绘制进度。")

    def _build_auto_panel(self):
        card_a, f = self._card(self._body, "炸鱼自动识别（比大小后执行轨迹）")
        card_a.pack(fill="x", padx=14, pady=6)

        # ---- 子分组：识别区域 ----
        self._sub_header(f, "识别区域")
        ra = tk.Frame(f, bg=C_CARD)
        ra.pack(fill="x", pady=2)
        tk.Label(ra, text="A 数字区", font=FONT_BODY, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left")
        ent_a = tk.Entry(ra, textvariable=self.roi_a_var, state="readonly",
                         bg=C_INPUT_BG, relief="flat", bd=1, font=FONT_BODY,
                         highlightbackground=C_INPUT_BORDER, highlightthickness=1)
        ent_a.pack(side="left", fill="x", expand=True, padx=6)
        ModernButton(ra, "选择A区", bg=C_ACCENT, icon="crosshair",
                     cmd=lambda: self._pick_roi("A"), font=FONT_SMALL).pack(
            side="left", padx=4)
        ModernButton(ra, "识别A", bg=C_HOVER, fg=C_TEXT_SEC, icon="scan",
                     cmd=lambda: self._test_roi("A"), font=FONT_SMALL).pack(
            side="left")
        self._tip(ra, "截图识别 A 区域内的数字（显示格式：起点→终点 宽×高）。"
                     "先「选择A区」框选，再「识别A」测试能否读对。")

        rb = tk.Frame(f, bg=C_CARD)
        rb.pack(fill="x", pady=2)
        tk.Label(rb, text="B 数字区", font=FONT_BODY, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left")
        ent_b = tk.Entry(rb, textvariable=self.roi_b_var, state="readonly",
                         bg=C_INPUT_BG, relief="flat", bd=1, font=FONT_BODY,
                         highlightbackground=C_INPUT_BORDER, highlightthickness=1)
        ent_b.pack(side="left", fill="x", expand=True, padx=6)
        ModernButton(rb, "选择B区", bg=C_ACCENT, icon="crosshair",
                     cmd=lambda: self._pick_roi("B"), font=FONT_SMALL).pack(
            side="left", padx=4)
        ModernButton(rb, "识别B", bg=C_HOVER, fg=C_TEXT_SEC, icon="scan",
                     cmd=lambda: self._test_roi("B"), font=FONT_SMALL).pack(
            side="left")
        self._tip(rb, "与 A 区同理，框选并测试 B 区域的数字识别。")

        # ---- 子分组：触发规则 ----
        self._sub_header(f, "触发规则")
        rc = tk.Frame(f, bg=C_CARD)
        rc.pack(fill="x", pady=2)
        tk.Label(rc, text="触发条件", font=FONT_BODY, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left")
        cmb_cmp = ttk.Combobox(rc, textvariable=self.auto_cmp_var, width=8,
                               values=["A > B", "A < B", "A = B", "A ≠ B",
                                       "A ≥ B", "A ≤ B"], state="readonly")
        cmb_cmp.pack(side="left", padx=6)
        tk.Label(rc, text="识别间隔(秒)", font=FONT_BODY, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left", padx=(10, 0))
        sp_int = ttk.Spinbox(rc, from_=0.1, to=10, increment=0.1,
                             textvariable=self.auto_interval_var, width=5)
        sp_int.pack(side="left", padx=6)
        tk.Label(rc, text="数字颜色", font=FONT_BODY, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left", padx=(10, 0))
        seg_inv = Segmented(rc, self.auto_inv_var,
                            [("亮字", "light"), ("暗字", "dark"),
                             ("自动", "auto")])
        seg_inv.pack(side="left", padx=6)
        self._tip(rc, "比较 A、B 两个数字，满足条件才执行命中轨迹。「识别间隔」"
                     "控制每隔多少秒重新识别一次；「数字颜色」指数字相对背景是亮"
                     "还是暗，选「自动」会自己判断。")

        # ---- 子分组：执行行为 ----
        self._sub_header(f, "执行行为")
        rd = tk.Frame(f, bg=C_CARD)
        rd.pack(fill="x", pady=2)
        tk.Label(rd, text="命中(if)", font=FONT_BODY, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left")
        self.auto_target_cb = ttk.Combobox(
            rd, textvariable=self.auto_target_var, width=16, values=["全部轨迹"],
            state="readonly")
        self.auto_target_cb.pack(side="left", padx=6)
        tk.Label(rd, text="否则(else)", font=FONT_BODY, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left", padx=(10, 0))
        self.auto_else_cb = ttk.Combobox(
            rd, textvariable=self.auto_else_var, width=16,
            values=["不执行", "全部轨迹"], state="readonly")
        self.auto_else_cb.pack(side="left", padx=6)
        self._tip(rd, "满足条件时执行「命中」里选中的轨迹；不满足时执行「否则」"
                     "里的选择。")

        re_ = tk.Frame(f, bg=C_CARD)
        re_.pack(fill="x", pady=4)
        self.auto_start_btn = ModernButton(
            re_, "开始自动识别", bg=C_WARN, icon="bolt", font=FONT_BTN_SM,
            cmd=self._toggle_auto)
        self.auto_start_btn.pack(side="left", padx=4)
        self.auto_sample_btn = ModernButton(
            re_, "采集数字模板", bg=C_SUCCESS, icon="scan", font=FONT_BTN_SM,
            cmd=self._sample_current_digits)
        self.auto_sample_btn.pack(side="left", padx=4)
        Toggle(re_, variable=self.humanize_var, text="拟人化(防检测)",
               on_color=C_DANGER, label_fg=C_DANGER, font=FONT_SMALL).pack(
            side="left", padx=(10, 0))
        Toggle(re_, variable=self.mad_dog_var, text="疯狗模式", on_color=C_DANGER,
               label_fg=C_DANGER, font=FONT_SMALL).pack(side="left", padx=6)
        Toggle(re_, variable=self.auto_jump_detect_var, text="跳题检测",
               on_color=C_ACCENT, label_fg=C_ACCENT_DK, font=FONT_SMALL).pack(
            side="left", padx=6)
        Toggle(re_, variable=self.auto_hide_digits_var, text="隐藏识别数字",
               on_color=C_TEXT_SEC, label_fg=C_TEXT_SEC, font=FONT_SMALL).pack(
            side="left", padx=6)
        self._tip(re_, "「拟人化」在移动中加随机抖动降低被检测风险；「疯狗模式」"
                     "极速连点请谨慎；「跳题检测」识别到题目变化时自动跳过；"
                     "「隐藏识别数字」不在屏幕上显示识别结果。")

        rf = tk.Frame(f, bg=C_CARD)
        rf.pack(fill="x", pady=2)
        tk.Label(rf, text="限速(条/秒)", font=FONT_SMALL, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left")
        sp_rate = ttk.Spinbox(rf, from_=1, to=10, increment=1,
                              textvariable=self.auto_max_draw_rate_var, width=4)
        sp_rate.pack(side="left", padx=6)
        self._tip(sp_rate, "每秒最多绘制多少条轨迹，避免触发过快。")
        self.auto_last_var = tk.StringVar(value="上次识别: —")
        tk.Label(rf, textvariable=self.auto_last_var, font=FONT_MONO_BOLD,
                 fg=C_ACCENT_DK, bg=C_CARD).pack(side="right", padx=6)
        tk.Label(f, text="命中后执行选中轨迹；按停止键 / Esc 停止；"
                       "采集模板可让识别用你屏幕的真字体", font=FONT_SMALL,
                 fg=C_TEXT_HINT, bg=C_CARD).pack(anchor="w", padx=4, pady=(4, 2))

    def _build_mid_section(self):
        mid = tk.Frame(self._body, bg=C_BG)
        mid.pack(fill="both", expand=True, padx=14, pady=6)
        self._build_coord_editor(mid)
        self._build_traj_list(mid)

    def _build_coord_editor(self, parent):
        card_e, body_e = self._card(parent, "坐标编辑 / 录制")
        card_e.pack(side="left", fill="both", expand=True, padx=(0, 8))
        self.points_text = tk.Text(
            body_e, height=8, font=FONT_MONO, bg=C_INPUT_BG, fg=C_TEXT, relief="flat",
            bd=0, highlightbackground=C_INPUT_BORDER, highlightthickness=1,
            insertbackground=C_TEXT, padx=8, pady=8)
        self.points_text.pack(fill="both", expand=True, padx=4, pady=(4, 4))
        self._focusable(self.points_text)
        self._tip(self.points_text, "每行一个坐标点，格式 x,y 或 x y；支持 # 开头注释。"
                  "可手动输入，也可「开始录制」实时采集。")

        rec_row = tk.Frame(body_e, bg=C_CARD)
        rec_row.pack(fill="x", padx=4, pady=4)
        tk.Label(rec_row, text="采样(ms)", font=FONT_SMALL, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left")
        ttk.Spinbox(rec_row, from_=10, to=500, textvariable=self.record_interval_var,
                    width=4).pack(side="left", padx=4)
        tk.Label(rec_row, text="倒计时(s)", font=FONT_SMALL, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left", padx=(10, 0))
        ttk.Spinbox(rec_row, from_=0, to=30, textvariable=self.record_countdown_var,
                    width=4).pack(side="left", padx=4)
        tk.Label(rec_row, text="停止键", font=FONT_SMALL, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left", padx=(10, 0))
        ttk.Combobox(rec_row, textvariable=self.record_stop_key_var, width=5,
                     values=["F8", "F9", "F10", "Esc"],
                     state="readonly").pack(side="left", padx=4)

        rec_btn_row = tk.Frame(body_e, bg=C_CARD)
        rec_btn_row.pack(fill="x", padx=4, pady=(0, 4))
        ModernButton(rec_btn_row, "清空", bg=C_HOVER, fg=C_TEXT_SEC, icon="clear",
                     cmd=self._clear_points, font=FONT_SMALL).pack(
            side="left", padx=2)
        self.rec_btn = ModernButton(
            rec_btn_row, "开始录制", bg=C_ACCENT, icon="record", font=FONT_BTN_SM,
            cmd=self._toggle_record)
        self.rec_btn.pack(side="right", padx=2)

        save_row = tk.Frame(body_e, bg=C_CARD)
        save_row.pack(fill="x", padx=4, pady=(0, 6))
        tk.Label(save_row, text="名称", font=FONT_SMALL, fg=C_TEXT_SEC,
                 bg=C_CARD).pack(side="left")
        name_entry = tk.Entry(save_row, textvariable=self.name_var, width=14,
                              font=FONT_BODY, bg=C_INPUT_BG, fg=C_TEXT, relief="flat",
                              bd=0, highlightbackground=C_INPUT_BORDER,
                              highlightthickness=1)
        name_entry.pack(side="left", padx=4)
        self._focusable(name_entry)
        ModernButton(save_row, "保存轨迹", bg=C_SUCCESS, icon="save",
                     cmd=self._save_trajectory, font=FONT_SMALL).pack(side="right")
        tk.Label(body_e, text="每行 x,y 或 x y；录制或填入后点「保存轨迹」",
                 font=FONT_SMALL, fg=C_TEXT_HINT, bg=C_CARD).pack(pady=(0, 4))

    def _build_traj_list(self, parent):
        card_l, body_l = self._card(parent, "已存储轨迹（顺序 = 绘制次序）")
        card_l.pack(side="left", fill="both", expand=True, padx=(8, 0))

        list_row = tk.Frame(body_l, bg=C_CARD)
        list_row.pack(fill="both", expand=True, padx=4, pady=(4, 4))
        self.traj_listbox = tk.Listbox(
            list_row, height=10, font=FONT_BODY, selectmode="single",
            bg=C_INPUT_BG, fg=C_TEXT, selectbackground=C_ACCENT,
            selectforeground=C_TEXT_INV, relief="flat", bd=0,
            highlightbackground=C_INPUT_BORDER, highlightthickness=1,
            activestyle="none")
        self.traj_listbox.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(list_row, command=self.traj_listbox.yview)
        sb.pack(side="right", fill="y")
        self.traj_listbox.config(yscrollcommand=sb.set)
        self.traj_listbox.bind("<Double-Button-1>",
                               lambda e: self._load_selected())

        btns = tk.Frame(body_l, bg=C_CARD)
        btns.pack(fill="x", padx=4, pady=4)
        ModernButton(btns, "↑ 上移", bg=C_HOVER, fg=C_TEXT_SEC, icon="up",
                     cmd=lambda: self._move(-1), font=FONT_SMALL).pack(
            side="left", padx=2, expand=True, fill="x")
        ModernButton(btns, "↓ 下移", bg=C_HOVER, fg=C_TEXT_SEC, icon="down",
                     cmd=lambda: self._move(1), font=FONT_SMALL).pack(
            side="left", padx=2, expand=True, fill="x")
        btns2 = tk.Frame(body_l, bg=C_CARD)
        btns2.pack(fill="x", padx=4, pady=(0, 4))
        ModernButton(btns2, "载入", bg=C_HOVER, fg=C_TEXT_SEC, icon="load",
                     cmd=self._load_selected, font=FONT_SMALL).pack(
            side="left", padx=2, expand=True, fill="x")
        ModernButton(btns2, "删除", bg=C_DANGER, icon="trash",
                     cmd=self._delete_selected, font=FONT_SMALL).pack(
            side="left", padx=2, expand=True, fill="x")
        ModernButton(btns2, "导出", bg=C_HOVER, fg=C_TEXT_SEC, icon="save",
                     cmd=self._export_trajectories, font=FONT_SMALL).pack(
            side="left", padx=2, expand=True, fill="x")
        ModernButton(btns2, "导入", bg=C_HOVER, fg=C_TEXT_SEC, icon="load",
                     cmd=self._import_trajectories, font=FONT_SMALL).pack(
            side="left", padx=2, expand=True, fill="x")
        tk.Label(body_l, text="双击列表项可载入到编辑区；导出/导入为 JSON 轨迹文件",
                 font=FONT_SMALL, fg=C_TEXT_HINT, bg=C_CARD).pack(pady=(0, 6))

    def _build_control_bar(self, parent=None):
        if parent is None:
            parent = self.root
        btns = tk.Frame(parent, bg=C_BG, height=64)
        btns.pack(fill="x", side="top", padx=14, pady=8)
        btns.pack_propagate(False)
        self.start_btn = ModernButton(btns, "开始绘制", bg=C_SUCCESS, icon="play",
                                     font=FONT_BTN, cmd=self._start_drawing)
        self.start_btn.pack(side="left", expand=True, fill="both", padx=(0, 6))
        self.stop_btn = ModernButton(btns, "停止", bg=C_HOVER, fg=C_TEXT_SEC,
                                    icon="stop", font=FONT_BTN, cmd=self._stop_drawing)
        self.stop_btn.pack(side="left", expand=True, fill="both", padx=(6, 6))
        self.stop_btn.config(state="disabled")
        self._tip(self.start_btn, "按顺序绘制全部已存储轨迹；若编辑区有坐标则优先绘制编辑区。")
        self._tip(self.stop_btn, "随时停止录制 / 绘制 / 自动识别（等同按停止键或 Esc）。")
        self.countdown_label = tk.Label(
            btns, textvariable=self.countdown_display_var, font=FONT_BTN, fg=C_WARN,
            bg=C_BG, width=6, anchor="center")
        self.countdown_label.pack(side="left", padx=(6, 0))

    def _build_status_bar(self, parent=None):
        if parent is None:
            parent = self.root
        data_dir_bar = tk.Frame(parent, height=30, bg=C_CARD)
        data_dir_bar.pack(fill="x", side="top")
        data_dir_bar.pack_propagate(False)
        if DATA_DIR.lower().startswith(
                (os.environ.get("APPDATA") or "__NO_APPDATA__").lower()):
            _mode_tag = "安装版"
            _tag_bg = C_ACCENT_DK
        elif DATA_DIR.lower().startswith(
                (os.environ.get("TEMP") or "__NO_TEMP__").lower()):
            _mode_tag = "临时"
            _tag_bg = C_DANGER
        else:
            _mode_tag = "便携版"
            _tag_bg = C_SUCCESS
        tag = tk.Frame(data_dir_bar, bg=_tag_bg, height=20)
        tag.pack(side="left", padx=10, pady=5)
        tk.Label(tag, text=" %s " % _mode_tag, bg=_tag_bg, fg=C_TEXT_INV,
                 font=FONT_SMALL).pack()
        tk.Label(data_dir_bar, text=DATA_DIR, anchor="w", bg=C_CARD, fg=C_TEXT_SEC,
                 font=FONT_SMALL).pack(side="left", fill="x", expand=True, padx=6)
        status_frame = tk.Frame(parent, height=30, bg=C_TEXT)
        status_frame.pack(fill="x", side="top")
        status_frame.pack_propagate(False)
        tk.Label(status_frame, textvariable=self.status_var, anchor="w",
                 font=FONT_BODY, bg=C_TEXT, fg=C_TEXT_INV, padx=10).pack(
            fill="both", expand=True)

    # ---------------- 录制 ----------------
    def _toggle_record(self):
        if not self.recording:
            self._start_record()
        else:
            self._stop_record()

    def _start_record(self):
        log.info("开始录制")
        self.recording = True
        self.recorded_points = []
        self.rec_btn.config(text="停止录制", bg=C_WARN)

        self._close_overlay()
        self.overlay = self._create_trace_overlay()

        self.record_thread = threading.Thread(target=self._record_worker, daemon=True)
        self.record_thread.start()

    def _record_worker(self):
        try:
            countdown = int(self.record_countdown_var.get())
        except Exception:
            countdown = 0
        try:
            key = str(self.record_stop_key_var.get())
        except Exception:
            key = "F8"
        try:
            interval = float(self.record_interval_var.get()) / 1000.0
        except Exception:
            interval = 0.02
        stop_vk = mc.RECORD_STOP_VK.get(key, mc.VK_F8)
        mc.consume_key_state(stop_vk)

        for i in range(countdown, 0, -1):
            if not self.recording:
                self._abort_record()
                return
            self._ui_after(0, lambda i=i: (
                self._set_status(f"录制倒计时：{i} 秒后开始，请移动鼠标到起点..."),
                self.countdown_display_var.set(f"REC {i}")))
            if mc.wait_for_key_press(stop_vk, 1.0, step=0.02):
                if self.recording:
                    self.recording = False
                self._abort_record()
                return
        self._ui_after(0, lambda: self.countdown_display_var.set(""))
        if not self.recording:
            self._abort_record()
            return

        mc.consume_key_state(stop_vk)
        on_step = self.overlay.add_point if self.overlay else None
        self._ui_after(0, lambda: self._set_status(
            f"录制中...移动鼠标，按 {key} 或点「停止录制」结束"))
        while self.recording and mc.is_key_down(stop_vk):
            time.sleep(0.02)
        last_rec = None
        while self.recording:
            try:
                x, y = mc.get_cursor_pos()
            except Exception:
                time.sleep(0.02)
                continue
            # 去重：鼠标没动就不录（静止 10 秒不会再塞进几百个重复点）
            if last_rec is None or abs(x - last_rec[0]) >= 1 or abs(y - last_rec[1]) >= 1:
                self.recorded_points.append((x, y))
                last_rec = (x, y)
                if on_step:
                    try:
                        on_step(x, y)
                    except Exception:
                        log.debug("ignored error", exc_info=True)
            if mc.wait_for_key_press(stop_vk, interval, step=0.02):
                self.recording = False
                break

        def fill():
            try:
                self.rec_btn.config(text="开始录制", bg=C_ACCENT)
            except Exception:
                log.debug("ignored error", exc_info=True)
            try:
                self.countdown_display_var.set("")
            except Exception:
                log.debug("ignored error", exc_info=True)
            try:
                self.points_text.delete("1.0", "end")
                for x, y in self.recorded_points:
                    self.points_text.insert("end", f"{x:.0f},{y:.0f}\n")
            except Exception:
                log.debug("ignored error", exc_info=True)
            self._close_overlay()
            self._set_status(
                f"已录制 {len(self.recorded_points)} 个点，可「保存轨迹」或「开始绘制」")
        self._ui_after(0, fill)

    def _abort_record(self):
        def update():
            try:
                self.rec_btn.config(text="开始录制", bg=C_ACCENT)
            except Exception:
                log.debug("ignored error", exc_info=True)
            try:
                self.countdown_display_var.set("")
            except Exception:
                log.debug("ignored error", exc_info=True)
            self._close_overlay()
            self._set_status("录制已取消")
        self._ui_after(0, update)

    def _stop_record(self):
        self.recording = False
        def update():
            try:
                self.rec_btn.config(text="开始录制", bg=C_ACCENT)
            except Exception:
                log.debug("ignored error", exc_info=True)
            self._close_overlay()
        self._ui_after(0, update)

    def _clear_points(self):
        self.points_text.delete("1.0", "end")
        self.recorded_points = []
        self._set_status("已清空编辑区")

    # ---------------- 轨迹管理 ----------------
    def _collect_points(self):
        raw = self.points_text.get("1.0", "end").strip()
        pts = []
        if not raw:
            return pts
        for ln in raw.splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            parts = ln.replace(",", " ").split()
            if len(parts) >= 2:
                try:
                    pts.append((float(parts[0]), float(parts[1])))
                except ValueError:
                    continue
        return pts

    def _save_trajectory(self):
        pts = self._collect_points()
        if not pts:
            messagebox.showwarning("提示", "编辑区没有坐标点，无法保存。")
            return
        name = self.name_var.get().strip()
        if not name:
            name = f"轨迹{len(self.trajectories) + 1}"
        log.info("保存轨迹: name=%s points=%d", name, len(pts))
        self.trajectories.append({"name": name, "points": pts})
        self.name_var.set(f"轨迹{len(self.trajectories) + 1}")
        self._refresh_list()
        self._save_to_disk()
        self._set_status(f"已保存轨迹「{name}」（{len(pts)} 点），列表顺序即绘制次序")

    def _refresh_list(self):
        self.traj_listbox.delete(0, "end")
        for i, t in enumerate(self.trajectories):
            self.traj_listbox.insert("end",
                f"{i + 1}. {t['name']}  ({len(t['points'])}点)")
        opts = ["全部轨迹"] + [t["name"] for t in self.trajectories]
        try:
            self.auto_target_cb["values"] = opts
            if self.auto_target_var.get() not in opts:
                self.auto_target_var.set(opts[0])
        except Exception:
            log.debug("ignored error", exc_info=True)
        else_opts = ["不执行"] + opts
        try:
            self.auto_else_cb["values"] = else_opts
            if self.auto_else_var.get() not in else_opts:
                self.auto_else_var.set("不执行")
        except Exception:
            log.debug("ignored error", exc_info=True)

    def _move(self, delta):
        sel = self.traj_listbox.curselection()
        if sel:
            i = sel[0]
        else:
            i = self.traj_listbox.index("active")
        if i is None or i < 0:
            return
        j = i + delta
        if 0 <= j < len(self.trajectories):
            self.trajectories[i], self.trajectories[j] = \
                self.trajectories[j], self.trajectories[i]
            self._refresh_list()
            self.traj_listbox.selection_set(j)
            self.traj_listbox.activate(j)
            self._save_to_disk()

    def _load_selected(self):
        sel = self.traj_listbox.curselection()
        if sel:
            i = sel[0]
        else:
            i = self.traj_listbox.index("active")
        if i is None or i < 0 or i >= len(self.trajectories):
            return
        t = self.trajectories[i]
        self.points_text.delete("1.0", "end")
        for x, y in t["points"]:
            self.points_text.insert("end", f"{x:.0f},{y:.0f}\n")
        self.name_var.set(t["name"])
        self._set_status(f"已载入「{t['name']}」到编辑区")

    def _delete_selected(self):
        sel = self.traj_listbox.curselection()
        if sel:
            i = sel[0]
        else:
            i = self.traj_listbox.index("active")
        if i is None or i < 0 or i >= len(self.trajectories):
            self._set_status("请先在列表中选中要删除的轨迹")
            return
        name = self.trajectories[i]["name"]
        del self.trajectories[i]
        self._refresh_list()
        self._save_to_disk()
        self._set_status(f"已删除「{name}」")

    def _save_to_disk(self):
        try:
            data = [{"name": t["name"],
                     "points": [list(p) for p in t["points"]]}
                    for t in self.trajectories]
            with open(TRAJ_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self._set_status(f"保存到磁盘失败：{e}")

    def _export_trajectories(self):
        """导出全部轨迹为 JSON 文件，便于备份 / 分享 / 换机搬运。"""
        if not self.trajectories:
            messagebox.showwarning("提示", "还没有已存储的轨迹可导出。")
            return
        path = filedialog.asksaveasfilename(
            title="导出轨迹", defaultextension=".json",
            filetypes=[("轨迹文件", "*.json"), ("所有文件", "*.*")],
            initialfile="trajectories.json")
        if not path:
            return
        try:
            data = [{"name": t["name"],
                     "points": [list(p) for p in t["points"]]}
                    for t in self.trajectories]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            log.info("导出轨迹: %s (%d 条)", path, len(data))
            self._set_status(f"已导出 {len(data)} 条轨迹到 {path}")
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    def _import_trajectories(self):
        """从 JSON 文件导入轨迹（与现有列表合并，重名自动加序号）。"""
        path = filedialog.askopenfilename(
            title="导入轨迹",
            filetypes=[("轨迹文件", "*.json"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                raise ValueError("文件格式不对：应为轨迹数组")
            existing = {t["name"] for t in self.trajectories}
            added = 0
            for d in data:
                name = str(d.get("name") or f"导入轨迹{added + 1}")
                pts = [tuple(p) for p in d.get("points") or []]
                if not pts:
                    continue
                # 重名处理：加 (2)、(3)… 后缀，避免覆盖感
                base, k = name, 2
                while name in existing:
                    name = f"{base}({k})"
                    k += 1
                existing.add(name)
                self.trajectories.append({"name": name, "points": pts})
                added += 1
            self._refresh_list()
            self._save_to_disk()
            log.info("导入轨迹: %s (+%d)", path, added)
            self._set_status(f"已导入 {added} 条轨迹（重名已自动加序号）")
        except Exception as e:
            messagebox.showerror("导入失败", str(e))

    def _load_trajectories(self):
        if not os.path.exists(TRAJ_FILE):
            return
        try:
            with open(TRAJ_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.trajectories = [
                {"name": d["name"], "points": [tuple(p) for p in d["points"]]}
                for d in data
            ]
            self._refresh_list()
            self.name_var.set(f"轨迹{len(self.trajectories) + 1}")
        except Exception as e:
            self._set_status(f"加载轨迹失败：{e}")

    def _roi_repr(self, roi):
        if not roi:
            return ""
        return f"({roi[0]},{roi[1]})→({roi[2]},{roi[3]})  {roi[2]-roi[0]}×{roi[3]-roi[1]}"

    def _set_status(self, msg):
        try:
            self.status_var.set(msg)
        except Exception:
            log.debug("ignored error", exc_info=True)

    # ---------------- 运行态指示 ----------------
    def _set_pill(self, state):
        colors = {
            "idle": "#9AA3B2",
            "recording": C_ACCENT,
            "drawing": C_SUCCESS,
            "auto": C_WARN,
        }
        labels = {
            "idle": "空闲",
            "recording": "录制中",
            "drawing": "绘制中",
            "auto": "自动识别中",
        }
        c = colors.get(state, "#9AA3B2")
        self._pill_state = state
        try:
            self._pill_dot.delete("all")
            self._pill_dot.create_oval(1, 1, 13, 13, fill=c, outline="")
            self._pill_lbl.config(text=labels.get(state, "空闲"))
        except Exception:
            pass
        self._pulse(state)

    def _pulse(self, state):
        try:
            if hasattr(self, "_pulse_id") and self._pulse_id:
                self.root.after_cancel(self._pulse_id)
                self._pulse_id = None
        except Exception:
            pass
        if state in ("recording", "drawing", "auto"):
            self._pulse_on = not getattr(self, "_pulse_on", False)
            col = {"recording": C_ACCENT, "drawing": C_SUCCESS,
                   "auto": C_WARN}[state]
            dim = _shade(col, 0.45)
            self._pill_dot.delete("all")
            self._pill_dot.create_oval(
                1, 1, 13, 13, fill=col if self._pulse_on else dim, outline="")
            self._pulse_id = self.root.after(600, lambda: self._pulse(state))

    def _refresh_run_state(self):
        try:
            if self.start_btn.cget("state") == "disabled":
                state = "drawing"
            elif str(self.auto_start_btn.cget("text")).startswith("停止"):
                state = "auto"
            elif str(self.rec_btn.cget("text")).startswith("停止"):
                state = "recording"
            else:
                state = "idle"
            self._set_pill(state)
        except Exception:
            pass

    def _wrap_action_buttons(self):
        """包装动作按钮的 config，使其在文字/状态变化时自动刷新运行态。"""
        for b in (self.start_btn, self.stop_btn, self.rec_btn,
                  self.auto_start_btn):
            orig = b.config

            def wrapped(orig=orig, **kw):
                orig(**kw)
                self._refresh_run_state()

            b.config = wrapped

    # ---------------- 主题切换 ----------------
    def _toggle_theme(self):
        apply_theme("dark" if THEME_NAME == "light" else "light")
        self._rebuild_ui()

    def _rebuild_ui(self):
        """销毁并重建界面以应用新主题；保留 tk 变量与内存中的轨迹数据。"""
        # 保存坐标编辑区内容
        saved_points = ""
        try:
            saved_points = self.points_text.get("1.0", "end")
        except Exception:
            saved_points = ""
        for child in list(self.root.winfo_children()):
            try:
                child.destroy()
            except Exception:
                pass
        apply_theme(THEME_NAME)
        self.root.config(bg=C_BG)
        self._build_ui()
        # 回填坐标编辑区
        try:
            self.points_text.delete("1.0", "end")
            self.points_text.insert("1.0", saved_points)
        except Exception:
            pass
        # 重新载入轨迹列表（内存数据仍在）
        try:
            self._refresh_list()
        except Exception:
            pass
        # 区域高亮
        try:
            self._show_region_highlight()
        except Exception:
            pass
        self._refresh_run_state()

    def _ui_after(self, ms, fn, *args, **kwargs):
        try:
            self.root.after(ms, lambda: fn(*args, **kwargs))
        except Exception:
            log.debug("ignored error", exc_info=True)


def main():
    root = tk.Tk()
    try:
        import screen_ocr as _so
        _so.load_user_templates()
    except Exception:
        log.debug("ignored error", exc_info=True)
    MouseDrawerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
