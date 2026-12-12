# -*- coding: utf-8 -*-
"""生成软件图标（多尺寸 ICO）和 PyInstaller 版本资源文件 version_info.txt。"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lib"))
from PIL import Image, ImageDraw

APP_NAME      = "鼠标路线绘制器"
APP_EXE_NAME  = "鼠标点击器.exe"
COMPANY       = "MouseDrawer Studio"
VERSION       = "2.0.1.0"
VERSION_DOT   = "2.0.1"
COPYRIGHT     = "Copyright (c) 2026 MouseDrawer. All rights reserved."
DESCRIPTION   = "鼠标轨迹录制/回放/自动识别绘制工具"
TRADEMARKS    = ""
LANG_ID       = "0804"  # 中文-简体
CHARSET       = "04B0"  # 1200 = Unicode; 04B0 = 简体中文 GB2312
PRODUCT_NAME  = "MouseDrawer"

OUT_DIR = os.path.join(os.path.dirname(__file__), "assets")
os.makedirs(OUT_DIR, exist_ok=True)

# ---------------- 1) 生成 512x512 图标 PNG ----------------
SIZE = 512
img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
# 外圈光晕
cx, cy, r = SIZE // 2, SIZE // 2, SIZE // 2 - 48
for i in range(r):
    t = i / r
    alpha = int(255 * (1 - t) ** 0.55)
    # 蓝色径向渐变
    R = int(17  + (60  - 17)  * t)
    G = int(110 + (180 - 110) * t)
    B = int(230 + (255 - 230) * t)
    d.ellipse([cx-(r-i), cy-(r-i), cx+(r-i), cy+(r-i)], fill=(R, G, B, alpha))
# 内圈亮圆
inner = int(r * 0.82)
d.ellipse([cx-inner, cy-inner, cx+inner, cy+inner], fill=(41, 150, 255, 255))

# 白色鼠标指针
pointer = [
    (cx-60, cy-120), (cx+20, cy+10), (cx-10, cy+10),
    (cx-10, cy+70), (cx-55, cy+25), (cx-95, cy+65),
    (cx-125, cy-10), (cx-55, cy-40),
]
d.polygon(pointer, fill=(255, 255, 255, 255))

# 黄色轨迹（从鼠标头弯出）
path_dots = [(cx+25, cy), (cx+100, cy-45), (cx+170, cy-30), (cx+210, cy+25), (cx+215, cy+95)]
for i in range(len(path_dots) - 1):
    d.line([path_dots[i], path_dots[i+1]], fill=(255, 235, 59, 255), width=10)
d.ellipse([cx+12, cy-12, cx+38, cy+14], fill=(255, 235, 59, 255))

png_path = os.path.join(OUT_DIR, "icon512.png")
img.save(png_path)
ico_path = os.path.join(OUT_DIR, "app.ico")
sizes = [(s, s) for s in (16, 32, 48, 64, 128, 256)]
img.save(ico_path, format="ICO", sizes=sizes)
print("OK icon:", ico_path, "sizes=", sizes)

# ---------------- 2) 生成 PyInstaller 版本资源（VS_VERSION_INFO 格式） ----------------
def esc(s):
    return s.replace('"', '\\"')

vi = f"""# UTF-8
#
# 此文件由 build_assets.py 生成，供 PyInstaller --version-file 使用。
#

VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({VERSION.replace(".", ", ")}),
    prodvers=({VERSION.replace(".", ", ")}),
    mask=0x3F,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
    ),
  kids=[
    StringFileInfo(
      [
      StringTable(
        u'{LANG_ID}{CHARSET}',
        [StringStruct(u'CompanyName',      u'{esc(COMPANY)}'),
         StringStruct(u'FileDescription',  u'{esc(DESCRIPTION)}'),
         StringStruct(u'FileVersion',      u'{VERSION_DOT}'),
         StringStruct(u'InternalName',     u'{esc(PRODUCT_NAME)}'),
         StringStruct(u'LegalCopyright',   u'{esc(COPYRIGHT)}'),
         StringStruct(u'LegalTrademarks',  u'{esc(TRADEMARKS)}'),
         StringStruct(u'OriginalFilename', u'{esc(APP_EXE_NAME)}'),
         StringStruct(u'ProductName',      u'{esc(APP_NAME)}'),
         StringStruct(u'ProductVersion',   u'{VERSION_DOT}')])
      ]),
    VarFileInfo([VarStruct(u'Translation', [int('{LANG_ID}', 16), int('{CHARSET}', 16)])])
  ]
)
"""
vi_path = os.path.join(OUT_DIR, "version_info.txt")
with open(vi_path, "w", encoding="utf-8") as f:
    f.write(vi)
print("OK version_info:", vi_path)
print("ALL DONE")
