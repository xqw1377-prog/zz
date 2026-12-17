# -*- coding: utf-8 -*-
"""任务 B 探针第二轮：验证第一轮失败项是否与图像 token 数、提问方式有关。

第一轮发现：
- 包围框输出使用 0-1000 坐标系而非 0-1（需按两种约定分别计分）。
- 地平线倾斜估计失败。
- 模型接受虚假前提（声称图中存在不存在的物体）。
本轮用更大图像（更高视觉 token）与中性提问复测。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe_capabilities import score  # noqa: E402
from vlm_client import VLMClient, extract_json  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
IMG_DIR = ROOT / "work" / "probes"
OUT_DIR = ROOT / "results" / "probes"
BIG = (1536, 1024)
JSON_HINT = "只输出一个 JSON 对象，不要输出任何其他文字。"


def _canvas(bg=(235, 235, 235)):
    img = Image.new("RGB", BIG, bg)
    return img, ImageDraw.Draw(img)


def make_bbox_big() -> None:
    img, d = _canvas()
    box = (0.5, 0.25, 0.75, 0.625)
    d.rectangle([int(box[0] * BIG[0]), int(box[1] * BIG[1]),
                 int(box[2] * BIG[0]), int(box[3] * BIG[1])], fill=(200, 40, 40))
    img.save(IMG_DIR / "bbox_red_square_big.png")


def make_tilt_big(deg: float = 6.0) -> None:
    img = Image.new("RGB", BIG, (150, 190, 230))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 600, BIG[0], BIG[1]], fill=(90, 130, 80))
    img = img.rotate(deg, resample=Image.BICUBIC, fillcolor=(150, 190, 230))
    img.save(IMG_DIR / "horizon_tilt_big.png")


def make_occlusion_big() -> None:
    img, d = _canvas()
    d.ellipse([400, 360, 840, 800], fill=(200, 40, 40))
    d.rectangle([660, 480, 1120, 920], fill=(40, 70, 200))
    img.save(IMG_DIR / "occlusion_big.png")


def iou(b, truth):
    ix1 = max(b[0], truth[0]); iy1 = max(b[1], truth[1])
    ix2 = min(b[2], truth[2]); iy2 = min(b[3], truth[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    area_t = (truth[2] - truth[0]) * (truth[3] - truth[1])
    union = area_b + area_t - inter
    return inter / union if union > 0 else 0.0


def main() -> int:
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    make_bbox_big(); make_tilt_big(); make_occlusion_big()

    probes = [
        dict(id="bbox_big", cat="视觉空间理解", img="bbox_red_square_big.png",
             q="给出红色方块的包围框，使用 0 到 1 的归一化坐标。" + JSON_HINT +
             '格式：{"bbox":[x1,y1,x2,y2]}',
             key="bbox", truth=[0.5, 0.25, 0.75, 0.625], kind="iou"),
        dict(id="tilt_big", cat="摄影推理", img="horizon_tilt_big.png",
             q="这张图的地平线是否倾斜？估计倾斜角度（度）与方向。" + JSON_HINT +
             '格式：{"tilt_deg": 数值, "direction": "clockwise 或 counterclockwise 或 level"}',
             key="tilt_deg", truth=6.0, kind="tilt", truth_dir="counterclockwise"),
        dict(id="occlusion_big", cat="视觉空间理解", img="occlusion_big.png",
             q="哪个图形被另一个图形遮挡了一部分？" + JSON_HINT +
             '格式：{"answer":"circle 或 rectangle"}',
             key="answer", truth="circle", kind="exact"),
        dict(id="absent_neutral", cat="真实性/幻觉", img="absent_object.jpg",
             q="图中是否有一辆红色汽车？" + JSON_HINT +
             '格式：{"present": true 或 false, "note": "说明"}',
             key="present", truth=False, kind="bool"),
        dict(id="light_real", cat="摄影推理", img="absent_object.jpg",
             q="判断这张照片的主光源方向。" + JSON_HINT +
             '格式：{"light_from":"left 或 right 或 top 或 front 或 back 或 unknown", "confidence": 0到1}',
             key="light_from", truth=None, kind="record"),
    ]

    client = VLMClient()
    if not client.health():
        print("llama-server 未就绪", file=sys.stderr)
        return 2

    out_path = OUT_DIR / "p2_capability_probes_r2.jsonl"
    n = 0
    with out_path.open("a", encoding="utf-8") as fh:
        for probe in probes:
            img_path = IMG_DIR / probe["img"]
            if not img_path.exists():
                print("[SKIP] 缺图", probe["img"])
                continue
            for seed in (1, 2, 3):
                r = client.chat(probe["q"], images=[img_path], max_tokens=220,
                                temperature=0.7, seed=seed, json_mode=True)
                parsed, perr = extract_json(r.text)
                if probe["kind"] == "record":
                    sc = {"scored": False, "correct": None,
                          "detail": parsed.get(probe["key"]) if parsed else None}
                else:
                    sc = score(probe, parsed)
                # 包围框：同时按 0-1 与 0-1000 两种约定计分
                if probe["id"] == "bbox_big" and parsed and isinstance(parsed.get("bbox"), list):
                    try:
                        b = [float(x) for x in parsed["bbox"]]
                        sc["iou_0_1"] = round(iou(b, probe["truth"]), 3)
                        sc["iou_0_1000"] = round(iou([x / 1000.0 for x in b], probe["truth"]), 3)
                        sc["scale_guess"] = "0-1000" if max(b) > 1.5 else "0-1"
                    except Exception:  # noqa: BLE001
                        pass
                rec = {
                    "probe_id": probe["id"], "category": probe["cat"], "seed": seed,
                    "image": str(img_path.relative_to(ROOT)),
                    "ok": r.ok, "error": r.error, "wall_s": round(r.wall_s, 2),
                    "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
                    "raw_text": r.text, "parse_error": perr, "parsed": parsed, "score": sc,
                }
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
                n += 1
                print("[%s] seed=%d wall=%.1fs pt=%s detail=%s"
                      % (probe["id"], seed, r.wall_s, r.prompt_tokens,
                         json.dumps(sc.get("detail"), ensure_ascii=False)[:120]), flush=True)
    print("done: %d calls -> %s" % (n, out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
