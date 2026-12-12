"""测试实际鼠标移动和 mouse_controller 功能。"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import mouse_controller as mc

print("1. 测试 get_cursor_pos / set_cursor_pos ...")
x, y = mc.get_cursor_pos()
print(f"   当前鼠标位置: ({x}, {y})")

print("2. 测试 draw_path 小轨迹 (100,100)->(300,100)->(300,300) ...")
pts = [(100, 100), (300, 100), (300, 300)]
ok = mc.draw_path(pts, step_interval=0.002, step_size=10, humanize=False)
print(f"   draw_path 返回: {ok}")
time.sleep(0.3)
nx, ny = mc.get_cursor_pos()
print(f"   绘制后鼠标位置: ({nx}, {ny})")
if abs(nx - 300) < 5 and abs(ny - 300) < 5:
    print("   ✓ 鼠标移动成功")
else:
    print("   ✗ 鼠标未到目标位置")

print("3. 测试 ensure_dpi_aware ...")
print(f"   DPI aware: {mc.ensure_dpi_aware()}")

print("4. 测试屏幕尺寸 ...")
print(f"   屏幕尺寸: {mc.get_screen_size()}")

print("\nDone.")
