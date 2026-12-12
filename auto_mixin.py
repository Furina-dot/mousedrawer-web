"""自动识别（炸鱼模式）相关方法的 Mixin。
从 main.py 拆出，降低单文件体积。所有方法共享 MouseDrawerApp 的 self。
"""
import os
import json
import time
import threading
from collections import deque

import tkinter as tk
from tkinter import messagebox

import mouse_controller as mc
import screen_ocr
import region_picker
import overlay as overlay_mod
from overlay import REGION_COLORS
from dpi_util import logical_to_physical
from app_paths import AUTO_FILE, SETTINGS_FILE
import logger_util

log = logger_util.get_logger("auto")


class AutoMixin:
    """自动识别模式相关方法。"""

    def _inv_value(self):
        """把 StringVar 的 inverse 模式转成 recognize_int 需要的值。
        light=亮字暗底(False), dark=暗字亮底(True), auto=双向自动选。"""
        v = (self.auto_inv_var.get() or "auto").lower()
        if v == "dark":
            return True
        if v == "light":
            return False
        return "auto"

    # ---- ROI 访问辅助 ----
    _ROI_KEYS = ("A", "B")
    _REQUIRED_KEYS = ("A", "B")  # 启动时必须选

    def _get_roi(self, which):
        return {"A": self.roi_a, "B": self.roi_b}.get(which)

    def _set_roi(self, which, r):
        setattr(self, f"roi_{which.lower()}", r)

    def _get_roi_var(self, which):
        return {"A": self.roi_a_var, "B": self.roi_b_var}.get(which)

    def _pick_roi(self, which):
        """打开全屏选择覆盖层，让用户鼠标拖框（A/B 通用）。"""
        self.root.iconify()
        self.root.update()
        try:
            time.sleep(0.2)
            r_logical = region_picker.pick_region(
                title=f"请选择 {which} 数字区域")
        finally:
            self.root.deiconify()
            self.root.update()
        if r_logical is None:
            return
        r = r_logical
        self._set_roi(which, r)
        self._get_roi_var(which).set(self._roi_repr(r))
        self._save_auto_rule()
        self._show_region_highlight()
        self._set_status(
            f"已选择 {which} 区域: {self._roi_repr(r)}")

    # ---- 区域高亮覆盖层 ----
    def _show_region_highlight(self):
        """在屏幕上显示 OCR 识别区域的高亮框（A/B）。"""
        rects = {}
        for k in self._ROI_KEYS:
            roi = self._get_roi(k)
            if roi and len(roi) == 4:
                L, T, R, B = roi
                rects[k] = (L, T, R, B, REGION_COLORS[k])
        if not rects:
            self._close_region_highlight()
            return
        try:
            if self.region_overlay is None:
                sw, sh = mc.get_screen_size()
                self.region_overlay = overlay_mod.RegionHighlightOverlay(sw, sh)
            self.region_overlay.update_rects(rects)
        except Exception:
            log.debug("ignored error", exc_info=True)

    def _close_region_highlight(self):
        if self.region_overlay is not None:
            try:
                self.region_overlay.close()
            except Exception:
                log.debug("ignored error", exc_info=True)
            self.region_overlay = None

    @staticmethod
    def _make_debug_image(which, v, info):
        """根据 recognize_int(debug=True) 的 info 生成并排诊断图并保存。
        返回 (debug_img_path or None, saved_msg)。
        """
        try:
            import numpy as np
            from PIL import Image, ImageDraw, ImageFont

            raw = info.get("raw_img")
            bin_ = info.get("binary_preview")
            if raw is not None:
                H, W = raw.shape[:2]
                scale = max(1, 480 // max(1, W))
                if scale > 1:
                    def _up(a, s):
                        h_, w_ = a.shape[:2]
                        ys = (np.arange(h_ * s) // s).astype(np.int64)
                        xs = (np.arange(w_ * s) // s).astype(np.int64)
                        return a[ys[:, None], xs[None, :]]
                    raw = _up(raw, scale)
                    if bin_ is not None:
                        bin_ = _up(bin_, scale)
                else:
                    scale = 1
                if bin_ is None:
                    bin_ = np.zeros_like(raw)
            else:
                scale = 1

            per_digit = info.get("per_digit", [])
            if bin_ is not None and per_digit:
                img2 = Image.fromarray(bin_)
                draw = ImageDraw.Draw(img2)
                try:
                    font = ImageFont.truetype("consola.ttf", max(14, 18 * scale // 2))
                except Exception:
                    font = ImageFont.load_default()
                for (d_str, conf, box) in per_digit:
                    (xl, xr, yt, yb) = box
                    xl2 = xl * scale; xr2 = xr * scale
                    yt2 = yt * scale; yb2 = yb * scale
                    draw.rectangle([xl2, yt2, xr2, yb2], outline=(255, 0, 0), width=max(1, scale))
                    lbl = f"{d_str if d_str is not None else '?'} {conf}"
                    bbox = draw.textbbox((xl2, max(0, yt2 - 18 * scale // 2 - 2)), lbl, font=font)
                    draw.rectangle(bbox, fill=(0, 0, 0))
                    draw.text((bbox[0], bbox[1]), lbl, fill=(255, 255, 0), font=font)
                bin_ = np.array(img2)

            if raw is not None and bin_ is not None:
                gap = 8
                h1, w1 = raw.shape[:2]
                h2, w2 = bin_.shape[:2]
                block_h = max(h1, h2)
                block_w = w1 + gap + w2
                text_block_h = 260
                canvas = np.zeros((block_h + text_block_h, block_w, 3), dtype=np.uint8)
                canvas[:h1, :w1] = raw
                canvas[:h2, w1 + gap:w1 + gap + w2] = bin_
                cv = Image.fromarray(canvas)
                draw = ImageDraw.Draw(cv)
                try:
                    fnt_title = ImageFont.truetype("msyh.ttc", 18)
                    fnt_mono = ImageFont.truetype("consola.ttf", 16)
                except Exception:
                    fnt_title = ImageFont.load_default()
                    fnt_mono = ImageFont.load_default()
                draw.text((10, block_h + 8),
                          f"[{which}] 识别结果: {v if v is not None else 'None'}   质量分: {info.get('quality_score')}   方向: {info.get('inverse_used')}   ROI尺寸: {info.get('roi_shape')}",
                          fill=(0, 255, 0), font=fnt_title)
                lines = []
                for i, alt in enumerate(info.get("alt_results", [])):
                    lines.append(f"  Route {i}: inv={alt['inverse']}  value={alt['value']}  "
                                 f"digits={alt['digits']}  quality={alt['quality']}  boxes={alt['boxes']}")
                lines.append(f"  逐字预测 (字,置信度,框): {info.get('per_digit')}")
                if "error" in info:
                    lines.append(f"  错误/警告: {info['error']}")
                y0 = block_h + 40
                for ln in lines:
                    draw.text((10, y0), ln, fill=(255, 255, 255), font=fnt_mono)
                    y0 += 24
                canvas = np.array(cv)
                debug_img_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                              f"debug_roi_{which}.png")
                Image.fromarray(canvas).save(debug_img_path)
                if bin_ is not None:
                    Image.fromarray(bin_).save(debug_img_path.replace(".png", "_binary.png"))
                saved_msg = f"诊断图已保存到:\n{debug_img_path}\n请打开查看。如果切字框不对，说明 ROI 框不准或 inverse 方向错。\n\n"
            else:
                debug_img_path = None
                saved_msg = ""
            return debug_img_path, saved_msg
        except Exception as ee:
            return None, f"(生成诊断图失败: {ee})\n\n"

    def _test_roi(self, which):
        roi = self._get_roi(which)
        if not roi:
            messagebox.showinfo("提示", f"请先选择 {which} 区")
            return
        inv = self._inv_value()
        try:
            v, info = screen_ocr.recognize_int(roi, inverse=inv, debug=True)
        except Exception as e:
            messagebox.showerror("识别失败",
                                 f"截图或识别库异常: {e}\n请确认 numpy/Pillow 已安装")
            return

        debug_img_path, saved_msg = self._make_debug_image(which, v, info)

        result_text = (
            f"{which} 区识别: {v if v is not None else '未识别'}\n"
            f"  质量分: {info.get('quality_score')}   实际采用方向: {info.get('inverse_used')}\n"
            f"  逐字: {info.get('per_digit')}\n"
            f"  两路对比:\n"
        )
        for alt in info.get("alt_results", []):
            result_text += (f"    inv={alt['inverse']}  数字={alt['digits']}→{alt['value']}  "
                            f"质量={alt['quality']}  框数={alt['boxes']}\n")
        if "error" in info:
            result_text += f"  警告: {info['error']}\n"
        result_text += "\n" + saved_msg
        messagebox.showinfo("识别诊断", result_text)

    def _sample_current_digits(self):
        """采集 A+B 两区当前截图里的每个数字，让用户逐张标注 0-9，保存为 USER_TEMPLATES.npy。"""
        if not self.roi_a or not self.roi_b:
            messagebox.showinfo("提示", "请先选择 A 区 和 B 区，保证两区里出现了你要识别的数字。")
            return
        inv = self._inv_value()
        import numpy as np
        try:
            picks = []
            for which, roi in (("A", self.roi_a), ("B", self.roi_b)):
                v, info = screen_ocr.recognize_int(roi, inverse=inv, debug=True)
                boxes = info.get("boxes") or []
                if not boxes:
                    continue
                inv_used = bool(info.get("inverse_used", False))
                roi_img = screen_ocr.grab_region(*roi)
                roi_img = screen_ocr._contrast_stretch(roi_img, low_p=1, high_p=99)
                bin1 = screen_ocr.binarize(roi_img, inverse=inv_used)
                bin1, _ = screen_ocr._strip_blank_borders(bin1)
                for (xl, xr, yt, yb) in boxes:
                    if xl >= bin1.shape[1] or xr > bin1.shape[1] or yt >= bin1.shape[0] or yb > bin1.shape[0]:
                        continue
                    if xr <= xl or yb <= yt:
                        continue
                    patch = bin1[yt:yb, xl:xr]
                    if patch.size == 0:
                        continue
                    normed = screen_ocr._norm_char(patch)
                    picks.append(normed.astype(np.uint8))
        except Exception as e:
            messagebox.showerror("采集失败", f"截图时出错: {e}")
            return
        if not picks:
            messagebox.showinfo("采集失败",
                                "当前 A/B 区没切到任何数字。\n请先把 A/B 区对准有数字的位置，再点采集。")
            return
        H, W = screen_ocr._DIGIT_SIZE[1], screen_ocr._DIGIT_SIZE[0]
        user = None
        try:
            arr = np.load(screen_ocr._USER_TEMPLATES_PATH)
            if arr.ndim == 3 and arr.shape[0] == 10:
                user = np.zeros((10, H, W), dtype=np.uint8)
                for i in range(10):
                    user[i] = screen_ocr._nn_resize(arr[i].astype(np.uint8), W, H)
        except Exception:
            user = None
        if user is None:
            user = np.zeros((10, H, W), dtype=np.uint8)
        try:
            from PIL import Image, ImageTk
        except Exception:
            messagebox.showerror("依赖缺失", "需要 Pillow 才能显示模板预览。")
            return
        dlg = tk.Toplevel(self.root)
        dlg.title(f"采集自定义数字模板（共 {len(picks)} 张）")
        dlg.geometry("420x560")
        dlg.transient(self.root)
        dlg.grab_set()
        idx_state = [0]
        photo_holder = {"img": None}

        tk.Label(dlg, text=f"下方是从 A/B 区切到的第 1 张二值图，请选择它实际是数字 0-9 的哪一个：",
                 wraplength=380).pack(padx=10, pady=10)
        img_lbl = tk.Label(dlg, text="")
        img_lbl.pack(pady=6)
        progress_lbl = tk.Label(dlg, text="", fg="gray")
        progress_lbl.pack()
        already_lbl = tk.Label(dlg, text="", fg="#2E7D32")
        already_lbl.pack()

        buttons_row = tk.Frame(dlg)
        buttons_row.pack(pady=6)

        def _preview_for_slot(d):
            if int(user[d].sum()) < 2:
                return None
            return user[d]

        def _render():
            i = idx_state[0]
            patch = picks[i]
            big = patch.repeat(8, axis=0).repeat(8, axis=1) * 255
            from PIL import Image as PImage, ImageDraw
            pi = PImage.fromarray(big.astype(np.uint8))
            draw = ImageDraw.Draw(pi)
            try:
                fn = ImageDraw.ImageFont.truetype("msyh.ttc", 16)
            except Exception:
                fn = ImageDraw.ImageFont.load_default()
            draw.text((2, 2), f"#{i+1}/{len(picks)}", fill=200, font=fn)
            photo = ImageTk.PhotoImage(pi)
            photo_holder["img"] = photo
            img_lbl.config(image=photo, width=pi.width, height=pi.height)
            progress_lbl.config(text=f"第 {i+1} / {len(picks)} 张；可按 ESC 跳过")
            filled = [str(d) for d in range(10) if int(user[d].sum()) >= 2]
            already_lbl.config(text=f"已采集槽位: {' '.join(filled) if filled else '(空)'}")

        def _pick_slot(d):
            i = idx_state[0]
            user[d] = picks[i]
            if i + 1 < len(picks):
                idx_state[0] = i + 1
                _render()
            else:
                _finish()

        def _skip():
            i = idx_state[0]
            if i + 1 < len(picks):
                idx_state[0] = i + 1
                _render()
            else:
                _finish()

        def _finish():
            if int(user.sum()) < 1:
                if messagebox.askyesno("未采集", "你没有标注任何一张图，确定要放弃吗？"):
                    dlg.destroy()
                return
            ok = screen_ocr.save_user_templates(user)
            if ok:
                loaded = screen_ocr.load_user_templates()
                messagebox.showinfo(
                    "采集完成",
                    f"自定义模板已保存到 USER_TEMPLATES.npy\n"
                    f"已加载成功: {loaded}\n"
                    f"之后识别时会优先用这套模板，命中率会大幅提升。\n\n"
                    f"想重新采集，再点一次本按钮即可（会覆盖旧的）。")
            else:
                messagebox.showerror("保存失败", "保存 USER_TEMPLATES.npy 失败，检查写权限。")
            dlg.destroy()

        for r in range(2):
            row = tk.Frame(buttons_row)
            row.pack()
            for c in range(5):
                d = r * 5 + c
                tk.Button(row, text=str(d), width=5,
                          command=lambda d=d: _pick_slot(d)).pack(side="left", padx=4, pady=3)
        tk.Button(buttons_row, text="跳过这张", width=10, command=_skip).pack(side="left", padx=6)
        tk.Button(buttons_row, text="保存并结束", width=12, bg="#FF9800", fg="white",
                  command=_finish).pack(side="left", padx=6)

        def _on_esc(_e):
            _skip()

        dlg.bind("<Escape>", _on_esc)
        _render()
        dlg.wait_window()

    def _save_settings(self):
        """持久化 UI 设置到 settings.json，启动时恢复。"""
        try:
            data = {
                "speed": float(self.speed_var.get()),
                "step_size": int(self.step_size_var.get()),
                "countdown": int(self.countdown_var.get()),
                "traj_interval": float(self.traj_interval_var.get()),
                "record_interval": int(self.record_interval_var.get()),
                "record_countdown": int(self.record_countdown_var.get()),
                "record_stop_key": str(self.record_stop_key_var.get()),
                "trace": bool(self.trace_var.get()),
                "trace_color": str(self.trace_color_var.get()),
                "loop": bool(self.loop_var.get()),
                "humanize": bool(self.humanize_var.get()),
                "smooth": bool(self.smooth_var.get()),
                "smooth_level": int(self.smooth_level_var.get()),
                "draw_order": str(self.order_var.get()),
                "trace_width": int(self.trace_width_var.get()),
                "trace_mark": bool(self.trace_mark_var.get()),
                "mad_dog": bool(self.mad_dog_var.get()),
            }
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            log.debug("ignored error", exc_info=True)

    def _load_settings(self):
        """从 settings.json 恢复 UI 设置。"""
        if not os.path.exists(SETTINGS_FILE):
            return
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            if d.get("speed") is not None:
                self.speed_var.set(float(d["speed"]))
            if d.get("step_size") is not None:
                self.step_size_var.set(int(d["step_size"]))
            if d.get("countdown") is not None:
                self.countdown_var.set(int(d["countdown"]))
            if d.get("traj_interval") is not None:
                self.traj_interval_var.set(float(d["traj_interval"]))
            if d.get("record_interval") is not None:
                self.record_interval_var.set(int(d["record_interval"]))
            if d.get("record_countdown") is not None:
                self.record_countdown_var.set(int(d["record_countdown"]))
            if d.get("record_stop_key"):
                self.record_stop_key_var.set(str(d["record_stop_key"]))
            if d.get("trace") is not None:
                self.trace_var.set(bool(d["trace"]))
            if d.get("trace_color"):
                self.trace_color_var.set(str(d["trace_color"]))
            if d.get("loop") is not None:
                self.loop_var.set(bool(d["loop"]))
            if d.get("humanize") is not None:
                self.humanize_var.set(bool(d["humanize"]))
            if d.get("smooth") is not None:
                self.smooth_var.set(bool(d["smooth"]))
            if d.get("smooth_level") is not None:
                self.smooth_level_var.set(int(d["smooth_level"]))
            if d.get("draw_order"):
                self.order_var.set(str(d["draw_order"]))
            if d.get("trace_width") is not None:
                self.trace_width_var.set(int(d["trace_width"]))
            if d.get("trace_mark") is not None:
                self.trace_mark_var.set(bool(d["trace_mark"]))
            if d.get("mad_dog") is not None:
                self.mad_dog_var.set(bool(d["mad_dog"]))
        except Exception:
            log.debug("ignored error", exc_info=True)

    def _save_auto_rule(self):
        try:
            data = {
                "roi_a": list(self.roi_a) if self.roi_a else None,
                "roi_b": list(self.roi_b) if self.roi_b else None,
                "cmp": self.auto_cmp_var.get(),
                "inverse_mode": self.auto_inv_var.get(),
                "interval": float(self.auto_interval_var.get()),
                "jump_detect": bool(self.auto_jump_detect_var.get()),
                "max_draw_rate": int(self.auto_max_draw_rate_var.get()),
                "hide_digits": bool(self.auto_hide_digits_var.get()),
                "target": self.auto_target_var.get(),
                "else_target": self.auto_else_var.get(),
            }
            with open(AUTO_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            log.debug("ignored error", exc_info=True)

    def _load_auto_rule(self):
        if not os.path.exists(AUTO_FILE):
            return
        try:
            with open(AUTO_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            for k in self._ROI_KEYS:
                raw = d.get(f"roi_{k.lower()}")
                if raw and len(raw) == 4:
                    r = tuple(int(x) for x in raw)
                    self._set_roi(k, r)
                    self._get_roi_var(k).set(self._roi_repr(r))
            if d.get("cmp"):
                self.auto_cmp_var.set(d["cmp"])
            inv_mode = d.get("inverse_mode")
            if inv_mode in ("light", "dark", "auto"):
                self.auto_inv_var.set(inv_mode)
            elif "inverse" in d:
                self.auto_inv_var.set("dark" if bool(d["inverse"]) else "light")
            if d.get("interval") is not None:
                self.auto_interval_var.set(float(d["interval"]))
            if d.get("jump_detect") is not None:
                self.auto_jump_detect_var.set(bool(d["jump_detect"]))
            if d.get("max_draw_rate") is not None:
                self.auto_max_draw_rate_var.set(max(1, int(d["max_draw_rate"])))
            if d.get("hide_digits") is not None:
                self.auto_hide_digits_var.set(bool(d["hide_digits"]))
            if d.get("target"):
                self.auto_target_var.set(d["target"])
            if d.get("else_target"):
                self.auto_else_var.set(d["else_target"])
        except Exception:
            log.debug("ignored error", exc_info=True)

    # ---- 比较条件 ----
    _CMP_OPS = {
        "A > B": lambda a, b: a > b,
        "A < B": lambda a, b: a < b,
        "A = B": lambda a, b: a == b,
        "A ≠ B": lambda a, b: a != b,
        "A ≥ B": lambda a, b: a >= b,
        "A ≤ B": lambda a, b: a <= b,
    }

    def _evaluate_cmp(self, a, b):
        fn = self._CMP_OPS.get(self.auto_cmp_var.get())
        return bool(fn(a, b)) if fn else False

    # ---- 启停 ----
    def _toggle_auto(self):
        if self.auto_running:
            self._stop_auto()
        else:
            self._start_auto()

    def _start_auto(self):
        if not self.roi_a or not self.roi_b:
            messagebox.showwarning("提示", "请先选择 A 区和 B 区")
            return
        if self.draw_thread and self.draw_thread.is_alive():
            messagebox.showwarning("提示", "正在绘制中，请先停止")
            return
        if self.auto_running:
            return
        self._save_auto_rule()
        # 清除上次的停止标志，否则 _run_sequence_sync 会立即返回
        self.stop_flag.clear()
        self.auto_stop_event.clear()
        self.auto_running = True
        self.auto_start_btn.config(text="停止自动识别", bg="#f44336")
        self._show_region_highlight()
        self.auto_thread = threading.Thread(target=self._auto_worker, daemon=True)
        self.auto_thread.start()
        self._set_status("自动识别已启动，按停止键/Esc 或点按钮停止")
        log.info("Auto mode started")

    def _stop_auto(self):
        if not self.auto_running:
            return
        self.auto_running = False
        self.auto_stop_event.set()
        self.auto_start_btn.config(text="开始自动识别", bg="#FF9800")
        self._close_region_highlight()
        try:
            self.countdown_display_var.set("")
        except Exception:
            log.debug("ignored error", exc_info=True)
        self._stop_drawing()
        log.info("Auto mode stopped")

    def _auto_target_trajectories(self):
        return self._resolve_auto_target(self.auto_target_var.get())

    def _auto_else_trajectories(self):
        return self._resolve_auto_target(self.auto_else_var.get())

    def _resolve_auto_target(self, value):
        if not value or value == "不执行":
            return None
        if value == "全部轨迹":
            return list(self.trajectories) if self.trajectories else None
        for t in self.trajectories:
            if t["name"] == value:
                return [t]
        return None

    # ---- 自动识别循环的常量 ----
    _AUTO_REDRAW_GAP = 0.5   # 无论新题还是同题，至少隔 0.5s 才画
    _AUTO_STABLE_N = 1
    _AUTO_STABLE_N_LOW_Q = 1

    def _auto_stop_vk(self):
        try:
            stop_key_name = str(self.record_stop_key_var.get())
        except Exception:
            stop_key_name = "F8"
        return mc.RECORD_STOP_VK.get(stop_key_name, mc.VK_F8), stop_key_name

    def _auto_countdown(self, stop_vk):
        """在子线程执行倒计时。返回 True 表示继续，False 表示被取消。"""
        if self._is_mad():
            return not self.auto_stop_event.is_set()
        try:
            seconds = int(self.countdown_var.get())
        except Exception:
            seconds = 0
        for i in range(seconds, 0, -1):
            if self.auto_stop_event.is_set():
                self._ui_after(0, lambda: (
                    self._set_status("自动识别已取消"),
                    self.countdown_display_var.set("")))
                self._ui_after(0, self._stop_auto)
                return False
            self._ui_after(0, lambda i=i: (
                self._set_status(f"自动识别倒计时：{i} 秒后开始...按停止键/Esc 取消"),
                self.countdown_display_var.set(f"AUTO {i}")))
            if mc.wait_for_key_press(stop_vk, 1.0, step=0.05,
                                     stop_flag=self.auto_stop_event, escape=True):
                self._ui_after(0, lambda: (
                    self._set_status("自动识别已取消"),
                    self.countdown_display_var.set("")))
                self._ui_after(0, self._stop_auto)
                return False
        self._ui_after(0, lambda: self.countdown_display_var.set(""))
        if self.auto_stop_event.is_set():
            self._ui_after(0, lambda: self._set_status("自动识别已取消"))
            self._ui_after(0, self._stop_auto)
            return False
        return True

    @staticmethod
    def _auto_init_state():
        st = dict(draw_gen=0, last_drawn_key=None, last_exec_time=0.0,
                  draw_timestamps=deque())
        for k in "ab":
            st[f"stable_{k}_count"] = 0
            st[f"last_raw_{k}"] = None
            st[f"locked_{k}"] = None
            st[f"locked_q{k}"] = 0.0
            st[f"committed_{k}"] = None
        return st

    def _is_mad(self):
        """疯狗模式：取消所有等待，能多快就多快。"""
        try:
            return bool(self.mad_dog_var.get())
        except Exception:
            return False

    def _auto_interval(self):
        if self._is_mad():
            return 0.01
        try:
            return max(0.1, float(self.auto_interval_var.get()))
        except Exception:
            return 0.1

    def _auto_wait_gap(self, interval, t0):
        """本轮剩余等待时长。疯狗模式只保留最小的停止响应间隔。"""
        floor = 0.001 if self._is_mad() else 0.05
        return max(floor, interval - (time.time() - t0))

    def _auto_cmp_text(self):
        try:
            return str(self.auto_cmp_var.get())
        except Exception:
            return "A > B"

    @staticmethod
    def _auto_quality(info):
        try:
            return max(0.0, float(info.get("quality_score", 0.0)))
        except Exception:
            return 0.0

    @staticmethod
    def _safe_set_last_var(var, text):
        try:
            var.set(text)
        except Exception:
            log.debug("ignored error", exc_info=True)

    # ---- 跳题检测等待 ----
    def _auto_wait_with_jump_detect(self, interval, t0, st, inv):
        """分段等待 interval，每小段 OCR 一次检测是否跳题。

        返回值：
          True  → auto_stop_event 被置位，调用者应退出
          False → 正常等待结束
          "jump" → 检测到跳题，调用者应立即进入下一轮

        当 auto_jump_detect_var 关闭或疯狗模式时，回退到简单等待。
        """
        # 开关关闭 → 直接回退到普通等待
        if not self.auto_jump_detect_var.get():
            if self.auto_stop_event.wait(self._auto_wait_gap(interval, t0)):
                return True
            return False

        # 疯狗模式已在下面 floor 分支处理，不做跳题检测
        floor = 0.001 if self._is_mad() else 0.05
        remaining = max(floor, interval - (time.time() - t0))
        if remaining <= floor:
            # 剩余时间太短，不做跳题检测
            if self.auto_stop_event.wait(remaining):
                return True
            return False

        chunk = 0.05        # 每 50ms 片一次
        settle = 0.05       # 检测到变化后再等一小片让数字稳定

        while remaining > 0:
            this = min(chunk, remaining)
            if self.auto_stop_event.wait(this):
                return True
            remaining -= this

            # 疯狗模式不做跳题检测（已经够快了）
            if self._is_mad():
                continue

            # 快速 OCR 检测跳题（只看 A/B 变不变）
            try:
                roi_list = [self._get_roi(k) for k in self._ROI_KEYS]
                results = screen_ocr.recognize_regions(
                    roi_list, inverse=inv, fast=True)
                a2 = results[0][0] if results[0] else None
                b2 = results[1][0] if results[1] else None
            except Exception:
                continue

            ca, cb = st["committed_a"], st["committed_b"]
            # 两侧任一数字变了（且新值非 None），视为跳题
            if ((a2 is not None and a2 != ca) or
                    (b2 is not None and b2 != cb)):
                log.info("jump detected: committed=(%s,%s) raw_now=(%s,%s)",
                         ca, cb, a2, b2)
                # 给一个 settling 小延时，避免 OCR 到过渡帧
                if self.auto_stop_event.wait(settle):
                    return True
                return "jump"

        return False

    def _auto_update_locks(self, region_results, st):
        """根据原始识别值更新稳定性计数与锁定值（A/B 通用）。
        region_results: list[(value, info) | None]，与 self._ROI_KEYS 对齐。
        锁定时保留该值出现过的最高质量分，避免低质量帧覆盖已有锁定。"""
        if self._is_mad():
            stable_n = stable_n_low = 1
        else:
            stable_n = self._AUTO_STABLE_N
            stable_n_low = self._AUTO_STABLE_N_LOW_Q
        for i, k in enumerate(self._ROI_KEYS):
            roi = self._get_roi(k)
            if roi is None:
                continue   # 未选区域跳过
            r = region_results[i] if i < len(region_results) else None
            if r is None:
                continue
            v, info = r
            q = self._auto_quality(info)
            lk = k.lower()
            prev = st[f"last_raw_{lk}"]
            if v == prev and v is not None:
                st[f"stable_{lk}_count"] += 1
            else:
                st[f"stable_{lk}_count"] = 1 if v is not None else 0
            st[f"last_raw_{lk}"] = v
            if v is not None:
                lock_key = f"locked_{lk}"
                lq_key = f"locked_q{lk}"
                if st[lock_key] is None or st[lock_key] == v:
                    need = stable_n
                else:
                    ratio = (q + 1e-6) / (st[lq_key] + 1e-6)
                    need = stable_n if ratio >= 0.75 else stable_n_low
                if st[f"stable_{lk}_count"] >= need:
                    st[lock_key] = v
                    st[lq_key] = max(st[lq_key], q)

    def _auto_update_commit(self, st, now):
        """locked 值直接提交为 committed。A/B 变化会 +1 draw_gen。"""
        changed_ab = False
        for k in self._ROI_KEYS:
            lk = f"locked_{k.lower()}"
            ck = f"committed_{k.lower()}"
            if st[lk] is None:
                continue
            if st[ck] != st[lk]:
                st[ck] = st[lk]
                if k in ("A", "B"):
                    changed_ab = True
        if changed_ab:
            st["draw_gen"] += 1

    def _auto_update_display(self, region_results, st):
        hide_digits = bool(self.auto_hide_digits_var.get())
        parts = []
        for i, k in enumerate(self._ROI_KEYS):
            roi = self._get_roi(k)
            if roi is None:
                continue
            r = region_results[i] if i < len(region_results) else None
            lk = k.lower()
            if hide_digits:
                txt = f"{k}=隐藏"
            else:
                raw_v = r[0] if r else None
                q = self._auto_quality(r[1]) if r else 0.0
                com_v = st[f"committed_{lk}"]
                s_raw = str(raw_v) if raw_v is not None else "?"
                s_com = str(com_v) if com_v is not None else "?"
                txt = f"{k}={s_raw}/{s_com}(Q={q:.1f})"
            parts.append(txt)
        head = "  ".join(parts) if parts else "—"
        # 当前窗口内 draw 速率
        now = time.time()
        ts = st["draw_timestamps"]
        while ts and now - ts[0] >= 1.0:
            ts.popleft()
        rate = len(ts)
        extra = f"  [{rate}条/秒]" if rate else ""
        for i, k in enumerate(self._ROI_KEYS):
            roi = self._get_roi(k)
            if roi is None:
                continue
            r = region_results[i] if i < len(region_results) else None
            if r and r[1].get("error"):
                extra += f"  {k}[{r[1]['error']}]"
        self._ui_after(0, lambda: self._safe_set_last_var(
            self.auto_last_var,
            f"{head}{extra}  代数={st['draw_gen']}"))

    def _auto_rate_limit_ok(self, st, now):
        """跳题检测开启时的滑动窗口限速（1 秒内不超过 auto_max_draw_rate_var 次）。
        关闭或疯狗模式时始终放行。"""
        if self._is_mad() or not self.auto_jump_detect_var.get():
            return True
        try:
            max_rate = max(1, int(self.auto_max_draw_rate_var.get()))
        except Exception:
            max_rate = 3
        ts = st["draw_timestamps"]
        # 先清掉 1 秒外的旧记录
        while ts and now - ts[0] >= 1.0:
            ts.popleft()
        if len(ts) >= max_rate:
            log.debug("rate limit: %d/%d draws in last 1s, skip", len(ts), max_rate)
            return False
        return True

    def _auto_try_draw(self, st, now, cmp_text):
        """评估比较条件，命中则执行 if 轨迹，否则执行 else 轨迹。

        两种情况放行：
        1. 新题：cur_key != last_drawn_key → 立刻画
        2. 同一组数字：距上次绘制 >= _AUTO_REDRAW_GAP → 允许重画
        """
        try:
            hit = self._evaluate_cmp(st["committed_a"], st["committed_b"])
        except Exception:
            hit = False
        cur_key = (st["committed_a"], st["committed_b"], hit)
        branch = "if" if hit else "else"
        trajectories = self._auto_target_trajectories() if hit else self._auto_else_trajectories()
        target_var = self.auto_target_var if hit else self.auto_else_var

        is_new = cur_key != st["last_drawn_key"]
        gap = 0.0 if self._is_mad() else self._AUTO_REDRAW_GAP
        # 跳题检测开启时，新题绕过冷却立即绘制；关闭时始终遵守冷却
        bypass = is_new and self.auto_jump_detect_var.get()
        time_ok = bypass or (now - st["last_exec_time"] >= gap)
        rate_ok = self._auto_rate_limit_ok(st, now)
        if trajectories and time_ok and rate_ok:
            st["last_drawn_key"] = cur_key
            st["last_exec_time"] = now
            st["draw_timestamps"].append(now)
            log.info("[%s] draw A=%s B=%s gen=%d %s",
                     branch, st["committed_a"], st["committed_b"], st["draw_gen"],
                     "new" if is_new else "redraw")
            self._ui_after(0, lambda: self._set_status(
                f"[{branch}] {cmp_text} {'命中' if hit else '未命中'}（A={st['committed_a']}, B={st['committed_b']}），执行轨迹"))
            try:
                self._run_sequence_sync(trajectories)
            except Exception as ee:
                log.error("[%s] draw exception: %s", branch, ee)
                self._ui_after(0, lambda ee=ee: self._set_status(
                    f"[{branch}] 绘制异常: {ee}"))
        else:
            if not trajectories:
                log.debug("[%s] no trajectories (target=%s)", branch, target_var.get())
            elif not rate_ok:
                log.debug("[%s] rate limited, skip", branch)
            elif not time_ok:
                log.debug("[%s] cooldown %.2fs", branch,
                          gap - (now - st["last_exec_time"]))

    def _auto_worker(self):
        stop_vk, _ = self._auto_stop_vk()
        mc.consume_key_state(stop_vk)
        mc.consume_key_state(mc.VK_ESCAPE)

        if not self._auto_countdown(stop_vk):
            return
        self._ui_after(0, lambda: self._set_status("自动识别已启动，按停止键/Esc 或点按钮停止"))

        st = self._auto_init_state()
        cmp_text = self._auto_cmp_text()

        _loop_iter = 0
        while not self.auto_stop_event.is_set():
            _loop_iter += 1
            interval = self._auto_interval()
            inv = self._inv_value()
            cmp_text = self._auto_cmp_text()

            if mc.was_key_pressed(stop_vk) or mc.was_escape_pressed():
                log.warning("iter=%d: stop key detected, exiting auto_worker", _loop_iter)
                self._ui_after(0, self._stop_auto)
                return

            t0 = time.time()
            try:
                roi_list = [self._get_roi(k) for k in self._ROI_KEYS]
                results = screen_ocr.recognize_regions(
                    roi_list, inverse=inv, fast=True)
            except Exception as e:
                self._ui_after(0, lambda e=e: self._set_status(f"识别异常: {e}"))
                if self.auto_stop_event.wait(self._auto_wait_gap(interval, t0)):
                    return
                continue

            self._auto_update_locks(results, st)
            now = time.time()
            self._auto_update_commit(st, now)
            self._auto_update_display(results, st)

            if st["committed_a"] is None or st["committed_b"] is None:
                if self.auto_stop_event.wait(self._auto_wait_gap(interval, t0)):
                    return
                continue

            self._auto_try_draw(st, now, cmp_text)

            wait_result = self._auto_wait_with_jump_detect(interval, t0, st, inv)
            if wait_result is True:
                log.info("iter=%d: auto_stop_event set, exiting", _loop_iter)
                return
            if wait_result == "jump":
                log.info("iter=%d: jump detected, skipping wait", _loop_iter)
                # 跳题时立刻重置绘制冷却时间，让下一轮能立即画
                st["last_exec_time"] = 0.0
                continue
            # 从 results 里取 A/B 原始值做 debug log
            a_raw = results[0][0] if results[0] else None
            b_raw = results[1][0] if results[1] else None
            log.debug("iter=%d: A=%s B=%s committed=(%s,%s) locked=(%s,%s) "
                      "stable=(%d,%d) draw_gen=%d",
                      _loop_iter, a_raw, b_raw,
                      st["committed_a"], st["committed_b"],
                      st["locked_a"], st["locked_b"],
                      st["stable_a_count"], st["stable_b_count"],
                      st["draw_gen"])
