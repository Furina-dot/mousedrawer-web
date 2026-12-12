"""无头渲染验证：实例化 app 并完整截图（浅色 / 暗色）。

用法：python preview/shot.py [light|dark]
"""
import sys
import os
import time
import tkinter as tk

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT = os.path.dirname(_HERE)
sys.path.insert(0, _PROJECT)

import main

THEME = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in ("light", "dark") \
    else "light"
main.apply_theme(THEME)

# 可选第二参数指定窗口尺寸，如 800x700，用于验证窄屏响应式布局
GEOM = None
if len(sys.argv) > 2 and "x" in sys.argv[2]:
    GEOM = sys.argv[2]
SUFFIX = "" if GEOM is None else "_" + GEOM.replace("x", "x")


def main_shot():
    root = tk.Tk()
    root.attributes("-alpha", 1.0)
    root.update_idletasks()

    app = main.MouseDrawerApp(root)
    try:
        app.roi_a_var.set("x=120,y=80,w=90,h=40")
        app.roi_b_var.set("x=320,y=80,w=90,h=40")
        app.auto_last_var.set("A=128  B=96  -> 走轨迹 A")
        app.points_text.insert("1.0", "100,100\n260,140\n420,200\n540,320\n")
        app._refresh_list()
        app.speed_var.set(2.0)
    except Exception as e:
        print("sample-data warn:", e)

    root.deiconify()
    if GEOM:
        root.geometry(GEOM)
    root.lift()
    root.focus_force()
    root.update()
    root.update_idletasks()
    time.sleep(0.8)

    def grab(name):
        x = root.winfo_rootx()
        y = root.winfo_rooty()
        w = root.winfo_width()
        h = root.winfo_height()
        try:
            from PIL import ImageGrab
            img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            out = os.path.join(_HERE, name)
            img.save(out)
            print("saved:", out, img.size)
        except Exception as e:
            print("grab failed:", e)

    grab("ui_preview_%s%s.png" % (THEME, SUFFIX))
    try:
        app._body_canvas.yview_moveto(0.42)
        root.update()
        time.sleep(0.5)
        grab("ui_preview_%s_mid.png" % THEME)
    except Exception as e:
        print("scroll grab skipped:", e)

    root.destroy()


if __name__ == "__main__":
    main_shot()
