"""
屏幕数字识别模块：
1) 截取指定屏幕区域 (left, top, right, bottom)  — 传入的坐标应为"物理像素"
2) 图像二值化 + 连通域切分出单个数字字符
3) 用合成的 0-9 模板做归一化尺寸匹配，返回整数值或 None

依赖：numpy + Pillow（PIL）；截图优先 mss，回退 PIL.ImageGrab。
如果找不到库，启动时会抛出 ImportError，由上层提示用户安装。

注意：
  主程序 Tkinter**不**做全局 DPI 感知（否则 UI 比例崩）。
  为了让 PIL.ImageGrab/mss 用"真实物理像素"裁剪，本模块在截图前会临时打开 DPI 感知。
"""

import ctypes
import os
import sys

# 允许把项目内的 lib/ 作为本地依赖目录（pip install --target lib 时可用）。
# 注意：PyInstaller 打包后（frozen，存在 sys._MEIPASS）numpy/PIL 已经由 PyInstaller
# 作为模块正确收集，不要手动再把 lib 加到 sys.path，否则同一份包会出现两份，造成
# .pyd 加载冲突 / C 扩展找不到 platform 等标准库间接依赖。
_FROZEN = getattr(sys, "frozen", False) or hasattr(sys, "_MEIPASS")
if not _FROZEN:
    _LIB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib")
    if os.path.isdir(_LIB_DIR) and _LIB_DIR not in sys.path:
        sys.path.insert(0, _LIB_DIR)

import numpy as np
from PIL import Image

try:
    import mss
    _HAS_MSS = True
except ImportError:
    _HAS_MSS = False
    from PIL import ImageGrab


# 在 mouse_controller 模块一 import 就声明了 DPI 感知（保证所有 win32 API 物理像素闭环）。
# 这里直接复用 mouse_controller.ensure_dpi_aware()，避免重复实现导致两份 API 调用不一致。
def _ensure_dpi_aware():
    """复用 mouse_controller 的 DPI 声明（幂等），失败不抛出。"""
    try:
        import mouse_controller as _mc
        _mc.ensure_dpi_aware()
    except Exception:
        log.debug("ignored error", exc_info=True)


# ---------- 截图：三种实现，从最高精度到兜底 ----------

_sct = None


def _get_sct():
    global _sct
    if _HAS_MSS and _sct is None:
        _sct = mss.mss()
    return _sct


def _grab_by_bitblt(left, top, w, h):
    """通过 Windows BitBlt API 直接从桌面 DC 复制像素 → numpy RGB。
    这是三种实现里坐标系最精确的一种（完全按物理像素，不依赖 PIL/mss 的 DPI/virtual-screen 边界）。
    返回 None 表示失败，外层会自动回退其他实现。
    """
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        kernel32 = ctypes.windll.kernel32

        SRCCOPY = 0x00CC0020
        DIB_RGB_COLORS = 0
        BI_RGB = 0

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", ctypes.c_uint32),
                ("biWidth", ctypes.c_int32),
                ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32),
                ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32),
            ]

        hdc_screen = user32.GetDC(0)
        if not hdc_screen:
            return None
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        if not hdc_mem:
            user32.ReleaseDC(0, hdc_screen)
            return None
        try:
            bmi = BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.biWidth = int(w)
            # 负值 height = top-down DIB（行顺序和图像一致）
            bmi.biHeight = -int(h)
            bmi.biPlanes = 1
            bmi.biBitCount = 24
            bmi.biCompression = BI_RGB
            bmi.biSizeImage = int((w * 3 + 3) & ~3) * int(h)

            pbits = ctypes.c_void_p()
            hbmp = gdi32.CreateDIBSection(hdc_mem, ctypes.byref(bmi),
                                          DIB_RGB_COLORS, ctypes.byref(pbits), None, 0)
            if not hbmp or not pbits.value:
                return None
            try:
                old = gdi32.SelectObject(hdc_mem, hbmp)
                ok = gdi32.BitBlt(hdc_mem, 0, 0, int(w), int(h),
                                  hdc_screen, int(left), int(top), SRCCOPY)
                if not ok:
                    return None
                stride = (int(w) * 3 + 3) & ~3
                nbytes = stride * int(h)
                buf = (ctypes.c_uint8 * nbytes).from_address(pbits.value)
                arr = np.frombuffer(buf, dtype=np.uint8).reshape(int(h), stride)[:, :int(w) * 3]
                arr = arr.reshape(int(h), int(w), 3).copy()
                # BitBlt 返回 BGR → 转 RGB
                return arr[:, :, ::-1]
            finally:
                try:
                    gdi32.SelectObject(hdc_mem, old)
                except Exception:
                    log.debug("ignored error", exc_info=True)
                try:
                    gdi32.DeleteObject(hbmp)
                except Exception:
                    log.debug("ignored error", exc_info=True)
        finally:
            try:
                gdi32.DeleteDC(hdc_mem)
            except Exception:
                log.debug("ignored error", exc_info=True)
            try:
                user32.ReleaseDC(0, hdc_screen)
            except Exception:
                log.debug("ignored error", exc_info=True)
    except Exception:
        return None


def grab_region(left, top, right, bottom):
    """截取屏幕区域，返回 shape=(H,W,3) 的 numpy RGB 数组。
    参数 (left, top, right, bottom) 必须是"物理像素"。
    尝试顺序：Windows BitBlt（最精确）→ mss → PIL.ImageGrab。
    """
    _ensure_dpi_aware()
    left = int(max(0, left))
    top = int(max(0, top))
    right = int(max(left + 1, right))
    bottom = int(max(top + 1, bottom))
    w = right - left
    h = bottom - top

    arr = _grab_by_bitblt(left, top, w, h)
    if arr is not None and arr.shape[0] == h and arr.shape[1] == w:
        return arr

    if _HAS_MSS:
        try:
            sct = _get_sct()
            shot = sct.grab({"left": left, "top": top, "width": w, "height": h})
            arr = np.array(shot, dtype=np.uint8)
            if arr.ndim == 3 and arr.shape[2] == 4:
                arr = arr[:, :, :3]
            if arr.shape[0] == h and arr.shape[1] == w:
                return arr
        except Exception:
            log.debug("ignored error", exc_info=True)

    img = ImageGrab.grab(bbox=(left, top, right, bottom))
    return np.array(img.convert("RGB"), dtype=np.uint8)


# ---------- 预处理函数（拆至 ocr_preprocess.py，纯函数无状态）----------
from ocr_preprocess import (
    _strip_blank_borders,
    binarize,
    _proj_x,
    _proj_y,
    _split_by_whitespace,
    _trim_vertical,
    split_digits,
    _contrast_stretch,
    _nn_resize,
    _fg_bbox,
    _centroid,
    _norm_char,
    _grid_density,
    _shape_features,
)

# ---------- 模板生成函数（拆至 ocr_templates.py）----------
from ocr_templates import _synthetic_digit, _build_builtin_templates

import logger_util
log = logger_util.get_logger("screen_ocr")


# ---------- 合成 0-9 模板并分类 ----------

_DIGIT_SIZE = (14, 20)  # (W,H) 归一化尺寸
_USER_TEMPLATES_PATH = "USER_TEMPLATES.npy"
_USER_TEMPLATES = None  # shape (10, H, W) uint8 0/1；若提供则优先匹配它
_USER_TEMPLATES_I32 = None  # 缓存的 int32 版本，避免反复 astype
# 识别输出只允许 0..5 这 6 个数字（炸鱼场景：A/B 两区各自只会出现 0 到 5 的数字）
# 注意：不是把识别结果硬 clip 到 5（会破坏 0..5 之间的区分度），而是在 argmax 时仅在 0..5 里选最大的。
_DIGIT_CAP = 6  # 候选集 = range(_DIGIT_CAP) = [0,1,2,3,4,5]

# 内置模板：_TEMPLATES_COMMITTEE (10,K,H,W) 多字体委员会；_TEMPLATES (10,H,W) 取首字体兼容 legacy
_TEMPLATES = None
_TEMPLATES_COMMITTEE = None
# 内置模板委员会的 int32 缓存（避免 _best_digit / _recognize_once 每字都 astype）
_TEMPLATES_I32 = None          # (10,H,W) int32
_COMMITTEE_I32 = None          # (10,K,H,W) int32


def set_user_templates_path(path: str):
    """由上层 main.py 传入数据目录下的 npy 路径（APPDATA 或便携目录）。"""
    global _USER_TEMPLATES_PATH
    if path:
        _USER_TEMPLATES_PATH = path


def load_user_templates(path=_USER_TEMPLATES_PATH):
    """加载用户采集的自定义数字模板 (10,H,W) uint8 0/1。
    若不存在或损坏返回 False；成功则全局生效并返回 True。"""
    global _USER_TEMPLATES, _USER_TEMPLATES_I32
    try:
        import os
        if not os.path.exists(path):
            return False
        arr = np.load(path)
        if arr.ndim != 3 or arr.shape[0] != 10:
            return False
        TW, TH = _DIGIT_SIZE
        if arr.shape[1:] != (TH, TW):
            resized = np.zeros((10, TH, TW), dtype=np.uint8)
            for i in range(10):
                resized[i] = _nn_resize(arr[i].astype(np.uint8), TW, TH)
            _USER_TEMPLATES = resized
        else:
            _USER_TEMPLATES = arr.astype(np.uint8)
        _USER_TEMPLATES_I32 = _USER_TEMPLATES.astype(np.int32)
        return True
    except Exception:
        _USER_TEMPLATES = None
        _USER_TEMPLATES_I32 = None
        return False


def _ensure_builtin_caches():
    """在首次真正使用模板前填充 int32 缓存，之后逐字识别无需再 astype。"""
    global _TEMPLATES_I32, _COMMITTEE_I32
    if _COMMITTEE_I32 is None:
        try:
            _COMMITTEE_I32 = _TEMPLATES_COMMITTEE.astype(np.int32)
        except Exception:
            _COMMITTEE_I32 = None
    if _TEMPLATES_I32 is None:
        try:
            _TEMPLATES_I32 = _TEMPLATES.astype(np.int32)
        except Exception:
            _TEMPLATES_I32 = None


def save_user_templates(arr, path=_USER_TEMPLATES_PATH):
    """保存用户模板：要求 arr 为 (10,H,W)，内部会自动归一到 _DIGIT_SIZE。"""
    TW, TH = _DIGIT_SIZE
    out = np.zeros((10, TH, TW), dtype=np.uint8)
    for i in range(10):
        out[i] = _nn_resize(arr[i].astype(np.uint8), TW, TH)
    try:
        np.save(path, out)
        return True
    except Exception:
        return False


def _score_against_templates(patch_norm_int, tmpls_int, dot_bias=True):
    """与 10 个数字的"模板委员会"做重叠打分：
    tmpls_int 可以是 (10,H,W) 也可以是 (10,K,H,W)。
    - 若是 (10,K,H,W)：对每个数字取 K 个模板中 score 最大的那个作为该数字最终得分
      （好处：只要委员会里有一款字体和你游戏字体接近，这个数字就能以最高分胜出，
        不会因为 Arial 的 0 长得像 6 就被错判——其它字体的 0 和真 6 模板会把分数拉开）
    返回 (scores_arr_len10, best_digit, best_score)。
    """
    if tmpls_int.ndim == 3:  # (10,H,W)
        match = (patch_norm_int & tmpls_int).sum(axis=(1, 2))
        extra = (tmpls_int & (1 - patch_norm_int)).sum(axis=(1, 2))
        miss = (patch_norm_int & (1 - tmpls_int)).sum(axis=(1, 2))
        if dot_bias:
            score = match * 2 - extra * 1 - miss * 1
        else:
            score = match - extra
        d = int(np.argmax(score))
        return score, d, float(score.max())
    # (10, K, H, W)：每个数字的 K 个模板，对每个 patch 模板分别打分 → 取 max 作为该数字得分
    p2 = patch_norm_int[None, None, :, :]  # (1,1,H,W)
    not_p2 = 1 - p2
    match = (p2 & tmpls_int).sum(axis=(2, 3))   # (10,K)
    extra = (tmpls_int & not_p2).sum(axis=(2, 3))  # (10,K)
    miss  = (p2 & (1 - tmpls_int)).sum(axis=(2, 3))  # (10,K)
    if dot_bias:
        per = match * 2 - extra * 1 - miss * 1  # (10,K)
    else:
        per = match - extra
    score = per.max(axis=1)  # (10,)：每个数字取委员会内 best score
    d = int(np.argmax(score))
    return score, d, float(score.max())


def _compute_shape_features(patch_norm):
    """从归一化字符图提取形状特征，供 _best_digit 的规则使用。

    返回 dict，包含网格密度 g 以及派生命名特征（行列和、中心空白度等）。
    把"算特征"和"用特征写规则"分离，规则部分只做条件判断。
    """
    g = _grid_density(patch_norm, gh=4, gw=3)  # (4,3) 共 12 格
    # 4(行) × 3(列) 网格：行 0 上，1 中上，2 中下，3 下；列 0 左，1 中，2 右
    top_row = g[0,0] + g[0,1] + g[0,2]
    bot_row = g[3,0] + g[3,1] + g[3,2]
    mid_rows = g[1,0] + g[1,1] + g[1,2] + g[2,0] + g[2,1] + g[2,2]
    left_col = g[1,0] + g[2,0]   # 中左列两格
    right_col = g[1,2] + g[2,2]  # 中右列两格
    # 中心垂直空白程度：中1列 + 顶/底中心格都空的强度 → 对应 0/8/9 的洞
    vert_center_empty = (1 - g[0,1]) * 0.4 + (1 - g[1,1]) * 1.0 + (1 - g[2,1]) * 1.0 + (1 - g[3,1]) * 0.4
    # 上半中心空白 vs 下半中心空白 → 区分 6 vs 9
    top_half_center_empty = (1 - g[0,1]) * 0.5 + (1 - g[1,1])
    bot_half_center_empty = (1 - g[2,1]) + (1 - g[3,1]) * 0.5
    # 中心块（两格中心格密度和）：正常 8 在 0.3~1.2；加粗 Impact 中 0/6/8/9 全部 >= 1.15，洞被填
    center_block = g[1,1] + g[2,1]
    # heavy_mode：笔画极粗，洞被"吃掉"，基于洞的规则失灵
    heavy_mode = (vert_center_empty < 1.0) or (center_block > 1.15)
    return dict(
        g=g, top_row=top_row, bot_row=bot_row, mid_rows=mid_rows,
        left_col=left_col, right_col=right_col,
        vert_center_empty=vert_center_empty,
        top_half_center_empty=top_half_center_empty,
        bot_half_center_empty=bot_half_center_empty,
        center_block=center_block, heavy_mode=heavy_mode,
    )


def _best_digit(patch_norm, dot_bias=True):
    """
    与模板委员会做重叠打分。优先匹配用户自定义模板 _USER_TEMPLATES（如果已加载），
    否则回落内置多字体 _TEMPLATES_COMMITTEE。最后用"形状特征"给易混数字打分纠正。
    """
    p = patch_norm.astype(np.int32)
    total_fg = int(p.sum())
    if total_fg < 6:
        return None

    # 宽度规则：1 字窄（patch 前景列数很少）
    pw = patch_norm.shape[1]
    fg_cols = int((patch_norm.sum(axis=0) > 0).sum())

    def pick_with_tmpls(tmpls_arr, apply_1_rule=True):
        tmpls = tmpls_arr.astype(np.int32)
        scores, d, best_s = _score_against_templates(p, tmpls, dot_bias=dot_bias)
        if apply_1_rule and fg_cols <= max(2, pw // 3) and scores[1] >= best_s * 0.5:
            d = 1
        return d, scores, float(best_s)

    # ========== 形状特征（强规则）：对 0/6/8/9、3/5/8 这些易混组合做结构区分 ==========
    f = _compute_shape_features(patch_norm)
    g = f["g"]
    top_row, bot_row = f["top_row"], f["bot_row"]
    left_col, right_col = f["left_col"], f["right_col"]
    vert_center_empty = f["vert_center_empty"]
    top_half_center_empty = f["top_half_center_empty"]
    bot_half_center_empty = f["bot_half_center_empty"]
    center_block = f["center_block"]
    heavy_mode = f["heavy_mode"]

    shape_bonus = np.zeros(10, dtype=np.float32)

    if not heavy_mode:
        # -------------- 正常粗细字体（微软雅黑 / Tahoma / Arial / SegoeUI / Yahei）--------------
        # 0：四围都有，中-上-下-中心都空（垂直空白 > 2.0）；同时 0 的左右两竖都是满的
        if left_col > 0.8 and right_col > 0.7 and top_row > 0.8 and bot_row > 1.1 and vert_center_empty > 2.0:
            shape_bonus[0] += 3.5
        else:
            shape_bonus[0] -= 1.2
        # 8：四围都有 + 中心块是中间值（0.3~1.2 之间 → 两圈中间有一横）
        #   额外约束：上下两半中心必须都有"部分空洞"（不是完全空、也不是完全填死）
        #   若 topce<0.3 说明上半中心全堵死（不是 8，是 5/3/2 之类有横堵死）
        #   若 botce<0.3 说明下半中心全堵死（不是 8，是 9 或者带底部横的字）
        if left_col > 0.6 and right_col > 0.6 and top_row > 0.9 and bot_row > 1.1 and 0.3 <= center_block <= 1.2 and 0.3 <= top_half_center_empty < 0.95 and 0.3 <= bot_half_center_empty < 0.95:
            shape_bonus[8] += 3.5
        else:
            shape_bonus[8] -= 2.2
        # 9：上半中心空 + 下半中心堵死 + 右列强 + 底部横
        #   放宽路径：粗体 Arial 时 topce 可能不到 1.0，但只要"右边明显比左边重 + 底部中心堵死"就大概率是 9
        rl_diff = right_col - left_col
        nine_like = (top_half_center_empty > 1.0 and bot_half_center_empty < 0.85 and right_col > 0.8 and bot_row > 1.1)
        nine_like = nine_like or (rl_diff > 0.6 and bot_half_center_empty < 0.6 and bot_row > 1.1)
        if nine_like:
            shape_bonus[9] += 5.0
            shape_bonus[8] -= 5.0
            if left_col > 0.6 and top_row > 0.9 and 0.3 <= center_block <= 1.2:
                shape_bonus[9] += 1.0
                shape_bonus[8] -= 1.0
        # 0 与 9 区分：像 9 就严厉打压 0
        if top_half_center_empty > 1.0 and bot_half_center_empty < 0.9 and vert_center_empty < 2.2:
            shape_bonus[0] -= 5.0
        # 6：下半中心空 + 上半中心堵死 + 左列强 + 底部横
        if bot_half_center_empty > 1.0 and top_half_center_empty < 0.9 and left_col > 0.8 and bot_row > 1.1:
            shape_bonus[6] += 3.5
    else:
        # -------------- 加粗/Impact/Heavy 字体：洞被填，用左右不对称 + 顶底格填充模式 --------------
        # 核心洞察：Impact 中 0/8/6/9 的"中心全空"全失效，但"左右列差值"和"顶-底左/右格密度"仍可靠
        lr_diff = right_col - left_col
        tl = g[0,0] + g[1,0]
        bl = g[2,0] + g[3,0]
        # 8：左右差极大（右侧远比左侧重）+ 中心块很大 + 左列确实空（Impact8 最典型：左半边几乎空）
        #   额外防御：不能像 9 那样"tl > bl"（9 的左上比左下重）；不能像 6 那样"左列特别重"
        #   64pt Impact8 lr_diff≈1.0, left_col≈0.55；48pt Impact8 lr≈0.67
        if lr_diff >= 0.6 and center_block >= 1.1 and left_col < 0.95 and (bl + 0.15) >= tl:
            shape_bonus[8] += 4.0
        else:
            shape_bonus[8] -= 4.0
        # 0：左右都重（都 > 0.8），左右差不极端，顶底都重；同时 center_block 在 1.0~1.3 之间（比 8 的1.5+ 小）
        #   重要：如果看起来像 6 或 9（它们的 heavy 判定规则有触发）就不能给 0 奖励——0 和 6/9 核心差异就是 0 不会"看起来像 6/9"
        looks_69_heavy = False
        # 9 vs 6 的综合判据（heavy）：
        #   9 = 右列 > 左列（右边一竖粗） 且 左下 <= 左上（9 底部一横左侧是空的，tl >= bl - tiny）
        #   6 = 左列重 且 左下 >= 左上（6 底部一横占满左端，底部重）
        #   9 额外约束：left_col 不能太重（< 0.95），0 的左列和 6 的左列都比 9 重
        nine_hvy = (lr_diff > 0.2 and left_col < 0.95 and right_col > 1.2 and (tl + 0.1) >= bl)
        six_hvy  = (left_col > 1.0 and (left_col + 0.1) >= right_col and (bl + 0.05) >= tl and bot_row > 1.6)
        looks_69_heavy = nine_hvy or six_hvy
        if left_col > 0.8 and right_col > 1.2 and abs(lr_diff) < 0.7 and top_row > 1.2 and bot_row > 1.4 and center_block <= 1.3 and not looks_69_heavy:
            shape_bonus[0] += 4.0
            shape_bonus[8] -= 2.0
        if nine_hvy and not six_hvy:
            shape_bonus[9] += 6.0
            shape_bonus[6] -= 3.0
            shape_bonus[8] -= 1.0
            if left_col > 0.8:
                shape_bonus[9] += 1.0
                shape_bonus[8] -= 2.0
        if six_hvy and not nine_hvy:
            shape_bonus[6] += 6.0
            shape_bonus[9] -= 3.0
            shape_bonus[8] -= 1.0
        # 当 9/6 规则冲突时（边界字号常见），只给"明显更匹配"的一方奖励，另一方不直接打压，留给模板决胜
        if nine_hvy and six_hvy:
            if center_block > 1.55:
                shape_bonus[6] += 3.0
            elif center_block < 1.45:
                shape_bonus[9] += 3.0

    # -------------- 5/3/7/2/4 规则对两种模式通用，但阈值随 heavy_mode 略微抬高 --------------
    heavy_off = 0.1 if heavy_mode else 0.0
    # 5：顶部一横 + 右中上格高 + 中下右高 + 底部一横；区分 5 和 6：中心下不空洞（heavy 时看 center_block 不太大）
    if top_row > 0.9 - heavy_off and bot_row > 1.0 - heavy_off and g[1,2] > 0.2 - heavy_off*0.5 and g[2,2] > 0.3 - heavy_off*0.5:
        if not heavy_mode:
            if bot_half_center_empty < 0.9:
                # 小字号 5 和 6 模板分可能非常接近，加大 bonus 拉开差距（5 的左列通常比 6 空得多）
                bump = 3.0 if left_col < 0.85 else 2.5
                shape_bonus[5] += bump
        else:
            if left_col < 1.2:  # heavy 5 左列没有 6 那么重
                shape_bonus[5] += 3.0
    # 3：右中两格较高；但左侧几乎空；顶部横 + 底部横都有；中心下 g[2,1] 有块
    if right_col > 0.7 - heavy_off*0.5 and left_col < 0.6 + heavy_off*0.8 and top_row > 0.9 - heavy_off and bot_row > 1.0 - heavy_off and g[2,1] > 0.1:
        shape_bonus[3] += 2.0
    # 7：顶部一横高 + 中2行的右边有斜(左列极空)
    if top_row > 0.4 and (g[0,0] + g[1,0] + g[2,0]) < 0.3 + heavy_off*0.3 and g[1,2] > 0.2 - heavy_off*0.3:
        shape_bonus[7] += 2.0
    # 2：顶部横 + 中-右格高 + 中-中高 + 底部左边高；整体左低右高
    if top_row > 0.9 - heavy_off and g[1,2] > 0.2 - heavy_off*0.3 and g[2,1] > 0.2 - heavy_off*0.3 and bot_row > 1.0 - heavy_off and (g[3,0] + g[2,0]) > (g[3,2] + g[2,2]) * 0.4:
        shape_bonus[2] += 1.8
    # 4：中2行左右都高（一横穿过中心）+ 中-下右列很高（一竖下去），顶部只有左+中，全底行低
    if (g[2,0] + g[2,1] + g[2,2]) > 1.0 - heavy_off*0.5 and (g[1,2] + g[2,2]) > 0.7 - heavy_off*0.3 and bot_row < 1.2 + heavy_off*0.4 and (g[0,0] + g[0,1]) > 0.2:
        shape_bonus[4] += 2.0
    # ====== 模板评分分支 ======
    def _apply_shape(scores):
        # 先把 scores 归一到相对稳定的尺度，再加 shape_bonus（shape_bonus 强度≈模板分差的 10%~30%）
        # 这里直接相加：模板分差在 Arial 中 0 vs 9 大概是 152 vs 109，差 43； shape_bonus ±2.5~3
        # 能在"不破坏本来就对的识别"前提下把 Arial 9 的 0 打压下去。
        return scores + shape_bonus * 6.0

    def _pick(scores):
        """按 _DIGIT_CAP 限制的候选集选出得分最高的数字。
        用"切片后 argmax"而非硬 clip：如果原本 best 是 8，现在会在 0..5 里重新选 best，
        不会把一切>=6 都硬压成 5（避免大量都卡在 5 而失去区分度）。
        返回 (digit, best_score, 被裁掉的 scores_full_max)。"""
        cap = int(_DIGIT_CAP)
        if cap <= 0 or cap > scores.size:
            cap = scores.size
        allowed = scores[:cap].astype(np.float64)
        best_i = int(np.argmax(allowed))
        best_s = float(allowed[best_i])
        if cap >= scores.size:
            full_best = best_s
        else:
            full_best = float(scores.max())
        return best_i, best_s, full_best

    # 优先用户模板
    if _USER_TEMPLATES is not None:
        try:
            tmpls = _USER_TEMPLATES.astype(np.int32)
            scores_u, _, best_s_u = _score_against_templates(p, tmpls, dot_bias=dot_bias)
            if best_s_u >= 6:
                scores_u = _apply_shape(scores_u)
                d, best_s, _ = _pick(scores_u)
                if fg_cols <= max(2, pw // 3) and scores_u[1] >= best_s * 0.5:
                    d = 1
                return d
        except Exception:
            log.debug("ignored error", exc_info=True)
    # 回落内置多字体委员会
    try:
        committee = _TEMPLATES_COMMITTEE
    except Exception:
        committee = None
    if committee is not None:
        try:
            scores_c, _, best_s_c = _score_against_templates(p, committee.astype(np.int32), dot_bias=dot_bias)
            scores_c = _apply_shape(scores_c)
            d, best_s, _ = _pick(scores_c)
            if fg_cols <= max(2, pw // 3) and scores_c[1] >= best_s * 0.5:
                d = 1
            return d
        except Exception:
            log.debug("ignored error", exc_info=True)
    # 最后再回落 legacy _TEMPLATES (10,H,W)
    tmpls = _TEMPLATES.astype(np.int32)
    scores_l, d_init, best_raw = pick_with_tmpls(tmpls, apply_1_rule=False)
    scores_l = _apply_shape(scores_l)
    d, best_s, _ = _pick(scores_l)
    if fg_cols <= max(2, pw // 3) and scores_l[1] >= best_s * 0.5:
        d = 1
    return d


# ---------- 对外 API（模板由 ocr_templates 提供）----------

if _TEMPLATES is None:
    # _TEMPLATES 的最终形状：两种用法兼容
    # - 旧的 (10,H,W) 直接 tmpls[digit] 取：这里保留变量名但在 _score_against_templates 内处理
    # - 新的 _TEMPLATES_COMMITTEE: (10, K, H, W)，每 digit 有 K 个模板，打分时逐模板取 max
    _TEMPLATES_COMMITTEE = _build_builtin_templates()  # (10, K, H, W)
    _TEMPLATES = _TEMPLATES_COMMITTEE[:, 0, :, :].copy()  # 兼容 legacy：取第一个字体当单模板
    # 预热：把 int32 缓存也在 import 时一并构建好（首次识别就无冷启动开销）
    _ensure_builtin_caches()
    # 顺便尝试加载一次用户模板（若存在则直接 ready，否则空）
    load_user_templates()


def _recognize_once(img, inverse, extra_binarize_kwargs=None):
    """单路识别：二值化 + 去空白边 + 切字 + 逐字匹配。
    返回 (value_or_None, scores_info)
    """
    extra = extra_binarize_kwargs or {}
    bin1 = binarize(img, inverse=inverse, **extra)
    # 去掉 ROI 空边，把切字范围收敛到真正有内容的区域
    bin1, _ = _strip_blank_borders(bin1)
    boxes = split_digits(bin1)
    digits = []
    confs = []
    if not boxes:
        return None, {"digits": [], "conf": [], "boxes": [], "n": 0, "bin_sum": int(bin1.sum())}
    for (xl, xr, yt, yb) in boxes:
        patch = bin1[yt:yb, xl:xr]
        normed = _norm_char(patch)
        d = _best_digit(normed)
        if d is None:
            digits.append(None)
            confs.append(0.0)
            continue
        # 用最终选的模板集（用户模板优先；用户模板分数低则回落内置）计算 conf
        p = normed.astype(np.int32)
        used_tmpls = None
        if _USER_TEMPLATES is not None:
            try:
                tmpls = _USER_TEMPLATES.astype(np.int32)
                s_, d_, b_ = _score_against_templates(p, tmpls, dot_bias=True)
                if b_ >= 6:
                    used_tmpls = _USER_TEMPLATES
            except Exception:
                log.debug("ignored error", exc_info=True)
        if used_tmpls is None:
            try:
                c = _TEMPLATES_COMMITTEE
                if c is not None:
                    used_tmpls = c
            except Exception:
                used_tmpls = _TEMPLATES
        if used_tmpls is None:
            used_tmpls = _TEMPLATES
        scores, d_, best_s = _score_against_templates(p, used_tmpls.astype(np.int32), dot_bias=True)
        s_max = float(best_s)
        s_total = float(np.abs(scores).sum() + 1.0)
        conf = max(0.0, min(1.0, s_max / s_total * 1.6))
        digits.append(str(d))
        confs.append(round(conf, 3))
    ok_digits = [d for d in digits if d is not None]
    if not ok_digits:
        return None, {"digits": digits, "conf": confs, "boxes": boxes,
                      "n": len(boxes), "bin_sum": int(bin1.sum())}
    s = "".join(ok_digits)
    try:
        v = int(s)
    except ValueError:
        v = None
    return v, {"digits": digits, "conf": confs, "boxes": boxes,
               "n": len(boxes), "bin_sum": int(bin1.sum())}


def _vote_value(results):
    """多个识别结果投票：按 (value, n_digits) 分桶，质量分加和最高的桶胜出。
    results: [(value, score_info, quality), ...]；value 可以是 None。"""
    buckets = {}
    for (val, info, q) in results:
        key = val if val is not None else "__none__"
        buckets[key] = buckets.get(key, 0.0) + max(0.0, q)
    if not buckets:
        return None
    best_key = max(buckets.keys(), key=lambda k: buckets[k])
    if best_key == "__none__":
        return None
    return best_key


def _route_quality(info, img_h, img_w):
    """为单一路识别结果打一个"综合质量分"，用于委员会投票与 best 选择。
    分数越高越可信；若异常则返回 0。"""
    try:
        digits = info.get("digits") or []
        confs = info.get("conf") or []
        boxes = info.get("boxes") or []
        n = int(info.get("n", 0))
        # 基础分：按识别到"非空位 digit"数量给，位数越多越有把握
        ok_digits = [d for d in digits if d is not None]
        q = 0.15 * len(ok_digits)
        # 置信度和
        if confs:
            q += 0.5 * sum(confs) / len(confs)
        # 若有 None 位则强扣分（有未识别的数字）
        if any(d is None for d in digits):
            q -= 0.8
        # boxes 与 digits 长度必须一致，否则扣分
        if len(boxes) != len(digits) or len(boxes) != n:
            q -= 0.5
        # 字框尺寸合理性：每个字符高至少是 ROI 高度的 20% 才算正常像素级识别
        if boxes and img_h > 0:
            median = sorted([(yb - yt) / img_h for (xl, xr, yt, yb) in boxes])[len(boxes) // 2]
            if 0.2 <= median <= 0.95:
                q += 0.3
            else:
                q -= 0.2
        # 二值图像总前景像素：几乎空白=扣
        bin_sum = int(info.get("bin_sum", 0))
        if img_h * img_w > 0:
            density = bin_sum / (img_h * img_w)
            if 0.02 <= density <= 0.6:
                q += 0.1
        return round(q, 3)
    except Exception:
        return 0.0


def _conf_from_best_s(scores, best_s):
    """用 _best_digit 已算出的 scores + best_s 直接算置信度，避免二次打分。"""
    s_max = float(best_s)
    s_total = float(np.abs(scores).sum() + 1.0)
    return max(0.0, min(1.0, s_max / s_total * 1.6))


def _run_committee(img, inv_routes, img_h, img_w, fast=True, debug=False):
    """对已预处理的图像运行快速路径 + 完整委员会，返回 (final_val, info)。

    被 recognize_int 和 _recognize_on_grabbed 共用，消除两套几乎相同的委员会逻辑。
    """
    # ---------- 快速路径（默认 Otsu，N 路 inverse） ----------
    if fast and not debug:
        committee = []
        alt_results = []
        for inv in inv_routes:
            val, info = _recognize_once(img, inverse=inv, extra_binarize_kwargs={})
            q = _route_quality(info, img_h, img_w)
            committee.append((val, info, q))
            alt_results.append({"inverse": inv, "value": val,
                                "digits": info["digits"], "quality": round(q, 3),
                                "boxes": len(info["boxes"]), "variant": {}})
        best_idx = max(range(len(committee)), key=lambda i: committee[i][2])
        best_val, best_info, best_q = committee[best_idx]
        # 验收：有 value + 质量分达标 + 无未识别位 + 每字最低 conf >= 0.35
        accept = False
        if best_val is not None and best_q >= 0.7:
            confs = best_info.get("conf") or []
            digits = best_info.get("digits") or []
            n_ok = sum(1 for d in digits if d is not None)
            if confs and digits and len(confs) == len(digits) and n_ok >= 1:
                if not any(d is None for d in digits) and min(confs) >= 0.35:
                    accept = True
        if accept:
            voted = _vote_value(committee)
            final_val = voted if voted is not None else best_val
            if best_q >= 2.0 and best_val is not None and voted != best_val:
                final_val = best_val
            info = dict(best_info)
            info["inverse_used"] = alt_results[best_idx]["inverse"]
            info["quality_score"] = round(best_q, 3)
            info["roi_shape"] = [img_w, img_h]
            info["alt_results"] = alt_results
            info["committee_size"] = len(committee)
            info["voted_value"] = voted
            info["best_value"] = best_val
            info["fast_path"] = True
            if info["quality_score"] < 0.4 or final_val is None:
                info.setdefault("error",
                                f"识别质量过低(score={info['quality_score']:.2f}, value={final_val})，请检查 ROI 或 inverse 方向")
                return None, info
            return final_val, info
        # 快速路径未接受 → 回落完整委员会

    # ---------- 完整委员会路径（3 binarize × N inverse） ----------
    committee = []
    alt_results = []
    binarize_variants = [
        {},
        {"otsu_weight": 0.9, "stretch_lo": 3, "stretch_hi": 97},
        {"otsu_weight": 1.1, "stretch_lo": 0, "stretch_hi": 100},
    ]
    for inv in inv_routes:
        for bkw in binarize_variants:
            val, info = _recognize_once(img, inverse=inv, extra_binarize_kwargs=bkw)
            q = _route_quality(info, img_h, img_w)
            committee.append((val, info, q))
            alt_results.append({"inverse": inv, "value": val,
                                "digits": info["digits"], "quality": round(q, 3),
                                "boxes": len(info["boxes"]), "variant": bkw})

    best_idx = max(range(len(committee)), key=lambda i: committee[i][2])
    best_val, best_info, best_q = committee[best_idx]
    info = dict(best_info)
    info["inverse_used"] = alt_results[best_idx]["inverse"]
    info["quality_score"] = round(best_q, 3)
    info["roi_shape"] = [img_w, img_h]

    voted = _vote_value(committee)
    final_val = voted if voted is not None else None
    if best_q >= 2.0 and best_val is not None and voted != best_val:
        final_val = best_val

    info["alt_results"] = alt_results
    info["committee_size"] = len(committee)
    info["voted_value"] = voted
    info["best_value"] = best_val
    info["fast_path"] = False

    if debug:
        bin_used = alt_results[best_idx]["inverse"]
        best_variant = alt_results[best_idx]["variant"]
        bin_ = binarize(img, inverse=bin_used, **(best_variant or {}))
        info["raw_img"] = img
        preview = np.zeros((bin_.shape[0], bin_.shape[1], 3), dtype=np.uint8)
        preview[bin_ > 0] = (255, 255, 255)
        info["binary_preview"] = preview
        per = []
        for i, box in enumerate(info.get("boxes", [])):
            d = info.get("digits", [None] * (i + 1))[i]
            c = info.get("conf", [0.0] * (i + 1))[i]
            per.append((d, c, box))
        info["per_digit"] = per

    quality = info["quality_score"]
    if quality < 0.4 or final_val is None:
        info.setdefault("error",
                        f"识别质量过低(score={quality:.2f}, value={final_val})，请检查 ROI 或 inverse 方向")
        return None, info

    return final_val, info


def recognize_int(region, inverse=False, debug=False, fast=True):
    """
    识别 region=(left,top,right,bottom) 内的整数数字。

    inverse:
      True  → 深色字 / 亮背景
      False → 亮色字 / 暗背景
      "auto" → 正/反色都跑一遍，取"综合质量分"更高的一路（推荐！）
    fast=True  (默认): 先跑 1~2 路高质量快速识别，只有失败时才回落到 3×2=6 路委员会。
    fast=False: 始终跑完整委员会（和旧版逻辑一致，用于 debug/疑难场景）。

    返回 (int_value or None, info_dict)。
    """
    left, top, right, bottom = [int(v) for v in region]
    try:
        img = grab_region(left, top, right, bottom)
    except Exception as e:
        return None, {"error": f"截图失败: {e}"}

    img_h, img_w = img.shape[:2]
    if img_h < 6 or img_w < 6:
        return None, {"error": f"ROI 太小 {img_w}x{img_h}，请重选区域"}
    img = _contrast_stretch(img, low_p=1, high_p=99)

    if isinstance(inverse, str) and inverse.lower() == "auto":
        inv_routes = [False, True]
    else:
        inv_routes = [bool(inverse)]

    return _run_committee(img, inv_routes, img_h, img_w, fast=fast, debug=debug)


def recognize_two_regions(region_a, region_b, inverse=False, fast=True):
    """一次截图同时识别 A 和 B 两个 ROI（共享一次 BitBlt）。
    当 A/B ROI 能被一个更大的外接矩形框住时，可减少一次截图开销。
    返回 (result_a, result_b)；每个 result 都是 (value, info) 元组。
    """
    la, ta, ra, ba = [int(v) for v in region_a]
    lb, tb, rb, bb = [int(v) for v in region_b]
    L = min(la, lb)
    T = min(ta, tb)
    R = max(ra, rb)
    B = max(ba, bb)

    # 如果 A、B 离得太远，拼接起来截图会更大、更慢 → 退化成分别调 recognize_int
    aw, ah = max(1, ra - la), max(1, ba - ta)
    bw, bh = max(1, rb - lb), max(1, bb - tb)
    ww, hh = R - L, B - T
    # 合并总面积超过两者之和 + 50% 余量就不合并
    if ww * hh > int((aw * ah + bw * bh) * 2.5):
        return (recognize_int(region_a, inverse=inverse, fast=fast),
                recognize_int(region_b, inverse=inverse, fast=fast))

    try:
        frame = grab_region(L, T, R, B)
    except Exception as e:
        return ((None, {"error": f"截图失败: {e}"}),
                (None, {"error": f"截图失败: {e}"}))

    img_a = frame[ta - T:ba - T, la - L:ra - L, :].copy()
    img_b = frame[tb - T:bb - T, lb - L:rb - L, :].copy()
    return (_recognize_on_grabbed(img_a, inverse=inverse, fast=fast),
            _recognize_on_grabbed(img_b, inverse=inverse, fast=fast))


def recognize_regions(regions, inverse=False, fast=True):
    """一次或多次截图同时识别 N 个 ROI（按距离决定是否合并截图）。

    regions: list[(L,T,R,B) | None]，None 代表跳过该区域
    返回 list[(value, info) | None]，与 regions 一一对应（None 输入 → None 输出）
    """
    # 分离有效 ROI 和索引
    valid = [(i, tuple(int(v) for v in r)) for i, r in enumerate(regions) if r is not None]
    results = [None] * len(regions)
    if not valid:
        return results

    if len(valid) == 1:
        i, roi = valid[0]
        results[i] = recognize_int(roi, inverse=inverse, fast=fast)
        return results

    # 计算外接矩形和各 ROI 面积，判断是否值得合并截图
    L = min(r[0] for _, r in valid)
    T = min(r[1] for _, r in valid)
    R = max(r[2] for _, r in valid)
    B = max(r[3] for _, r in valid)
    total_area = sum(max(1, r[2] - r[0]) * max(1, r[3] - r[1]) for _, r in valid)
    merge_area = max(1, R - L) * max(1, B - T)

    if merge_area > int(total_area * 2.5):
        # 距离太远，退化分别截图
        for i, roi in valid:
            results[i] = recognize_int(roi, inverse=inverse, fast=fast)
        return results

    # 合并截图
    try:
        frame = grab_region(L, T, R, B)
    except Exception as e:
        err = (None, {"error": f"截图失败: {e}"})
        for i, _ in valid:
            results[i] = err
        return results

    for i, roi in valid:
        la, ta, ra, ba = roi
        img = frame[ta - T:ba - T, la - L:ra - L, :].copy()
        results[i] = _recognize_on_grabbed(img, inverse=inverse, fast=fast)
    return results


def _recognize_on_grabbed(img, inverse=False, fast=True):
    """recognize_int 的"图已在内存中"版本：跳过 grab/contrast_stretch 仅做一次。"""
    img_h, img_w = img.shape[:2]
    if img_h < 6 or img_w < 6:
        return None, {"error": f"ROI 太小 {img_w}x{img_h}，请重选区域"}
    img = _contrast_stretch(img, low_p=1, high_p=99)

    if isinstance(inverse, str) and inverse.lower() == "auto":
        inv_routes = [False, True]
    else:
        inv_routes = [bool(inverse)]

    return _run_committee(img, inv_routes, img_h, img_w, fast=fast, debug=False)


if __name__ == "__main__":
    # 最小自测：从命令行传入 left,top,right,bottom，循环读值。
    import time
    if len(sys.argv) >= 5:
        r = tuple(int(sys.argv[i]) for i in range(1, 5))
        inv = "--inv" in sys.argv
        while True:
            v, info = recognize_int(r, inverse=inv)
            print(v, info)
            time.sleep(0.8)
    else:
        print("Usage: py screen_ocr.py left top right bottom [--inv]")
