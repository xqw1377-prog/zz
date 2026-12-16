# -*- coding: utf-8 -*-
"""
候选裁切方案生成器（确定性，无随机数）。

规则（先验固定，不在结果上调参）：
  - 高度比例 fy ∈ {1.00, 0.85, 0.70, 0.55}（相对原图高度）
  - 目标宽高比 ∈ {原图比例, 3:2, 4:3, 16:9, 1:1, 4:5}
  - 位置：x、y 方向各取 {0, 0.5, 1} × 可滑动余量
  - 以 IoU > 0.92 去重
  - 超出 MAX_N 时，按确定性步长抽样，并保证全画幅候选（id=0）一定保留

所有候选都是从同一张真实照片裁切得到的，不生成、不合成、不修改任何像素。
"""
from common import iou

SCALES = [1.00, 0.85, 0.70, 0.55]
ASPECTS = [("orig", None), ("3:2", 3 / 2), ("4:3", 4 / 3), ("16:9", 16 / 9),
           ("1:1", 1.0), ("4:5", 4 / 5)]
POSITIONS = [0.0, 0.5, 1.0]
DEDUP_IOU = 0.92
MAX_N = 40


def generate(W, H, max_n=MAX_N):
    """返回候选列表，每个元素含 id/box/scale/aspect/area_ratio。box 为整数像素 (x1,y1,x2,y2)。"""
    cands = []
    seen = {}
    exact = set()

    def add(box, scale, aspect_name):
        # 1) 全局禁止完全相同的框（宽幅比例在缩放后可能被裁到图宽，
        #    导致不同缩放档产生同一个框）。
        if box in exact:
            return
        # 2) 同一缩放档内按 IoU 去重：不同缩放档的框面积不同，属于 genuinely 不同的裁切方案。
        bucket = seen.setdefault(scale, [])
        for s in bucket:
            if iou(box, s) > DEDUP_IOU:
                return
        bucket.append(box)
        exact.add(box)
        x1, y1, x2, y2 = box
        cands.append({
            "id": len(cands),
            "box": [x1, y1, x2, y2],
            "scale": scale,
            "aspect": aspect_name,
            "area_ratio": round(((x2 - x1) * (y2 - y1)) / float(W * H), 6),
            "w": x2 - x1,
            "h": y2 - y1,
        })

    # 候选 0：全画幅（摄影师原始取景，本实验用作人类专家构图的代理标签）
    add((0, 0, W, H), 1.0, "orig")

    for scale in SCALES:
        for aname, ar in ASPECTS:
            if ar is None:
                ar = W / float(H)
            h = int(round(H * scale))
            w = int(round(h * ar))
            if w > W:
                w = W
                h = int(round(w / ar))
            if h > H:
                h = H
                w = int(round(h * ar))
            if w < 16 or h < 16:
                continue
            sx = W - w
            sy = H - h
            for px in POSITIONS:
                for py in POSITIONS:
                    x1 = int(round(sx * px))
                    y1 = int(round(sy * py))
                    add((x1, y1, x1 + w, y1 + h), scale, aname)

    if len(cands) > max_n:
        # 分层抽样：按 (scale, aspect) 分组轮流各取一个，保证比例与尺度覆盖均衡，
        # 并保证全画幅候选（id=0）一定保留。
        groups = {}
        for c in cands[1:]:
            key = (c["scale"], c["aspect"])
            groups.setdefault(key, []).append(c)
        keys = sorted(groups.keys())
        keep = [cands[0]]
        round_i = 0
        while len(keep) < max_n:
            added = False
            for k in keys:
                g = groups[k]
                if round_i < len(g):
                    keep.append(g[round_i])
                    added = True
                    if len(keep) >= max_n:
                        break
            if not added:
                break
            round_i += 1
        cands = sorted(keep, key=lambda c: (c["scale"] != 1.0, c["scale"], c["aspect"], c["box"]))
        # 保证全画幅排在 id=0
        cands.sort(key=lambda c: 0 if c["box"] == [0, 0, W, H] else 1)
        for new_id, c in enumerate(cands):
            c["id"] = new_id
    return cands

