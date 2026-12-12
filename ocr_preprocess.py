"""OCR 纯预处理函数（无模块级状态，纯输入输出）。
从 screen_ocr.py 拆出，降低单文件体积。
"""
import numpy as np
from ocr_state import DIGIT_SIZE as _DIGIT_SIZE


def _strip_blank_borders(bin_img):
    """去掉二值图四周空（全0）行/列，避免 ROI 框太大导致 split_digits 把非字区域切成噪声。
    输入 uint8[0/255]，字是前景=255。"""
    if bin_img.size == 0:
        return bin_img, (0, 0, 0, 0)
    fg_mask = bin_img > 0
    if not fg_mask.any():
        return bin_img, (0, 0, 0, 0)
    rows = np.where(fg_mask.any(axis=1))[0]
    cols = np.where(fg_mask.any(axis=0))[0]
    yt, yb = int(rows[0]), int(rows[-1] + 1)
    xl, xr = int(cols[0]), int(cols[-1] + 1)
    return bin_img[yt:yb, xl:xr], (xl, xr, yt, yb)


def binarize(rgb, inverse=False, otsu_weight=1.0, stretch_lo=1, stretch_hi=99):
    """把 RGB 图转二值图：前景=1，背景=0。
    inverse=True 用于深色数字在亮色背景的情况。"""
    if rgb.ndim == 3:
        gray = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.uint8)
    else:
        gray = rgb.astype(np.uint8)
    lo_p = int(np.percentile(gray, stretch_lo))
    hi_p = int(np.percentile(gray, stretch_hi))
    if hi_p - lo_p > 2:
        gf = gray.astype(np.float32)
        gf = np.clip((gf - lo_p) * (255.0 / (hi_p - lo_p)), 0, 255)
        gray = gf.astype(np.uint8)
    lo, hi = int(gray.min()), int(gray.max())
    if hi - lo < 8:
        thr = (lo + hi) // 2
    else:
        hist, _ = np.histogram(gray, bins=32, range=(0, 256))
        total = gray.size
        sum_all = np.dot(np.arange(32), hist)
        sum_bg = 0.0
        w_bg = 0
        best_var = -1.0
        best_t = 16
        for t in range(31):
            w_bg += hist[t]
            if w_bg == 0:
                continue
            w_fg = total - w_bg
            if w_fg == 0:
                break
            sum_bg += t * hist[t]
            m_bg = sum_bg / w_bg
            m_fg = (sum_all - sum_bg) / w_fg
            diff = m_bg - m_fg
            var = w_bg * w_fg * diff * diff
            if var > best_var:
                best_var = var
                best_t = t
        thr = int((best_t + 0.5) * 256 / 32)
        if otsu_weight != 1.0:
            center = 128.0
            thr = int(center + (thr - center) * otsu_weight)
            thr = max(0, min(255, thr))
    bin1 = (gray > thr).astype(np.uint8)
    if inverse:
        bin1 = 1 - bin1
    return bin1


def _proj_x(bin1):
    return bin1.sum(axis=0)


def _proj_y(bin1):
    return bin1.sum(axis=1)


def _split_by_whitespace(proj_x, min_gap=1, avg_h=None):
    """根据 X 方向投影的 0 区间切分成一段一段的字符。"""
    n = len(proj_x)
    segs = []
    i = 0
    while i < n:
        while i < n and proj_x[i] == 0:
            i += 1
        if i >= n:
            break
        j = i
        while j < n and proj_x[j] > 0:
            j += 1
        segs.append((i, j))
        i = j
    if avg_h is None:
        gap_thresh_wide = 0
    else:
        gap_thresh_wide = max(1, int(avg_h * 0.3))
    merged = []
    for seg in segs:
        if not merged:
            merged.append(seg)
            continue
        pl, pr = merged[-1]
        cl, cr = seg
        gap = cl - pr
        pw_a = pr - pl
        pw_b = cr - cl
        too_thin = (pw_a <= max(1, gap_thresh_wide - 1)) or (pw_b <= max(1, gap_thresh_wide - 1))
        if gap <= min_gap and too_thin:
            merged[-1] = (pl, cr)
        else:
            merged.append(seg)
    return merged


def _trim_vertical(bin1, x_l, x_r, min_row=0, max_row=None):
    if max_row is None:
        max_row = bin1.shape[0]
    sub = bin1[min_row:max_row, x_l:x_r]
    py = sub.sum(axis=1)
    ys = np.where(py > 0)[0]
    if ys.size == 0:
        return min_row, max_row
    y1 = int(ys[0]) + min_row
    y2 = int(ys[-1]) + 1 + min_row
    return y1, min(y2, max_row)


def split_digits(bin1, min_w=3, max_w_ratio=3.5, filter_dots=True):
    """返回 [(x_l, x_r, y_t, y_b), ...]，每个是单个字符在二值图中的外接矩形。"""
    H, W = bin1.shape
    px = _proj_x(bin1)
    py = _proj_y(bin1)
    ys = np.where(py > 0)[0]
    if ys.size == 0:
        return []
    y_lo, y_hi = int(ys[0]), int(ys[-1]) + 1
    avg_h = max(1, y_hi - y_lo)
    xs = _split_by_whitespace(px, min_gap=1, avg_h=avg_h)
    out = []
    for (x_l, x_r) in xs:
        w = x_r - x_l
        if w < min_w:
            continue
        if avg_h > 0 and w > max_w_ratio * avg_h * 0.55:
            center = x_l + (x_r - x_l) // 2
            search_l = max(x_l + 1, center - max(2, int(avg_h * 0.4)))
            search_r = min(x_r - 1, center + max(2, int(avg_h * 0.4)))
            if search_r > search_l:
                sl = px[search_l:search_r]
                cut = search_l + int(np.argmin(sl))
                segs2 = [(x_l, cut), (cut + 1, x_r)]
            else:
                segs2 = [(x_l, center), (center, x_r)]
        else:
            segs2 = [(x_l, x_r)]
        for (sl, sr) in segs2:
            if sr - sl < min_w:
                continue
            yt, yb = _trim_vertical(bin1, sl, sr, y_lo, y_hi)
            if yb <= yt:
                yt, yb = y_lo, y_hi
            bh = yb - yt
            bw = sr - sl
            if filter_dots and bh < max(2, int(avg_h * 0.25)) and bw < max(2, int(avg_h * 0.25)):
                if (yt / max(1, H)) > 0.7:
                    continue
            out.append((sl, sr, yt, yb))
    return out


def _contrast_stretch(rgb, low_p=2, high_p=98):
    """Per-channel 百分位对比度拉伸，压掉光晕/渐变背景，突出数字。"""
    if rgb.ndim != 3:
        return rgb
    out = np.empty_like(rgb)
    for c in range(rgb.shape[2]):
        ch = rgb[:, :, c]
        lo = float(np.percentile(ch, low_p))
        hi = float(np.percentile(ch, high_p))
        if hi - lo < 1e-3:
            out[:, :, c] = ch
            continue
        stretched = (ch.astype(np.float32) - lo) * (255.0 / (hi - lo))
        out[:, :, c] = np.clip(stretched, 0, 255).astype(np.uint8)
    return out


def _nn_resize(mat, W, H):
    """最近邻缩放 mat (h,w) → (H,W)。"""
    if mat is None or mat.size == 0:
        return np.zeros((H, W), dtype=np.uint8)
    h0, w0 = mat.shape
    if h0 == 0 or w0 == 0:
        return np.zeros((H, W), dtype=np.uint8)
    ys = (np.arange(H) * h0 / H).astype(np.int64)
    xs = (np.arange(W) * w0 / W).astype(np.int64)
    return (mat[ys[:, None], xs[None, :]] > 0).astype(np.uint8)


def _fg_bbox(bin1):
    """返回前景像素 (x_l, x_r, y_t, y_b)（左闭右开），没前景返回 None。"""
    if bin1 is None or bin1.size == 0:
        return None
    ys = np.where(bin1.sum(axis=1) > 0)[0]
    xs = np.where(bin1.sum(axis=0) > 0)[0]
    if ys.size == 0 or xs.size == 0:
        return None
    return int(xs[0]), int(xs[-1]) + 1, int(ys[0]), int(ys[-1]) + 1


def _centroid(bin1):
    """返回前景像素质心 (cx, cy)；若没前景返回中心。"""
    if bin1 is None or bin1.size == 0:
        return 0.0, 0.0
    h, w = bin1.shape
    ys = np.arange(h).astype(np.float32)
    xs = np.arange(w).astype(np.float32)
    row = bin1.sum(axis=1).astype(np.float32)
    col = bin1.sum(axis=0).astype(np.float32)
    total = row.sum()
    if total < 1e-6:
        return w / 2.0, h / 2.0
    cy = float((row * ys).sum() / total)
    cx = float((col * xs).sum() / total)
    return cx, cy


def _norm_char(patch_2d):
    """归一化一个数字 patch：bbox 裁切 → 等比缩放 → 质心居中 pad。"""
    TW, TH = _DIGIT_SIZE
    if patch_2d is None or patch_2d.size == 0:
        return np.zeros((TH, TW), dtype=np.uint8)
    ph, pw = patch_2d.shape
    if ph == 0 or pw == 0:
        return np.zeros((TH, TW), dtype=np.uint8)
    p = (patch_2d > 0).astype(np.uint8)
    bb = _fg_bbox(p)
    if bb is None:
        return np.zeros((TH, TW), dtype=np.uint8)
    xl, xr, yt, yb = bb
    cropped = p[yt:yb, xl:xr]
    ch, cw = cropped.shape
    if ch == 0 or cw == 0:
        return np.zeros((TH, TW), dtype=np.uint8)
    scale = min(TW / cw, TH / ch)
    new_w = max(1, int(round(cw * scale)))
    new_h = max(1, int(round(ch * scale)))
    scaled = _nn_resize(cropped, new_w, new_h)
    s_cx, s_cy = _centroid(scaled)
    target_cx = TW / 2.0
    target_cy = TH / 2.0
    ox = int(round(target_cx - s_cx))
    oy = int(round(target_cy - s_cy))
    out = np.zeros((TH, TW), dtype=np.uint8)
    dst_x0 = max(0, ox)
    dst_y0 = max(0, oy)
    src_x0 = max(0, -ox)
    src_y0 = max(0, -oy)
    copy_w = min(new_w - src_x0, TW - dst_x0)
    copy_h = min(new_h - src_y0, TH - dst_y0)
    if copy_w > 0 and copy_h > 0:
        out[dst_y0:dst_y0 + copy_h, dst_x0:dst_x0 + copy_w] = scaled[src_y0:src_y0 + copy_h, src_x0:src_x0 + copy_w]
    return out


def _grid_density(patch_norm, gh=4, gw=3):
    """把归一化后的 patch (H,W) 按 gh×gw 切块，返回每格"前景像素占比"矩阵 (gh,gw)。"""
    try:
        bin_ = (patch_norm > 0).astype(np.uint8)
        H, W = bin_.shape
        if H == 0 or W == 0:
            return np.zeros((gh, gw), dtype=np.float32)
        ys = np.array([(H * i) // gh for i in range(gh + 1)], dtype=np.int64)
        xs = np.array([(W * j) // gw for j in range(gw + 1)], dtype=np.int64)
        for i in range(gh):
            if ys[i + 1] <= ys[i]:
                ys[i + 1] = ys[i] + 1
        for j in range(gw):
            if xs[j + 1] <= xs[j]:
                xs[j + 1] = xs[j] + 1
        out = np.zeros((gh, gw), dtype=np.float32)
        for i in range(gh):
            y0, y1 = int(ys[i]), int(ys[i + 1])
            row = bin_[y0:y1, :]
            cums = np.pad(row.sum(axis=0).astype(np.int64), (1, 0),
                          mode='constant').cumsum()
            cell_h = y1 - y0
            for j in range(gw):
                x0, x1 = int(xs[j]), int(xs[j + 1])
                s = int(cums[x1] - cums[x0])
                cnt = cell_h * (x1 - x0)
                out[i, j] = s / cnt if cnt > 0 else 0.0
        return out
    except Exception:
        return np.zeros((gh, gw), dtype=np.float32)


def _shape_features(patch_norm):
    """从归一化后的数字 patch (H,W) 提取一组结构特征，返回长度 8 的向量。"""
    try:
        bin_ = (patch_norm > 0).astype(np.uint8)
        H, W = bin_.shape
        pad = np.zeros((H + 2, W + 2), dtype=np.uint8)
        pad[1:H + 1, 1:W + 1] = 1 - bin_
        visited = np.zeros_like(pad, dtype=bool)
        n_bg = 0
        for yy in range(pad.shape[0]):
            for xx in range(pad.shape[1]):
                if pad[yy, xx] == 1 and not visited[yy, xx]:
                    n_bg += 1
                    stack = [(yy, xx)]
                    visited[yy, xx] = True
                    while stack:
                        y_, x_ = stack.pop()
                        for ny, nx in ((y_ - 1, x_), (y_ + 1, x_), (y_, x_ - 1), (y_, x_ + 1)):
                            if 0 <= ny < pad.shape[0] and 0 <= nx < pad.shape[1] and pad[ny, nx] == 1 and not visited[ny, nx]:
                                visited[ny, nx] = True
                                stack.append((ny, nx))
        n_holes = max(0, n_bg - 1)
        half = H // 2
        upper = bin_[:half, :]
        lower = bin_[half:, :]
        def _inner_holes(half_bin):
            hh, ww = half_bin.shape
            inv = 1 - half_bin
            mask = np.zeros_like(inv, dtype=bool)
            stk = []
            for x in range(ww):
                if inv[0, x] == 1 and not mask[0, x]:
                    mask[0, x] = True; stk.append((0, x))
                if inv[hh - 1, x] == 1 and not mask[hh - 1, x]:
                    mask[hh - 1, x] = True; stk.append((hh - 1, x))
            for y in range(hh):
                if inv[y, 0] == 1 and not mask[y, 0]:
                    mask[y, 0] = True; stk.append((y, 0))
                if inv[y, ww - 1] == 1 and not mask[y, ww - 1]:
                    mask[y, ww - 1] = True; stk.append((y, ww - 1))
            while stk:
                y_, x_ = stk.pop()
                for ny, nx in ((y_ - 1, x_), (y_ + 1, x_), (y_, x_ - 1), (y_, x_ + 1)):
                    if 0 <= ny < hh and 0 <= nx < ww and inv[ny, nx] == 1 and not mask[ny, nx]:
                        mask[ny, nx] = True
                        stk.append((ny, nx))
            holes = (inv == 1) & (~mask)
            return int(holes.sum())
        upper_holes = _inner_holes(upper)
        lower_holes = _inner_holes(lower)
        cap = max(1, H * W // 4)
        thr = upper_holes / cap
        bhr = lower_holes / cap
        ud = float(upper.sum()) / max(1, upper.size)
        ld = float(lower.sum()) / max(1, lower.size)
        mid_row = bin_[H // 2, :]
        left_mid = float(mid_row[:W // 2].sum()) / max(1, W // 2)
        right_mid = float(mid_row[W // 2:].sum()) / max(1, W - W // 2)
        xs = np.arange(W).astype(np.float32)
        col_sum = bin_.sum(axis=0).astype(np.float32)
        total = col_sum.sum()
        if total < 1e-6:
            cc = 0.5
        else:
            cc = float((xs * col_sum).sum() / total) / max(1, W - 1)
        return [float(n_holes), float(thr), float(bhr), float(ud), float(ld),
                float(left_mid), float(right_mid), float(cc)]
    except Exception:
        return [0.0] * 8
