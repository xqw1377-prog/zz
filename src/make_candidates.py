# -*- coding: utf-8 -*-
"""为每个场景生成构图候选，并渲染带编号的对比图。

混淆控制（对应工单任务 D）：
  - 所有候选统一 3:2 画幅；
  - 所有候选统一输出像素尺寸（900x600），因此不存在分辨率优势；
  - “最大取景”候选只是六个候选之一，不再天然占优；
  - 主体完整性作为记录属性（主体保留比例、是否被裁切、边缘余量），
    由独立于被测模型的检测器与显著性算法给出，仅用于混淆记录与规则基线。

主体标注来源：
  - 检测框：torchvision fasterrcnn_resnet50_fpn（BSD-3 代码，COCO 训练权重），
    环境人像场景优先取人物，其他场景接受任意 COCO 类别；
  - 显著区域代理：谱残差显著性（numpy FFT 实现）的加权质心 + 固定相对尺寸窗口。
    仅作为代理指标，不是主体真值。

修订记录：初版用「显著度前 10% 像素外接框」作主体框，实测在 45/45 个景观场景中
退化为整幅画面，导致主体完整性记录恒为「被切断」、主体锚定候选 F 与 E 几何重复。
现改为固定尺寸代理窗口，并把 F 的缩放从 0.62 调整为 0.70 以避免与 E 重复。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples" / "p2"
CAND_DIR = SAMPLES / "candidates"
SHEET_DIR = SAMPLES / "sheets"

ASPECT = 3.0 / 2.0
CAND_SIZE = (900, 600)      # 3:2，候选存档尺寸
TILE_SIZE = (288, 192)      # 3:2，对比图单格尺寸（控制视觉 token 数量）
LABEL_H = 28
GRID = (3, 2)
LETTERS = "ABCDEF"

# 候选规格：scale 为相对最大 3:2 取景框的比例，center 为归一化中心点
CAND_SPEC = [
    {"id": "A", "scale": 1.00, "center": (0.50, 0.50), "note": "最大取景（3:2 全幅）"},
    {"id": "B", "scale": 0.82, "center": (0.50, 0.50), "note": "居中略收"},
    {"id": "C", "scale": 0.82, "center": (0.33, 0.38), "note": "偏左上"},
    {"id": "D", "scale": 0.82, "center": (0.67, 0.62), "note": "偏右下"},
    {"id": "E", "scale": 0.62, "center": (0.50, 0.50), "note": "居中收紧"},
    {"id": "F", "scale": 0.70, "center": None, "note": "主体/显著区域锚定"},
]


def load_font(size: int):
    for name in ("arialbd.ttf", "arial.ttf", "msyhbd.ttc", "msyh.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:  # noqa: BLE001
            continue
    return ImageFont.load_default()


def base_3x2_box(w: int, h: int) -> tuple[float, float, float, float]:
    """返回源图中最大 3:2 区域的归一化框。"""
    if w / h > ASPECT:
        bw = h * ASPECT
        x0 = (w - bw) / 2.0
        return (x0 / w, 0.0, (x0 + bw) / w, 1.0)
    bh = w / ASPECT
    y0 = (h - bh) / 2.0
    return (0.0, y0 / h, 1.0, (y0 + bh) / h)


def make_box(base, scale: float, center) -> list[float]:
    bx0, by0, bx1, by1 = base
    bw, bh = (bx1 - bx0) * scale, (by1 - by0) * scale
    cx = bx0 + (bx1 - bx0) * center[0]
    cy = by0 + (by1 - by0) * center[1]
    x0 = min(max(cx - bw / 2.0, bx0), bx1 - bw)
    y0 = min(max(cy - bh / 2.0, by0), by1 - bh)
    return [round(x0, 5), round(y0, 5), round(x0 + bw, 5), round(y0 + bh, 5)]


def spectral_saliency(gray: np.ndarray) -> np.ndarray:
    """谱残差显著性，返回 0..1 的显著图。"""
    small = np.asarray(Image.fromarray(gray).resize((128, 128), Image.BILINEAR), dtype=np.float32)
    f = np.fft.fft2(small)
    log_amp = np.log(np.abs(f) + 1e-8)
    phase = np.angle(f)
    avg = np.zeros_like(log_amp)
    k = 3
    pad = np.pad(log_amp, k, mode="edge")
    for dy in range(-k, k + 1):
        for dx in range(-k, k + 1):
            avg += pad[k + dy:k + dy + log_amp.shape[0], k + dx:k + dx + log_amp.shape[1]]
    avg /= (2 * k + 1) ** 2
    sal = np.fft.ifft2(np.exp(log_amp - avg + 1j * phase))
    sal = np.abs(sal) ** 2
    sal = (sal - sal.min()) / (sal.max() - sal.min() + 1e-8)
    return np.asarray(Image.fromarray((sal * 255).astype(np.uint8)).resize(
        (gray.shape[1], gray.shape[0]), Image.BILINEAR), dtype=np.float32) / 255.0


def _blur(arr: np.ndarray, radius: int = 24) -> np.ndarray:
    """简单盒式模糊（两次），用于让显著图聚成紧凑区域。"""
    out = arr.astype(np.float32)
    for _ in range(2):
        csum = np.cumsum(np.pad(out, ((radius, radius), (0, 0)), mode="edge"), axis=0)
        out = (csum[2 * radius:] - csum[:-2 * radius]) / (2 * radius)
        csum = np.cumsum(np.pad(out, ((0, 0), (radius, radius)), mode="edge"), axis=1)
        out = (csum[:, 2 * radius:] - csum[:, :-2 * radius]) / (2 * radius)
    return out


def salient_top_box(sal: np.ndarray, top_frac: float = 0.10) -> list[float] | None:
    """返回显著度最高的 top_frac 像素的外接框（归一化）。仅作诊断记录。

    实测发现：谱残差显著性在风光场景常呈弥散分布，该外接框在 45/45 个景观场景中
    退化为整幅画面，使「主体完整性」记录与「主体锚定」候选同时失效，因此不再用作主体框。
    """
    blurred = _blur(sal, radius=24)
    flat = blurred.ravel()
    if flat.sum() <= 0:
        return None
    k = max(1, int(len(flat) * top_frac))
    idx = np.argpartition(flat, -k)[-k:]
    ys, xs = np.unravel_index(idx, blurred.shape)
    h, w = blurred.shape
    return [round(xs.min() / w, 5), round(ys.min() / h, 5),
            round((xs.max() + 1) / w, 5), round((ys.max() + 1) / h, 5)]


def salient_centroid(sal: np.ndarray) -> tuple[float, float] | None:
    """显著度加权质心（归一化坐标）。"""
    blurred = _blur(sal, radius=24)
    total = float(blurred.sum())
    if total <= 0:
        return None
    h, w = blurred.shape
    ys = np.arange(h, dtype=np.float32)[:, None]
    xs = np.arange(w, dtype=np.float32)[None, :]
    cx = float((blurred * xs).sum() / total) / w
    cy = float((blurred * ys).sum() / total) / h
    return (round(cx, 5), round(cy, 5))


def proxy_box(base, centroid, win: float = 0.36) -> list[float] | None:
    """显著区域代理框：以显著度质心为中心、固定相对尺寸的窗口，夹在最大 3:2 取景内。

    固定尺寸保证代理框恒小于最大取景（win < 1），因此主体保留比例、是否被切断、
    边缘余量三个记录量都不会在最大取景处必然取最优。
    该框只是代理指标，不是主体真值。
    """
    if centroid is None:
        return None
    bx0, by0, bx1, by1 = base
    bw, bh = (bx1 - bx0) * win, (by1 - by0) * win
    cx = bx0 + (bx1 - bx0) * centroid[0]
    cy = by0 + (by1 - by0) * centroid[1]
    x0 = min(max(cx - bw / 2.0, bx0), bx1 - bw)
    y0 = min(max(cy - bh / 2.0, by0), by1 - bh)
    return [round(x0, 5), round(y0, 5), round(x0 + bw, 5), round(y0 + bh, 5)]


def iou(a, b) -> float:
    i = inter_area(a, b)
    u = box_area(a) + box_area(b) - i
    return i / u if u > 0 else 0.0


_DET = None


def _detector():
    global _DET
    if _DET is None:
        from torchvision.models.detection import (fasterrcnn_resnet50_fpn,
                                                  FasterRCNN_ResNet50_FPN_Weights)
        _DET = fasterrcnn_resnet50_fpn(weights=FasterRCNN_ResNet50_FPN_Weights.DEFAULT,
                                       box_score_thresh=0.5)
        _DET.eval()
    return _DET


def detect_subject(img: Image.Image, prefer_person: bool) -> dict:
    """用 torchvision 预训练检测器找主体框。

    环境人像场景优先取人物；其他场景接受任意 COCO 类别（动物、船只、车辆等）。
    检测器与被测多模态模型相互独立，标注结果只用于混淆记录与规则基线，不作为优劣判据。
    """
    try:
        import torch
        from torchvision.models.detection import FasterRCNN_ResNet50_FPN_Weights
    except Exception as exc:  # noqa: BLE001
        return {"error": "import failed: %s" % exc}
    try:
        model = _detector()
        cats = FasterRCNN_ResNet50_FPN_Weights.DEFAULT.meta["categories"]
        tensor = torch.from_numpy(np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0).permute(2, 0, 1)
        with torch.no_grad():
            out = model([tensor])[0]
        w, h = img.size
        dets = []
        for label, score, box in zip(out["labels"], out["scores"], out["boxes"]):
            x1, y1, x2, y2 = [float(v) for v in box]
            area = (x2 - x1) * (y2 - y1)
            name = cats[int(label)] if int(label) < len(cats) else str(int(label))
            dets.append({"label": name, "score": round(float(score), 4),
                         "area_px": round(area, 1),
                         "box": [round(x1 / w, 5), round(y1 / h, 5), round(x2 / w, 5), round(y2 / h, 5)]})
        persons = [d for d in dets if d["label"] == "person"]
        pool = persons if (prefer_person and persons) else dets
        if not pool:
            return {"detections": 0, "person_count": 0}
        best = max(pool, key=lambda d: d["area_px"])
        best["kind"] = "person" if best["label"] == "person" else "object"
        best["person_count"] = len(persons)
        best["detections"] = len(dets)
        return best
    except Exception as exc:  # noqa: BLE001
        return {"error": repr(exc)[:200]}


def inter_area(a, b) -> float:
    ix1 = max(a[0], b[0]); iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2]); iy2 = min(a[3], b[3])
    return max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)


def box_area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def subject_metrics(cand_box, subj_box) -> dict:
    if subj_box is None:
        return {"subject_retained": None, "subject_cut": None, "edge_clearance": None}
    sa = box_area(subj_box)
    retained = inter_area(cand_box, subj_box) / sa if sa > 0 else 0.0
    cut = not (cand_box[0] <= subj_box[0] and cand_box[1] <= subj_box[1]
               and cand_box[2] >= subj_box[2] and cand_box[3] >= subj_box[3])
    cw = cand_box[2] - cand_box[0]; ch = cand_box[3] - cand_box[1]
    clearance = min(subj_box[0] - cand_box[0], cand_box[2] - subj_box[2],
                    subj_box[1] - cand_box[1], cand_box[3] - subj_box[3])
    norm = clearance / min(cw, ch) if min(cw, ch) > 0 else 0.0
    return {"subject_retained": round(retained, 4), "subject_cut": bool(cut),
            "edge_clearance": round(max(0.0, min(norm, 0.15) / 0.15), 4)}


def render_sheet(tiles: list[tuple[str, Image.Image]], out_path: Path) -> None:
    cols, rows = GRID
    tw, th = TILE_SIZE
    sheet_w = cols * tw
    sheet_h = rows * (th + LABEL_H)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    font = load_font(20)
    for i, (letter, im) in enumerate(tiles):
        r, c = divmod(i, cols)
        x = c * tw
        y = r * (th + LABEL_H)
        d.rectangle([x, y, x + tw - 1, y + LABEL_H - 1], fill=(24, 24, 24))
        d.text((x + 8, y + 1), letter, fill=(255, 220, 60), font=font)
        sheet.paste(im.resize(TILE_SIZE, Image.LANCZOS), (x, y + LABEL_H))
    sheet.save(out_path, quality=92)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--curation", default=str(SAMPLES / "curation.json"))
    args = ap.parse_args()

    curation = json.loads(Path(args.curation).read_text(encoding="utf-8"))
    keep = [c for c in curation["items"] if c.get("decision") == "keep"]
    CAND_DIR.mkdir(parents=True, exist_ok=True)
    SHEET_DIR.mkdir(parents=True, exist_ok=True)

    scenes = []
    for idx, item in enumerate(keep):
        src = ROOT / item["file"]
        img = Image.open(src).convert("RGB")
        w, h = img.size
        small = img.copy()
        small.thumbnail((1024, 1024))
        gray = np.asarray(small.convert("L"))
        sal = spectral_saliency(gray)
        sbox_raw = salient_top_box(sal)
        centroid = salient_centroid(sal)
        base = base_3x2_box(w, h)
        pbox = proxy_box(base, centroid)
        det = detect_subject(img, prefer_person=item.get("scene_type") == "environmental_portrait")
        subj_box = None
        subj_kind = "none"
        if isinstance(det, dict) and "box" in det:
            subj_box = det["box"]; subj_kind = det["kind"]
        elif pbox is not None:
            subj_box = pbox; subj_kind = "salient_proxy"
        has_person = bool(isinstance(det, dict) and det.get("person_count", 0) > 0)

        anchor = (0.5, 0.5)
        if subj_box is not None:
            anchor = ((subj_box[0] + subj_box[2]) / 2.0, (subj_box[1] + subj_box[3]) / 2.0)

        scene_id = "S%03d" % (idx + 1)
        scene_dir = CAND_DIR / scene_id
        scene_dir.mkdir(parents=True, exist_ok=True)
        cands = []
        tiles = []
        for spec in CAND_SPEC:
            center = spec["center"] if spec["center"] is not None else anchor
            box = make_box(base, spec["scale"], center)
            px = (int(round(box[0] * w)), int(round(box[1] * h)),
                  int(round(box[2] * w)), int(round(box[3] * h)))
            crop = img.crop(px).resize(CAND_SIZE, Image.LANCZOS)
            crop.save(scene_dir / ("%s.jpg" % spec["id"]), quality=92)
            tiles.append((spec["id"], crop))
            cands.append({
                "id": spec["id"], "note": spec["note"], "box": box,
                "scale": spec["scale"], "center": [round(center[0], 4), round(center[1], 4)],
                "pixel_size": [CAND_SIZE[0], CAND_SIZE[1]],
                "source_pixel_box": list(px),
                **subject_metrics(box, subj_box),
            })
        sheet_path = SHEET_DIR / ("%s.jpg" % scene_id)
        render_sheet(tiles, sheet_path)
        dups = []
        for i in range(len(cands)):
            for j in range(i + 1, len(cands)):
                if iou(cands[i]["box"], cands[j]["box"]) > 0.97:
                    dups.append([cands[i]["id"], cands[j]["id"]])
        if dups:
            print("  WARN %s 候选几何重复: %s" % (scene_id, dups), flush=True)

        scenes.append({
            "scene_id": scene_id,
            "source_file": item["file"],
            "title": item.get("title"),
            "license": item.get("license"),
            "source_size": [w, h],
            "scene_type": item.get("scene_type", "unknown"),
            "base_3x2_box": [round(v, 5) for v in base],
            "subject_box": subj_box,
            "subject_kind": subj_kind,
            "has_person": has_person,
            "subject_detection": det,
            "salient_box": pbox,
            "salient_box_raw_top10": sbox_raw,
            "salient_centroid": list(centroid) if centroid else None,
            "duplicate_candidates": dups,
            "sheet": str(sheet_path.relative_to(ROOT)).replace("\\", "/"),
            "candidates": cands,
        })
        print("[%d/%d] %s %s subj=%s person=%s" % (idx + 1, len(keep), scene_id,
                                                  item["file"][-40:], subj_kind, has_person),
              flush=True)

    out = SAMPLES / "scenes.json"
    out.write_text(json.dumps({"scenes": scenes}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("scenes: %d -> %s" % (len(scenes), out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
