"""测试脚本：创建 app 并模拟按钮点击，捕获异常。"""
import sys
import os
import traceback
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import main

def test():
    root = tk.Tk()
    root.withdraw()  # 隐藏窗口

    app = main.MouseDrawerApp(root)

    # 测试各个按钮回调
    tests = [
        ("_clear_points", lambda: app._clear_points()),
        ("_start_drawing(空)", lambda: app._start_drawing()),
        ("_toggle_record", lambda: app._toggle_record()),
        ("_toggle_auto", lambda: app._toggle_auto()),
        ("_save_trajectory(空)", lambda: app._save_trajectory()),
        ("_refresh_list", lambda: app._refresh_list()),
    ]

    for name, fn in tests:
        try:
            fn()
            print(f"  OK   {name}")
        except Exception as e:
            print(f"  FAIL {name}: {type(e).__name__}: {e}")
            traceback.print_exc()

    # 测试 _collect_points
    app.points_text.insert("1.0", "100,100\n200,200\n")
    pts = app._collect_points()
    print(f"  _collect_points: {pts}")

    root.destroy()
    print("\nAll tests done.")

if __name__ == "__main__":
    test()
