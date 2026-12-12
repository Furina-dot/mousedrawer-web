"""OCR 模板生成函数。
从 screen_ocr.py 拆出：7 段合成数字 + 多字体内置模板委员会。
"""
import os
import numpy as np
from ocr_state import DIGIT_SIZE as _DIGIT_SIZE
from ocr_preprocess import _norm_char


def _synthetic_digit(d):
    """生成 7 段数码管风格的合成数字模板 (H,W)。"""
    W, H = _DIGIT_SIZE
    M = np.zeros((H, W), dtype=np.uint8)
    T = 2  # 笔划粗细
    X0 = int(W * 0.12)
    X1 = W - 1 - X0
    Y0 = int(H * 0.06)
    YH = H - 1 - Y0
    YM = H // 2
    segs = {
        0: "abcdef",
        1: "bc",
        2: "abged",
        3: "abcdg",
        4: "fgbc",
        5: "afgcd",
        6: "afgcde",
        7: "abc",
        8: "abcdefg",
        9: "abcdfg",
    }
    on = segs[d]

    def _vline(x, y1, y2):
        for t in range(T):
            xx = max(0, min(W - 1, x + t - T // 2))
            M[max(0, y1):min(H, y2 + 1), xx] = 1

    def _hline(y, x1, x2):
        for t in range(T):
            yy = max(0, min(H - 1, y + t - T // 2))
            M[yy, max(0, x1):min(W, x2 + 1)] = 1

    if "a" in on: _hline(Y0, X0, X1)
    if "d" in on: _hline(YH, X0, X1)
    if "g" in on: _hline(YM, X0, X1)
    if "f" in on: _vline(X0, Y0, YM)
    if "b" in on: _vline(X1, Y0, YM)
    if "e" in on: _vline(X0, YM, YH)
    if "c" in on: _vline(X1, YM, YH)
    return M


def _build_builtin_templates():
    """在内存里用 Windows 常见系统字体生成 0-9 模板委员会（多字体融合）。"""
    TW, TH = _DIGIT_SIZE
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        singles = np.stack([_synthetic_digit(d) for d in range(10)], axis=0)
        return singles[:, None, :, :]

    candidate_fonts = [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/Deng.ttf",
        "C:/Windows/Fonts/Dengb.ttf",
        "C:/Windows/Fonts/tahoma.ttf",
        "C:/Windows/Fonts/tahomabd.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/impact.ttf",
        "C:/Windows/Fonts/simsun.ttc",
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/cour.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
    ]
    loaded = []
    for fp in candidate_fonts:
        try:
            if not os.path.exists(fp):
                continue
            loaded.append(ImageFont.truetype(fp, 72))
        except Exception:
            continue
    if not loaded:
        singles = np.stack([_synthetic_digit(d) for d in range(10)], axis=0)
        return singles[:, None, :, :]

    K = len(loaded)
    stacks = np.zeros((10, K, TH, TW), dtype=np.uint8)
    for k, font in enumerate(loaded):
        for d in range(10):
            canvas_w, canvas_h = 200, 220
            best_patch = None
            for bg, fg in [(255, 0), (0, 255)]:
                img = Image.new('L', (canvas_w, canvas_h), bg)
                dd = ImageDraw.Draw(img)
                s = str(d)
                try:
                    bbox = dd.textbbox((0, 0), s, font=font)
                    tw = bbox[2] - bbox[0]
                    th = bbox[3] - bbox[1]
                    ox = (canvas_w - tw) / 2 - bbox[0]
                    oy = (canvas_h - th) / 2 - bbox[1]
                except Exception:
                    ox, oy = canvas_w * 0.2, canvas_h * 0.2
                dd.text((ox, oy), s, fill=fg, font=font)
                arr = np.array(img)
                if bg == 255:
                    bin_arr = (arr < 128).astype(np.uint8)
                else:
                    bin_arr = (arr > 128).astype(np.uint8)
                if int(bin_arr.sum()) >= 8:
                    best_patch = bin_arr
                    break
            if best_patch is None:
                break
            stacks[d, k] = _norm_char(best_patch)
    synth = np.stack([_synthetic_digit(d) for d in range(10)], axis=0)
    synth_e = synth[:, None, :, :]
    return np.concatenate([stacks, synth_e], axis=1)
