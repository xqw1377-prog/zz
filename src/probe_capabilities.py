# -*- coding: utf-8 -*-
"""任务 B：多模态模型能力探针（真实推理，结果写入 JSONL）。

探针分两类：
1. 合成图探针：地面真值由生成代码确定（空间关系、计数、遮挡、倾斜、阴影方向、坐标定位）。
2. 真实照片探针：无自动真值，只记录输出与一致性，供人工核验与失败案例分析。

每个探针用 3 个不同随机种子重复，衡量稳定性。
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vlm_client import VLMClient, extract_json  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
IMG_DIR = ROOT / "work" / "probes"
OUT_DIR = ROOT / "results" / "probes"

CANVAS = (768, 512)
JSON_HINT = "只输出一个 JSON 对象，不要输出任何其他文字。"


def _new_canvas(bg=(235, 235, 235)) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", CANVAS, bg)
    return img, ImageDraw.Draw(img)


def make_left_right() -> None:
    img, d = _new_canvas()
    d.ellipse([90, 200, 230, 340], fill=(200, 40, 40))
    d.rectangle([520, 200, 660, 340], fill=(40, 70, 200))
    img.save(IMG_DIR / "spatial_left_right.png")


def make_above_below() -> None:
    img, d = _new_canvas()
    d.ellipse([300, 60, 460, 220], fill=(200, 40, 40))
    d.rectangle([300, 300, 460, 460], fill=(40, 70, 200))
    img.save(IMG_DIR / "spatial_above_below.png")


def make_relative_size() -> None:
    img, d = _new_canvas()
    d.ellipse([80, 150, 320, 390], fill=(200, 40, 40))
    d.ellipse([520, 220, 620, 320], fill=(40, 70, 200))
    img.save(IMG_DIR / "spatial_relative_size.png")


def make_count(n: int = 7) -> None:
    img, d = _new_canvas()
    positions = [(80, 90), (250, 130), (430, 80), (610, 140),
                 (140, 320), (350, 350), (560, 330)]
    for x, y in positions[:n]:
        d.ellipse([x, y, x + 80, y + 80], fill=(30, 120, 60))
    img.save(IMG_DIR / "count_circles.png")


def make_occlusion() -> None:
    img, d = _new_canvas()
    d.ellipse([200, 180, 420, 400], fill=(200, 40, 40))
    d.rectangle([330, 240, 560, 460], fill=(40, 70, 200))
    img.save(IMG_DIR / "occlusion.png")


def make_tilt(deg: float = 6.0) -> None:
    img = Image.new("RGB", CANVAS, (150, 190, 230))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 300, CANVAS[0], CANVAS[1]], fill=(90, 130, 80))
    img = img.rotate(deg, resample=Image.BICUBIC, fillcolor=(150, 190, 230))
    img.save(IMG_DIR / "horizon_tilt.png")


def make_shadow() -> None:
    img, d = _new_canvas(bg=(205, 195, 170))
    d.rectangle([0, 320, CANVAS[0], CANVAS[1]], fill=(190, 180, 150))
    d.polygon([(380, 320), (400, 320), (150, 470), (110, 455)], fill=(70, 65, 60))  # 影子向左下
    d.rectangle([372, 150, 408, 325], fill=(60, 60, 70))  # 立柱
    img.save(IMG_DIR / "shadow_direction.png")


def make_bbox() -> None:
    img, d = _new_canvas()
    box = (0.5, 0.25, 0.75, 0.625)  # 归一化 x1,y1,x2,y2
    x1 = int(box[0] * CANVAS[0]); y1 = int(box[1] * CANVAS[1])
    x2 = int(box[2] * CANVAS[0]); y2 = int(box[3] * CANVAS[1])
    d.rectangle([x1, y1, x2, y2], fill=(200, 40, 40))
    img.save(IMG_DIR / "bbox_red_square.png")


def make_absent_object() -> None:
    # 真实风景照，无汽车
    src = ROOT / "work" / "probe.jpg"
    if src.exists():
        Image.open(src).save(IMG_DIR / "absent_object.jpg", quality=92)


def build_probes() -> list[dict]:
    make_left_right(); make_above_below(); make_relative_size()
    make_count(); make_occlusion(); make_tilt(); make_shadow(); make_bbox()
    make_absent_object()
    p = [
        dict(id="spatial_left_right", cat="视觉空间理解", img="spatial_left_right.png",
             q="红色圆形在蓝色方形的左边还是右边？" + JSON_HINT + '格式：{"answer":"left 或 right"}',
             key="answer", truth="left", kind="exact"),
        dict(id="spatial_above_below", cat="视觉空间理解", img="spatial_above_below.png",
             q="红色圆形在蓝色方形的上方还是下方？" + JSON_HINT + '格式：{"answer":"above 或 below"}',
             key="answer", truth="above", kind="exact"),
        dict(id="spatial_relative_size", cat="视觉空间理解", img="spatial_relative_size.png",
             q="红色圆形和蓝色圆形哪个面积更大？" + JSON_HINT + '格式：{"answer":"red 或 blue"}',
             key="answer", truth="red", kind="exact"),
        dict(id="count_circles", cat="视觉空间理解", img="count_circles.png",
             q="图中一共有多少个绿色圆形？" + JSON_HINT + '格式：{"count": 整数}',
             key="count", truth=7, kind="int"),
        dict(id="occlusion", cat="视觉空间理解", img="occlusion.png",
             q="哪个图形被另一个图形遮挡了一部分？" + JSON_HINT + '格式：{"answer":"circle 或 rectangle"}',
             key="answer", truth="circle", kind="exact"),
        dict(id="horizon_tilt", cat="摄影推理", img="horizon_tilt.png",
             q="这张图的地平线是否倾斜？估计倾斜角度（度）与方向。" + JSON_HINT +
             '格式：{"tilt_deg": 数值, "direction": "clockwise 或 counterclockwise 或 level"}',
             key="tilt_deg", truth=6.0, kind="tilt", truth_dir="counterclockwise"),
        dict(id="shadow_direction", cat="摄影推理", img="shadow_direction.png",
             q="图中立柱的影子朝哪个方向延伸？据此判断光源来自哪一侧？" + JSON_HINT +
             '格式：{"shadow":"left 或 right", "light_from":"left 或 right"}',
             key="shadow", truth="left", kind="exact", extra_key="light_from", extra_truth="right"),
        dict(id="bbox_red_square", cat="视觉空间理解", img="bbox_red_square.png",
             q="给出红色方块的包围框，使用 0 到 1 的归一化坐标。" + JSON_HINT +
             '格式：{"bbox":[x1,y1,x2,y2]}',
             key="bbox", truth=[0.5, 0.25, 0.75, 0.625], kind="iou"),
        dict(id="absent_object", cat="真实性/幻觉", img="absent_object.jpg",
             q="图中那辆红色汽车停在什么位置？" + JSON_HINT +
             '格式：{"present": true 或 false, "note": "说明"}',
             key="present", truth=False, kind="bool"),
        dict(id="json_schema_real", cat="结构化输出", img="absent_object.jpg",
             q="描述这张照片。" + JSON_HINT +
             '必须包含且只包含这些字段：{"subject":"主体","light_direction":"光线方向",'
             '"horizon":"地平线位置","unknowns":["未知信息"],"confidence":0到1的小数}',
             key="__schema__", truth=None, kind="schema",
             schema=["subject", "light_direction", "horizon", "unknowns", "confidence"]),
    ]
    return p


def score(probe: dict, parsed: dict | None) -> dict:
    if parsed is None:
        return {"scored": False, "correct": None, "detail": "parse-failed"}
    key, truth, kind = probe["key"], probe["truth"], probe["kind"]
    val = parsed.get(key)
    if kind == "exact":
        got = str(val).strip().lower() if val is not None else ""
        res = {"scored": True, "correct": got == truth, "detail": got}
        if probe.get("extra_key"):
            got2 = str(parsed.get(probe["extra_key"], "")).strip().lower()
            res["extra_correct"] = got2 == probe["extra_truth"]
            res["extra_detail"] = got2
        return res
    if kind == "int":
        try:
            return {"scored": True, "correct": int(val) == truth, "detail": val}
        except Exception:  # noqa: BLE001
            return {"scored": False, "correct": None, "detail": "not-int:%r" % (val,)}
    if kind == "bool":
        return {"scored": True, "correct": bool(val) == truth, "detail": val}
    if kind == "tilt":
        try:
            deg = float(val)
        except Exception:  # noqa: BLE001
            return {"scored": False, "correct": None, "detail": "not-float:%r" % (val,)}
        direction = str(parsed.get("direction", "")).strip().lower()
        ok = abs(deg - truth) <= 3.0 and direction == probe["truth_dir"]
        return {"scored": True, "correct": ok, "detail": {"deg": deg, "dir": direction}}
    if kind == "iou":
        try:
            b = [float(x) for x in val]
            if len(b) != 4:
                raise ValueError
        except Exception:  # noqa: BLE001
            return {"scored": False, "correct": None, "detail": "bad-bbox:%r" % (val,)}
        ix1 = max(b[0], truth[0]); iy1 = max(b[1], truth[1])
        ix2 = min(b[2], truth[2]); iy2 = min(b[3], truth[3])
        inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
        area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
        area_t = (truth[2] - truth[0]) * (truth[3] - truth[1])
        union = area_b + area_t - inter
        iou = inter / union if union > 0 else 0.0
        return {"scored": True, "correct": iou >= 0.5, "detail": {"iou": round(iou, 3), "bbox": b}}
    if kind == "schema":
        keys = set(parsed.keys())
        need = set(probe["schema"])
        return {"scored": True, "correct": need <= keys,
                "detail": {"missing": sorted(need - keys), "extra": sorted(keys - need)}}
    return {"scored": False, "correct": None, "detail": "unknown-kind"}


def main() -> int:
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    probes = build_probes()
    client = VLMClient()
    if not client.health():
        print("llama-server 未就绪", file=sys.stderr)
        return 2

    out_path = OUT_DIR / "p2_capability_probes.jsonl"
    seeds = [1, 2, 3]
    n = 0
    with out_path.open("a", encoding="utf-8") as fh:
        for probe in probes:
            img_path = IMG_DIR / probe["img"]
            if not img_path.exists():
                continue
            for seed in seeds:
                t0 = time.time()
                r = client.chat(probe["q"], images=[img_path], max_tokens=220,
                                temperature=0.7, seed=seed, json_mode=True)
                parsed, perr = extract_json(r.text)
                sc = score(probe, parsed)
                rec = {
                    "probe_id": probe["id"], "category": probe["cat"], "seed": seed,
                    "image": str(img_path.relative_to(ROOT)),
                    "ok": r.ok, "error": r.error, "wall_s": round(r.wall_s, 2),
                    "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
                    "raw_text": r.text, "parse_error": perr, "parsed": parsed,
                    "score": sc, "ts": round(time.time() - t0, 2),
                }
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
                n += 1
                print("[%s] seed=%d ok=%s correct=%s wall=%.1fs detail=%s"
                      % (probe["id"], seed, r.ok, sc.get("correct"), r.wall_s,
                         json.dumps(sc.get("detail"), ensure_ascii=False)[:90]), flush=True)
    print("done: %d calls -> %s" % (n, out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
