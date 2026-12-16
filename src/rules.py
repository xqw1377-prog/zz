# -*- coding: utf-8 -*-
"""
规则基线（经典计算机视觉，无任何神经网络）。

显著性：谱残差法（Hou & Zhang, CVPR 2007），纯 numpy/scipy 实现。
主体核心：全图显著性最高的 2% 像素。

特征（全部在候选框上计算，坐标为原图像素）：
  subj_keep   主体核心落在框内的比例（越高越好，=主体完整性）
  subj_cut    主体核心落在框边缘带（短边 5%）内的比例（越低越好，=主体被切）
  thirds      主体质心到最近三分法power point的归一化距离（越低越好）
  sharp       拉普拉斯方差相对全画幅的比值（越高越好）
  exposure    曝光偏离与过曝/欠曝比例的惩罚项（越低越好）
  aspect_ok   宽高比是否属于常见比例集合
  small_area  面积比例是否低于 0.30（退化裁切标记）

规则总分权重为先验固定值，不在实验结果上做任何调参。
"""
import numpy as np
from scipy import ndimage

SAL_LONG = 256
SUBJ_TOP_PCT = 0.02
BORDER_FRAC = 0.05
SMALL_AREA = 0.30
COMMON_ASPECTS = {"orig", "3:2", "4:3", "16:9", "1:1", "4:5"}

# 先验权重（固定）
W_SUBJ_KEEP = 0.30
W_SUBJ_CUT = 0.25
W_THIRDS = 0.20
W_SHARP = 0.10
W_EXPOSURE = 0.10
W_ASPECT = 0.05

POWER_POINTS = [(1 / 3, 1 / 3), (2 / 3, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 2 / 3)]


def to_gray_small(im, long_side=SAL_LONG):
    g = im.convert("L")
    w, h = g.size
    s = long_side / float(max(w, h))
    g = g.resize((max(8, round(w * s)), max(8, round(h * s))), Image_BILINEAR())
    return np.asarray(g, dtype=np.float32) / 255.0


def Image_BILINEAR():
    from PIL import Image
    return Image.BILINEAR


def spectral_residual_saliency(gray):
    f = np.fft.fft2(gray)
    amp = np.abs(f)
    log_amp = np.log(amp + 1e-8)
    phase = np.angle(f)
    avg = ndimage.uniform_filter(log_amp, size=3, mode="nearest")
    sr = log_amp - avg
    sal = np.abs(np.fft.ifft2(np.exp(sr + 1j * phase))) ** 2
    sal = ndimage.gaussian_filter(sal, sigma=3, mode="nearest")
    sal = np.maximum(sal, 0)
    tot = sal.sum()
    if tot <= 0:
        sal = np.ones_like(sal) / sal.size
    else:
        sal = sal / tot
    return sal.astype(np.float64)


class RuleContext(object):
    """针对一张原图预计算显著性、主体核心掩码与全画幅锐度基准。"""

    def __init__(self, im):
        self.W, self.H = im.size
        gray = to_gray_small(im)
        self.sh, self.sw = gray.shape
        self.sal = spectral_residual_saliency(gray)
        flat = np.sort(self.sal.ravel())[::-1]
        k = max(1, int(round(flat.size * SUBJ_TOP_PCT)))
        thr = flat[k - 1]
        self.subj = (self.sal >= thr)
        self.subj_mass = float(self.sal[self.subj].sum())
        if self.subj_mass <= 0:
            self.subj_mass = 1e-9
        ys, xs = np.nonzero(self.subj)
        wts = self.sal[ys, xs]
        self.subj_cx = float((xs * wts).sum() / wts.sum()) / self.sw
        self.subj_cy = float((ys * wts).sum() / wts.sum()) / self.sh
        self.full_sharp = self._lapvar(im)
        self.full_gray_mean = float(np.asarray(im.convert("L"), dtype=np.float32).mean() / 255.0)

    @staticmethod
    def _lapvar(im):
        g = to_gray_small(im, long_side=384)
        lap = ndimage.laplace(g, mode="nearest")
        return float(lap.var()) + 1e-12

    def features(self, im_crop, box, aspect_name):
        x1, y1, x2, y2 = box
        sx = self.sw / float(self.W)
        sy = self.sh / float(self.H)
        cx1, cy1 = int(np.floor(x1 * sx)), int(np.floor(y1 * sy))
        cx2, cy2 = int(np.ceil(x2 * sx)), int(np.ceil(y2 * sy))
        cx2 = min(max(cx2, cx1 + 1), self.sw)
        cy2 = min(max(cy2, cy1 + 1), self.sh)

        sub = self.sal[cy1:cy2, cx1:cx2]
        subj_sub = self.subj[cy1:cy2, cx1:cx2]

        subj_keep = float(self.sal[cy1:cy2, cx1:cx2][subj_sub].sum() / self.subj_mass)

        bw = max(1, int(round((cx2 - cx1) * BORDER_FRAC)))
        bh = max(1, int(round((cy2 - cy1) * BORDER_FRAC)))
        border = np.zeros_like(subj_sub)
        # 只有当裁切边不与原图边缘重合时，这条边才真的"切"掉了内容。
        # 与原图边缘重合的一侧不计入（全画幅因此 subj_cut = 0，语义正确）。
        if x1 > 0:
            border[:, :bw] = True
        if x2 < self.W:
            border[:, -bw:] = True
        if y1 > 0:
            border[:bh, :] = True
        if y2 < self.H:
            border[-bh:, :] = True
        subj_cut = float(self.sal[cy1:cy2, cx1:cx2][subj_sub & border].sum() / self.subj_mass)


        ys, xs = np.nonzero(subj_sub)
        if len(xs) > 0:
            wts = sub[ys, xs]
            ccx = float((xs * wts).sum() / wts.sum()) / float(cx2 - cx1)
            ccy = float((ys * wts).sum() / wts.sum()) / float(cy2 - cy1)
        else:
            ccx, ccy = 0.5, 0.5
        dmin = min(np.hypot(ccx - px, ccy - py) for px, py in POWER_POINTS)
        thirds = float(min(1.0, dmin / 0.4714))  # 0.4714 = 画面中心到power point的距离

        sharp = self._lapvar(im_crop) / self.full_sharp
        sharp_norm = float(min(1.0, sharp))

        g = np.asarray(im_crop.convert("L"), dtype=np.float32) / 255.0
        clip = float(((g < 0.02) | (g > 0.98)).mean())
        exposure_pen = float(min(1.0, abs(g.mean() - 0.5) * 1.2 + clip * 2.0))

        area_ratio = ((x2 - x1) * (y2 - y1)) / float(self.W * self.H)
        aspect_ok = 1.0 if aspect_name in COMMON_ASPECTS else 0.0
        small_area = 1.0 if area_ratio < SMALL_AREA else 0.0

        score = (W_SUBJ_KEEP * subj_keep
                 + W_SUBJ_CUT * (1.0 - subj_cut)
                 + W_THIRDS * (1.0 - thirds)
                 + W_SHARP * sharp_norm
                 + W_EXPOSURE * (1.0 - exposure_pen)
                 + W_ASPECT * aspect_ok)

        return {
            "subj_keep": round(subj_keep, 6),
            "subj_cut": round(subj_cut, 6),
            "thirds_dist": round(thirds, 6),
            "sharp_ratio": round(sharp, 6),
            "exposure_pen": round(exposure_pen, 6),
            "aspect_ok": aspect_ok,
            "small_area": small_area,
            "rule_score": round(float(score), 6),
        }
