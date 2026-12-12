"""
全屏区域选择器：先截一张全屏图，把选区外部用暗色蒙层覆盖（变暗），
选区内部保留原始屏幕画面（高亮清晰）。用户拖动鼠标选矩形，
松开/回车返回 (left,top,right,bottom) 物理坐标；Esc 取消返回 None。
"""

import tkinter as tk
import ctypes

import screen_ocr          # 先 import，把项目内 lib/ 加入 sys.path，numpy/PIL 才可用
import numpy as np
from PIL import Image, ImageTk

import logger_util
log = logger_util.get_logger("region_picker")


if __package__ in (None, ""):
    import mouse_controller as mc
else:
    from . import mouse_controller as mc


def _make_overlay_penetrable(hwnd, penetrable=True):
    try:
        GWL_EXSTYLE = -20
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_LAYERED = 0x00080000
        WS_EX_TOOLWINDOW = 0x00000080
        ex = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if penetrable:
            ex |= WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOOLWINDOW
        else:
            ex = (ex & ~WS_EX_TRANSPARENT) | WS_EX_LAYERED | WS_EX_TOOLWINDOW
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex)
    except Exception:
        log.debug("ignored error", exc_info=True)


class RegionPicker:
    """阻塞式全屏矩形选择器。选区内部高亮（原始画面），外部变暗。"""

    def __init__(self, title="请拖动鼠标选择区域（Esc 取消）",
                 line_color="#FF3D00", line_width=2,
                 shade_color=(64, 64, 64), shade_alpha=120):
        sw, sh = mc.get_screen_size()
        self.sw, self.sh = sw, sh
        self.result = None
        self._dragging = False
        self._start = None
        self._cur = None
        self._line_color = line_color
        self._line_width = line_width
        self._photo = None      # 当前显示的 PhotoImage（必须保持引用）
        self._bg_id = None      # canvas 上背景图的 id
        self._rect_id = None
        self._text_id = None
        self._info_id = None
        # 进程已声明 DPI 感知，Tk 事件坐标即物理像素，无需再缩放

        # 1) 先截全屏原图 + 生成暗化版（灰色半透明混合，模拟原来 #404040 + alpha=120）
        try:
            arr = screen_ocr.grab_region(0, 0, sw, sh)
            self._orig = arr
            a = shade_alpha / 255.0
            sr, sg, sb = shade_color
            self._dark = (arr.astype(np.float32) * (1.0 - a)
                          + np.array([sr, sg, sb], dtype=np.float32) * a
                          ).astype(np.uint8)
        except Exception:
            log.debug("grab failed, fallback to black", exc_info=True)
            self._orig = np.zeros((sh, sw, 3), dtype=np.uint8)
            self._dark = np.zeros((sh, sw, 3), dtype=np.uint8)

        # 2) 覆盖窗口（不透明，直接显示截图合成图）
        top = tk.Toplevel()
        self.top = top
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.geometry(f"{sw}x{sh}+0+0")
        top.configure(bg="black")

        cv = tk.Canvas(top, width=sw, height=sh, bg="black",
                       highlightthickness=0, cursor="crosshair")
        cv.pack(fill="both", expand=True)
        self.canvas = cv

        top.update_idletasks()

        # 说明文字
        self._info_id = cv.create_text(
            sw // 2, 40,
            text=title + "\n左键拖动选框，松开/回车确认，Esc 取消",
            fill="white", font=("Microsoft YaHei", 14, "bold"), justify="center")

        # 初始就显示全屏暗化图（让用户看到截图蒙层已启动）
        try:
            self._show_image(self._dark)
        except Exception:
            log.debug("initial show failed", exc_info=True)

        self.canvas.bind("<ButtonPress-1>", self._on_down)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_up)
        self.top.bind("<Escape>", self._on_esc)
        self.top.bind("<Return>", self._on_enter)
        self.top.protocol("WM_DELETE_WINDOW", self._cancel)

    # ---- 事件 ----
    def _on_down(self, e):
        self._dragging = True
        self._start = (e.x_root, e.y_root)
        self._cur = self._start
        try:
            self.canvas.itemconfig(self._info_id, state="hidden")
        except Exception:
            log.debug("ignored error", exc_info=True)
        self._redraw(*self._start)

    def _on_drag(self, e):
        if not self._dragging:
            return
        self._cur = (e.x_root, e.y_root)
        self._redraw(*self._cur)

    def _on_up(self, e):
        if not self._dragging:
            return
        self._dragging = False
        self._cur = (e.x_root, e.y_root)
        self._confirm()

    def _on_enter(self, _e=None):
        if self._start and self._cur and self._start != self._cur:
            self._confirm()
        else:
            self._cancel()

    def _on_esc(self, _e=None):
        self._cancel()

    # ---- 辅助 ----
    def _bbox(self):
        if not self._start or not self._cur:
            return None
        sx, sy = self._start
        cx, cy = self._cur
        L, R = min(sx, cx), max(sx, cx)
        T, B = min(sy, cy), max(sy, cy)
        if R - L < 3 or B - T < 3:
            return None
        return (L, T, R, B)

    def _compose(self, L, T, R, B):
        """合成最终画面：选区外暗化，选区内原图。"""
        out = self._dark.copy()
        out[T:B, L:R] = self._orig[T:B, L:R]
        return out

    def _show_image(self, arr):
        img = Image.fromarray(arr)
        self._photo = ImageTk.PhotoImage(img)
        if self._bg_id is None:
            self._bg_id = self.canvas.create_image(
                0, 0, image=self._photo, anchor="nw")
        else:
            self.canvas.itemconfig(self._bg_id, image=self._photo)
        # 把背景图压到最底层
        try:
            self.canvas.tag_lower(self._bg_id)
        except Exception:
            log.debug("ignored error", exc_info=True)

    def _redraw(self, x, y):
        L, T, R, B = self._bbox() or (x, y, x + 1, y + 1)
        Lw = max(0, min(self.sw - 1, int(L)))
        Tw = max(0, min(self.sh - 1, int(T)))
        Rw = max(1, min(self.sw, int(R)))
        Bw = max(1, min(self.sh, int(B)))
        # 合成暗化图
        try:
            composed = self._compose(Lw, Tw, Rw, Bw)
            self._show_image(composed)
        except Exception:
            log.debug("compose failed", exc_info=True)
        # 选区边框
        if self._rect_id:
            self.canvas.coords(self._rect_id, Lw, Tw, Rw, Bw)
        else:
            self._rect_id = self.canvas.create_rectangle(
                Lw, Tw, Rw, Bw, outline=self._line_color, width=self._line_width)
        # 尺寸文字
        text = f"{Rw - Lw} × {Bw - Tw}"
        tx = Rw + 4 if Rw + 80 < self.sw else Lw - 4
        ty = Bw + 12 if Bw + 24 < self.sh else Tw - 12
        an = "nw" if tx == Rw + 4 else "ne"
        if self._text_id:
            self.canvas.coords(self._text_id, tx, ty)
            self.canvas.itemconfig(self._text_id, text=text, anchor=an)
        else:
            self._text_id = self.canvas.create_text(
                tx, ty, text=text, fill="white", anchor=an,
                font=("Consolas", 11, "bold"))

    def _confirm(self):
        box = self._bbox()
        self.result = box
        self._close()

    def _cancel(self):
        self.result = None
        self._close()

    def _close(self):
        try:
            self.top.destroy()
        except Exception:
            log.debug("ignored error", exc_info=True)

    def show(self):
        self.top.grab_set()
        self.top.focus_force()
        self.top.wait_window()
        return self.result


def pick_region(title="选择数字识别区域"):
    """同步阻塞：返回 (left,top,right,bottom) 物理坐标，或 None。"""
    root_ptr = tk._default_root
    if root_ptr is None:
        tmp = tk.Tk()
        tmp.withdraw()
    picker = RegionPicker(title=title)
    return picker.show()


if __name__ == "__main__":
    r = pick_region()
    print("region:", r)
