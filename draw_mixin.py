"""绘制相关方法的 Mixin。
从 main.py 拆出。所有方法共享 MouseDrawerApp 的 self。
"""
import random
import threading
from tkinter import messagebox

import mouse_controller as mc
import overlay as overlay_mod

import logger_util
log = logger_util.get_logger("draw_mixin")


class DrawMixin:
    """绘制、停止、生命周期相关方法。"""

    def _create_trace_overlay(self):
        """按当前设置创建痕迹覆盖层；未开启痕迹或创建失败返回 None。
        录制与手动绘制共用，保证一套配置。"""
        if not self.trace_var.get():
            return None
        sw, sh = mc.get_screen_size()
        try:
            return overlay_mod.TraceOverlay(
                sw, sh,
                color=self.trace_color_var.get(),
                line_width=self.trace_width_var.get(),
                mark_points=self.trace_mark_var.get())
        except Exception as e:
            log.debug("create overlay failed", exc_info=True)
            self._set_status(f"痕迹覆盖层创建失败：{e}")
            return None

    def _overlay_begin_traj(self, pos, total, name, tag=""):
        """主线程调用：开始一条轨迹 —— 断线 + 刷新进度徽标。"""
        if not self.overlay:
            return
        self.overlay.new_segment()
        label = f"{tag} 轨迹 {pos}/{total} {name}" if tag else \
                f"轨迹 {pos}/{total} {name}"
        self.overlay.set_progress(label)

    def _overlay_end_traj(self):
        """主线程调用：一条轨迹画完，在末点打终点标记。"""
        if self.overlay:
            self.overlay.finish()

    def _start_drawing(self):
        if self.draw_thread and self.draw_thread.is_alive():
            return

        if self.trajectories:
            to_draw = list(self.trajectories)
        else:
            pts = self._collect_points()
            if not pts:
                messagebox.showwarning("提示",
                    "没有可绘制的路线。请填入坐标、录制或保存轨迹。")
                return
            to_draw = [{"name": "临时", "points": pts}]

        self._close_overlay()
        self.overlay = self._create_trace_overlay()
        self.stop_flag.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self._run_sequence(to_draw)

    def _get_draw_params(self, with_countdown=True):
        """统一解析绘制参数，避免 _run_sequence / _run_sequence_sync 重复 try/except。"""
        try:
            speed = float(self.speed_var.get()) / 1000.0
        except Exception:
            speed = 0.002
        try:
            step_size = max(1, int(self.step_size_var.get()))
        except Exception:
            step_size = 10
        try:
            humanize = bool(self.humanize_var.get())
        except Exception:
            humanize = False
        try:
            stop_key_name = str(self.record_stop_key_var.get())
        except Exception:
            stop_key_name = "F8"
        stop_vk = mc.RECORD_STOP_VK.get(stop_key_name, mc.VK_F8)
        try:
            smooth = bool(self.smooth_var.get())
        except Exception:
            smooth = False
        try:
            smooth_level = int(self.smooth_level_var.get())
        except Exception:
            smooth_level = 2
        try:
            order = str(self.order_var.get())
        except Exception:
            order = "顺序"
        result = dict(speed=speed, step_size=step_size, humanize=humanize,
                      stop_key_name=stop_key_name, stop_vk=stop_vk,
                      smooth=smooth, smooth_level=smooth_level, order=order)
        if with_countdown:
            try:
                seconds = int(self.countdown_var.get())
            except Exception:
                seconds = 0
            try:
                interval = float(self.traj_interval_var.get())
            except Exception:
                interval = 0.0
            try:
                loop = bool(self.loop_var.get())
            except Exception:
                loop = False
            result.update(seconds=seconds, interval=interval, loop=loop)
        if self._is_mad():
            # 疯狗模式：最快速度、轨迹间不等待、关闭拟人化延迟、关闭平滑（平滑会增加插值点、拖慢速度）
            result["speed"] = 0.0005
            result["humanize"] = False
            result["smooth"] = False
            if with_countdown:
                result["seconds"] = 0
                result["interval"] = 0.0
        return result

    def _run_sequence(self, to_draw):
        p = self._get_draw_params(with_countdown=True)
        speed, step_size = p["speed"], p["step_size"]
        humanize, stop_key_name, stop_vk_code = p["humanize"], p["stop_key_name"], p["stop_vk"]
        seconds, interval, loop = p["seconds"], p["interval"], p["loop"]
        smooth, smooth_level, order = p["smooth"], p["smooth_level"], p["order"]
        total = len(to_draw)
        # 绘制顺序：默认按列表顺序；选"随机"时每轮打乱（循环绘制时每轮不同序）
        order_idx = list(range(total))
        if order == "随机" and total > 1:
            random.shuffle(order_idx)
        log.info("开始绘制: %d 条轨迹, speed=%.4f step=%d humanize=%s smooth=%s(%d) "
                 "loop=%s order=%s", total, speed, step_size, humanize,
                 smooth, smooth_level, loop, order)

        def worker():
            listener = threading.Thread(
                target=self._stop_key_listener, args=(stop_vk_code, stop_key_name), daemon=True)
            listener.start()

            for i in range(seconds, 0, -1):
                if self.stop_flag.is_set():
                    self._on_done(canceled=True)
                    return
                self._ui_after(0, lambda i=i: (
                    self._set_status(f"倒计时：{i} 秒后开始绘制..."),
                    self.countdown_display_var.set(str(i))))
                if mc.wait_for_key_press(stop_vk_code, 1.0, step=0.05, stop_flag=self.stop_flag,
                                         escape=True):
                    self._on_done(canceled=True)
                    return
            self._ui_after(0, lambda: self.countdown_display_var.set(""))
            if self.stop_flag.is_set():
                self._on_done(canceled=True)
                return

            round_no = 0
            while True:
                round_no += 1
                if order == "随机" and total > 1:
                    random.shuffle(order_idx)
                for pos, idx in enumerate(order_idx):
                    if self.stop_flag.is_set():
                        break
                    t = to_draw[idx]
                    tag = f"第{round_no}轮" if loop else ""
                    self._ui_after(
                        0, lambda pos=pos, t=t, tag=tag: (
                            self._set_status(
                                f"绘制中 {tag}[{pos + 1}/{total}] {t['name']}...按停止键停止"),
                            self._overlay_begin_traj(pos + 1, total, t["name"], tag)))
                    on_step = self.overlay.add_point if self.overlay else None
                    ok = mc.draw_path(t["points"],
                                      step_interval=speed,
                                      step_size=step_size,
                                      stop_flag=self.stop_flag,
                                      on_step=on_step,
                                      humanize=humanize,
                                      smooth=smooth,
                                      smooth_level=smooth_level)
                    self._ui_after(0, self._overlay_end_traj)
                    if not ok or self.stop_flag.is_set():
                        break
                    if pos < total - 1 and interval > 0:
                        mc.wait_for_key_press(stop_vk_code, interval, step=0.05,
                                              stop_flag=self.stop_flag, escape=True)
                        if self.stop_flag.is_set():
                            break
                if self.stop_flag.is_set():
                    break
                if not loop:
                    break
                if interval > 0:
                    mc.wait_for_key_press(stop_vk_code, interval, step=0.05,
                                          stop_flag=self.stop_flag, escape=True)

            self._on_done(canceled=self.stop_flag.is_set())

        self.draw_thread = threading.Thread(target=worker, daemon=True)
        self.draw_thread.start()

    def _stop_key_listener(self, stop_vk_code, stop_key_name):
        """轮询 Esc 和配置的停止键（边沿触发，不漏短按）。"""
        mc.consume_key_state(mc.VK_ESCAPE)
        mc.consume_key_state(stop_vk_code)
        while self.draw_thread and self.draw_thread.is_alive():
            if mc.was_escape_pressed() or mc.was_key_pressed(stop_vk_code):
                self.stop_flag.set()
                self._ui_after(0, lambda: self._set_status(
                    f"检测到 {stop_key_name}/Esc，正在停止..."))
                return
            if self.stop_flag.wait(timeout=0.015):
                return

    def _on_done(self, canceled=False):
        log.info("绘制结束: canceled=%s", canceled)
        def update():
            try:
                self.start_btn.config(state="normal")
                self.stop_btn.config(state="disabled")
            except Exception:
                log.debug("ignored error", exc_info=True)
            try:
                self.countdown_display_var.set("")
            except Exception:
                log.debug("ignored error", exc_info=True)
            if self.overlay:
                try:
                    self.overlay.clear_progress()
                except Exception:
                    log.debug("ignored error", exc_info=True)
            msg = "已停止" if canceled else "绘制完成"
            self._set_status(msg)
        self._ui_after(0, update)

    def _close_overlay(self):
        if self.overlay:
            self.overlay.close()
            self.overlay = None

    def _clear_trace(self):
        if self.recording or (self.draw_thread and self.draw_thread.is_alive()):
            self._set_status("录制/绘制中无法清除痕迹，请先停止")
            return
        self._close_overlay()
        self._set_status("已清除痕迹")

    def _run_sequence_sync(self, to_draw):
        """同步版本的 _run_sequence（被 auto_worker 线程调用），不启动倒计时。
        注意：自动识别模式不挂痕迹覆盖层 —— OCR 用 BitBlt 截屏，全屏覆盖层
        会被拍进识别输入、污染数字识别。"""
        p = self._get_draw_params(with_countdown=False)
        speed, step_size = p["speed"], p["step_size"]
        humanize, stop_key_name, stop_vk = p["humanize"], p["stop_key_name"], p["stop_vk"]
        smooth, smooth_level = p["smooth"], p["smooth_level"]
        log.info("自动绘制: %d 条轨迹, speed=%.4f step=%d smooth=%s",
                 len(to_draw), speed, step_size, smooth)
        self.stop_flag.clear()
        listener = threading.Thread(
            target=self._stop_key_listener, args=(stop_vk, stop_key_name), daemon=True)
        listener.start()
        try:
            for t in to_draw:
                if self.stop_flag.is_set() or self.auto_stop_event.is_set():
                    break
                tag = t["name"]
                self._ui_after(0, lambda tag=tag: self._set_status(
                    f"绘制命中轨迹: {tag}"))
                ok = mc.draw_path(t["points"],
                                  step_interval=speed,
                                  step_size=step_size,
                                  stop_flag=self.stop_flag,
                                  humanize=humanize,
                                  smooth=smooth,
                                  smooth_level=smooth_level)
                if not ok:
                    break
        finally:
            self.stop_flag.set()
            if self.auto_running:
                self._ui_after(0, lambda: self._set_status(
                    "识别中...按停止键/Esc 停止"))

    def _stop_drawing(self):
        self.stop_flag.set()
        self._set_status("正在停止...")

    def _on_escape(self, event=None):
        self._stop_drawing()
        self._stop_auto()

    def _on_close(self):
        self._stop_auto()
        self._stop_drawing()
        if self.draw_thread and self.draw_thread.is_alive():
            self.draw_thread.join(timeout=3.0)
        if self.auto_thread and self.auto_thread.is_alive():
            self.auto_thread.join(timeout=3.0)
        self._save_auto_rule()
        self._save_settings()
        self._close_overlay()
        self._close_region_highlight()
        self.root.destroy()
