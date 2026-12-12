"""
纯坐标连点器（电脑版炸鱼）- 不识别题目、不识别数字，死循环画斜线。

运行流程：
  1. 用户手动设置 2 个滑动点位（左上→右下 画 >；右上→左下 画 <）
  2. 设置滑动持续时间（毫秒）与两道题之间的延迟间隔
  3. 开启后循环不停画斜线，靠蒙答案赌对错

热键：
  F9  开始 / 停止
  Esc 紧急停止

运行：python clicker.py
"""
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import mouse_controller as mc

FONT = "Microsoft YaHei"
FONT_BOLD = (FONT, 10, "bold")
FONT_TITLE = (FONT, 14, "bold")

# 默认参数
DEF_DURATION_MS = 400       # 单条斜线滑动持续时间
DEF_INTERVAL_MS = 200       # 两道题之间间隔
DEF_STEP_SIZE = 5           # 插值步长（像素）
DEF_MODE = "greater"        # greater=只画 > ；less=只画 < ；alternate=交替

VK_F9 = 0x78
VK_ESCAPE = 0x1B


class ClickerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("纯坐标连点器（电脑版炸鱼）")
        self.root.geometry("520x560")
        self.root.resizable(False, False)

        self.stop_flag = threading.Event()
        self.worker_thread = None
        self.running = False

        # 两个斜线点位（屏幕物理像素）
        self.greater_points = [(0, 0), (0, 0)]   # 左上 → 右下
        self.less_points = [(0, 0), (0, 0)]      # 右上 → 左下

        # 变量
        self.dur_ms_var = tk.IntVar(value=DEF_DURATION_MS)
        self.interval_ms_var = tk.IntVar(value=DEF_INTERVAL_MS)
        self.step_var = tk.IntVar(value=DEF_STEP_SIZE)
        self.mode_var = tk.StringVar(value=DEF_MODE)
        self.status_var = tk.StringVar(value="就绪。先拾取两个斜线点位，再按 F9 开始。")

        self._build_ui()
        self._hotkey_thread = threading.Thread(target=self._hotkey_loop, daemon=True)
        self._hotkey_thread.start()

    # ---------------- UI ----------------
    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}

        # 标题
        tk.Label(self.root, text="纯坐标连点器", font=FONT_TITLE).pack(pady=(10, 2))
        tk.Label(self.root, text="不识别题目，死循环画斜线，靠蒙赌对错",
                 fg="#888").pack()

        # 斜线点位设置
        f_pts = tk.LabelFrame(self.root, text=" 斜线点位设置 ", font=FONT_BOLD)
        f_pts.pack(fill="x", **pad)

        # > 斜线
        row = tk.Frame(f_pts); row.pack(fill="x", padx=8, pady=4)
        tk.Label(row, text="> 斜线（左上→右下）：", width=18, anchor="w").pack(side="left")
        self.lbl_g = tk.Label(row, text="未设置", width=22, anchor="w", fg="#0066cc")
        self.lbl_g.pack(side="left")
        tk.Button(row, text="拾取 2 点", width=8,
                  command=lambda: self._pick(0)).pack(side="right")

        # < 斜线
        row = tk.Frame(f_pts); row.pack(fill="x", padx=8, pady=4)
        tk.Label(row, text="< 斜线（右上→左下）：", width=18, anchor="w").pack(side="left")
        self.lbl_l = tk.Label(row, text="未设置", width=22, anchor="w", fg="#cc3300")
        self.lbl_l.pack(side="left")
        tk.Button(row, text="拾取 2 点", width=8,
                  command=lambda: self._pick(1)).pack(side="right")

        tk.Label(f_pts, text="提示：拾取后会在 2 秒内捕捉鼠标当前坐标，连续 2 次即可。",
                 fg="#888").pack(padx=8, pady=(0, 4))

        # 参数
        f_par = tk.LabelFrame(self.root, text=" 参数 ", font=FONT_BOLD)
        f_par.pack(fill="x", **pad)

        row = tk.Frame(f_par); row.pack(fill="x", padx=8, pady=4)
        tk.Label(row, text="滑动持续时间 ms：", width=16, anchor="w").pack(side="left")
        tk.Spinbox(row, from_=50, to=5000, increment=50, width=8,
                   textvariable=self.dur_ms_var).pack(side="left", padx=4)
        tk.Label(row, text="(300-500 推荐)", fg="#888").pack(side="left")

        row = tk.Frame(f_par); row.pack(fill="x", padx=8, pady=4)
        tk.Label(row, text="题间间隔 ms：", width=16, anchor="w").pack(side="left")
        tk.Spinbox(row, from_=0, to=5000, increment=50, width=8,
                   textvariable=self.interval_ms_var).pack(side="left", padx=4)

        row = tk.Frame(f_par); row.pack(fill="x", padx=8, pady=4)
        tk.Label(row, text="插值步长 px：", width=16, anchor="w").pack(side="left")
        tk.Spinbox(row, from_=1, to=50, increment=1, width=8,
                   textvariable=self.step_var).pack(side="left", padx=4)
        tk.Label(row, text="(越小越平滑)", fg="#888").pack(side="left")

        row = tk.Frame(f_par); row.pack(fill="x", padx=8, pady=4)
        tk.Label(row, text="绘制模式：", width=16, anchor="w").pack(side="left")
        ttk.Combobox(row, textvariable=self.mode_var, width=14, state="readonly",
                     values=["greater", "less", "alternate"]).pack(side="left", padx=4)
        tk.Label(row, text="(> / < / 交替)", fg="#888").pack(side="left")

        # 控制按钮
        f_btn = tk.Frame(self.root)
        f_btn.pack(fill="x", **pad)
        self.btn_start = tk.Button(f_btn, text="开始 (F9)", width=14, bg="#4CAF50", fg="white",
                                   command=self._toggle)
        self.btn_start.pack(side="left", padx=8)
        tk.Button(f_btn, text="紧急停止 (Esc)", width=14, bg="#f44336", fg="white",
                  command=self._hard_stop).pack(side="left", padx=8)

        # 状态
        tk.Label(self.root, textvariable=self.status_var, fg="#333",
                 wraplength=480, justify="left").pack(fill="x", padx=10, pady=8)

        # 说明
        tk.Label(self.root,
                 text="说明：开启后循环画斜线，不识别屏幕内容。\n"
                      "greater 模式只画 > ；less 只画 < ；alternate 交替。\n"
                      "改完参数需停止再开始才生效。",
                 fg="#888", justify="left").pack(fill="x", padx=10, pady=(0, 8))

    # ---------------- 拾取坐标 ----------------
    def _pick(self, slot):
        """slot=0 拾取 > 斜线；slot=1 拾取 < 斜线。连续捕捉 2 个点。"""
        if self.running:
            messagebox.showwarning("提示", "运行中无法拾取，请先停止。")
            return

        def worker():
            # 倒计时 3 秒，给用户把鼠标移到目标位置的时间
            for i in range(3, 0, -1):
                self._set_status(f"拾取 {('>' if slot == 0 else '<')}：{i} 秒后开始捕捉...")
                time.sleep(1)
            pts = []
            last_pos = None
            same_count = 0
            # 捕捉 2 个点：用户按住鼠标左键标记一个点，松开即记录
            self._set_status(f"拾取 {('>' if slot == 0 else '<')}：按 1 次鼠标左键标记第 1 点...")
            while len(pts) < 2 and not self.stop_flag.is_set():
                if mc.was_key_pressed(0x01):  # VK_LBUTTON
                    x, y = mc.get_cursor_pos()
                    pts.append((x, y))
                    if len(pts) < 2:
                        self._set_status(f"已捕捉 P{len(pts)}=({x},{y})，按鼠标左键标记第 {len(pts)+1} 点")
                    time.sleep(0.25)  # 防抖
                time.sleep(0.02)
            if len(pts) == 2:
                if slot == 0:
                    self.greater_points = pts
                    self.lbl_g.config(text=f"P1{pts[0]}  P2{pts[1]}")
                else:
                    self.less_points = pts
                    self.lbl_l.config(text=f"P1{pts[0]}  P2{pts[1]}")
                self._set_status(f"已设置 {('>' if slot == 0 else '<')} 斜线：{pts}")
            else:
                self._set_status("拾取已取消")

        self.stop_flag.clear()
        threading.Thread(target=worker, daemon=True).start()

    # ---------------- 开始 / 停止 ----------------
    def _toggle(self):
        if self.running:
            self._stop()
        else:
            self._start()

    def _start(self):
        mode = self.mode_var.get()
        if mode in ("greater", "alternate") and (0, 0) in self.greater_points:
            messagebox.showwarning("缺少点位", "请先拾取 > 斜线的 2 个点。")
            return
        if mode in ("less", "alternate") and (0, 0) in self.less_points:
            messagebox.showwarning("缺少点位", "请先拾取 < 斜线的 2 个点。")
            return

        # 启动前快照参数（worker 循环内只读本地变量，避免跨线程读 Tk 变量）
        self.stop_flag.clear()
        self.running = True
        self.btn_start.config(text="停止 (F9)", bg="#f44336")

        snap = {
            "dur_ms": self.dur_ms_var.get(),
            "interval_ms": self.interval_ms_var.get(),
            "step": self.step_var.get(),
            "mode": self.mode_var.get(),
            "g_pts": list(self.greater_points),
            "l_pts": list(self.less_points),
        }
        self.worker_thread = threading.Thread(target=self._worker, args=(snap,), daemon=True)
        self.worker_thread.start()

    def _stop(self):
        self.stop_flag.set()
        self.running = False
        self.btn_start.config(text="开始 (F9)", bg="#4CAF50")
        self._set_status("已停止")

    def _hard_stop(self):
        self._stop()
        # 消费 Esc 状态防止下次误触发
        mc.consume_key_state(VK_ESCAPE)
        mc.consume_key_state(VK_F9)

    # ---------------- 死循环绘制 ----------------
    def _worker(self, snap):
        """主循环：不停画斜线，直到 stop_flag 置位。"""
        dur_ms = max(50, snap["dur_ms"])
        interval_ms = max(0, snap["interval_ms"])
        step = max(1, snap["step"])
        mode = snap["mode"]
        g_pts = snap["g_pts"]
        l_pts = snap["l_pts"]

        # 计算每步 sleep 时间（毫秒 → 秒）
        # 持续时间 / 路径长度 / 步长 = 步数；每步 sleep = 持续时间 / 步数
        import math
        def step_interval_for(pts):
            dx = pts[1][0] - pts[0][0]
            dy = pts[1][1] - pts[0][1]
            dist = math.hypot(dx, dy)
            steps = max(1, int(dist / step))
            return (dur_ms / 1000.0) / steps, steps

        g_step_interval, g_steps = step_interval_for(g_pts) if g_pts and (0, 0) not in g_pts else (0.002, 0)
        l_step_interval, l_steps = step_interval_for(l_pts) if l_pts and (0, 0) not in l_pts else (0.002, 0)

        toggle = True  # alternate 模式用
        count = 0
        self._set_status("运行中... 按 F9 或 Esc 停止")

        while not self.stop_flag.is_set():
            # 选当前要画的斜线
            if mode == "greater":
                pts, si = g_pts, g_step_interval
            elif mode == "less":
                pts, si = l_pts, l_step_interval
            else:  # alternate
                if toggle:
                    pts, si = g_pts, g_step_interval
                else:
                    pts, si = l_pts, l_step_interval
                toggle = not toggle

            if not pts or (0, 0) in pts:
                # 该斜线没设点位，跳过这一轮
                if self._sleep_with_stop(interval_ms / 1000.0):
                    break
                continue

            # 画一条斜线（draw_path 内部：定位起点 → 按下 → 移动 → 释放）
            mc.draw_path(pts, step_interval=si, step_size=step,
                         stop_flag=self.stop_flag)
            count += 1
            self._set_status(f"运行中... 已画 {count} 条")

            # 题间间隔
            if self._sleep_with_stop(interval_ms / 1000.0):
                break

        self.running = False
        self.root.after(0, lambda: self.btn_start.config(text="开始 (F9)", bg="#4CAF50"))
        if self.stop_flag.is_set():
            self._set_status(f"已停止（共画 {count} 条）")

    def _sleep_with_stop(self, seconds):
        """分段 sleep，期间检查 stop_flag。返回 True 表示被停止。"""
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_flag.is_set():
                return True
            time.sleep(0.02)
        return False

    # ---------------- 热键 ----------------
    def _hotkey_loop(self):
        """后台监听 F9 / Esc。使用上升沿检测，不修改 key state。"""
        f9_was_down = False
        esc_was_down = False
        while True:
            # F9：上升沿触发
            f9_down = mc.is_key_down(VK_F9)
            if f9_down and not f9_was_down:
                self.root.after(0, self._toggle)
            f9_was_down = f9_down

            # Esc：上升沿触发 → 紧急停止
            esc_down = mc.is_key_down(VK_ESCAPE)
            if esc_down and not esc_was_down:
                self.root.after(0, self._hard_stop)
            esc_was_down = esc_down

            time.sleep(0.02)

    # ---------------- 辅助 ----------------
    def _set_status(self, text):
        self.root.after(0, lambda: self.status_var.set(text))


def main():
    root = tk.Tk()
    app = ClickerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
