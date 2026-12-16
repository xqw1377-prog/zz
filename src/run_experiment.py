# -*- coding: utf-8 -*-
"""
ZZ-P2-001 主实验：真实照片的构图候选裁切搜索与排序。

模式：
  --mode crops   对每张照片生成候选裁切，逐个计算规则基线特征与模型评分（核心实验）
  --mode full    只对每张照片的全画幅打分（用于同行评审标签判别实验）

所有候选都是从同一张真实照片裁切得到，不生成、不合成、不修改任何像素。
结果增量写入 results/<tag>_records.jsonl，异常写入 results/<tag>_failures.jsonl，
运行日志写入 logs/<tag>_run.jsonl。
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ.setdefault("TORCH_HOME", os.path.join(ROOT, "models", "torch"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models", "hf"))

import psutil  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from candidates import generate  # noqa: E402
from common import crop_box, load_image, now_utc, sha256_file  # noqa: E402
from models import ModelScorer  # noqa: E402
from rules import RuleContext  # noqa: E402

DEFAULT_MODELS = ["topiq_nr", "musiq-ava", "laion_aes"]
COLORS = {"full": (255, 255, 255), "rule": (255, 200, 0),
          "topiq_nr": (0, 200, 255), "musiq-ava": (255, 80, 200), "laion_aes": (80, 255, 120)}


def load_photo_list(manifest, group, exclude_idx):
    recs = json.load(open(os.path.join(ROOT, "samples", manifest), encoding="utf-8"))
    out = []
    for i, r in enumerate(recs):
        if i in exclude_idx:
            continue
        out.append((i, r))
    return out


def draw_visual(im, boxes, out_path, long_side=1024):
    W, H = im.size
    s = long_side / float(max(W, H))
    vis = im.resize((max(1, round(W * s)), max(1, round(H * s))), Image.LANCZOS)
    d = ImageDraw.Draw(vis)
    for label, box, color in boxes:
        x1, y1, x2, y2 = box
        d.rectangle([x1 * s, y1 * s, x2 * s - 1, y2 * s - 1], outline=color, width=3)
        d.text((x1 * s + 4, y1 * s + 4), label, fill=color)
    vis.save(out_path, quality=90)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["crops", "full"], default="crops")
    ap.add_argument("--manifest", default="manifest_pos.json")
    ap.add_argument("--group", default="pos")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--max-n", type=int, default=40)
    ap.add_argument("--models", default=",".join(DEFAULT_MODELS))
    ap.add_argument("--tag", default="crops_pos")
    ap.add_argument("--threads", type=int, default=12)
    ap.add_argument("--no-visuals", action="store_true")
    args = ap.parse_args()

    cur = json.load(open(os.path.join(ROOT, "samples", "curation.json"), encoding="utf-8"))
    exclude = {e["index"] for e in cur["%s_exclude" % args.group]}
    photos = load_photo_list(args.manifest, args.group, exclude)
    if args.limit:
        photos = photos[:args.limit]

    res_dir = os.path.join(ROOT, "results")
    log_dir = os.path.join(ROOT, "logs")
    vis_dir = os.path.join(res_dir, "visuals")
    for d in (res_dir, log_dir, vis_dir):
        os.makedirs(d, exist_ok=True)

    rec_path = os.path.join(res_dir, "%s_records.jsonl" % args.tag)
    fail_path = os.path.join(res_dir, "%s_failures.jsonl" % args.tag)
    run_path = os.path.join(log_dir, "%s_run.jsonl" % args.tag)

    def rlog(rec):
        with open(run_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(json.dumps(rec, ensure_ascii=False), flush=True)

    proc = psutil.Process()
    names = [n.strip() for n in args.models.split(",") if n.strip()]
    t0 = time.time()
    scorer = ModelScorer(names, threads=args.threads)
    rlog({"event": "models_loaded", "models": scorer.load_info,
          "load_total_s": round(time.time() - t0, 2), "threads": args.threads,
          "long_side": scorer.long_side, "ts": now_utc()})

    rlog({"event": "start", "mode": args.mode, "photos": len(photos), "group": args.group,
          "max_n": args.max_n, "ts": now_utc()})

    t_all = time.time()
    n_fail = 0
    for idx, rec in photos:
        p = os.path.join(ROOT, "samples", rec["file"])
        t_photo = time.time()
        cpu0 = proc.cpu_times()
        try:
            im, info = load_image(p)
            info["sha256"] = sha256_file(p)
            info["commons_title"] = rec["title"]
            info["license"] = rec["license"]
            info["peer_review"] = rec["peer_review"]
            info["manifest_index"] = idx
            W, H = im.size

            ctx = RuleContext(im)
            if args.mode == "crops":
                cands = generate(W, H, max_n=args.max_n)
            else:
                cands = [{"id": 0, "box": [0, 0, W, H], "scale": 1.0, "aspect": "orig",
                          "area_ratio": 1.0, "w": W, "h": H}]

            scorer.warmup(im)
            photo_recs = []
            peak_rss = proc.memory_info().rss
            for c in cands:
                cim = crop_box(im, c["box"])
                feats = ctx.features(cim, c["box"], c["aspect"])
                scores, timings, errors, isize = scorer.score(cim)
                row = {
                    "photo_index": idx,
                    "photo_file": rec["file"],
                    "photo_title": rec["title"],
                    "cand_id": c["id"],
                    "box": c["box"],
                    "scale": c["scale"],
                    "aspect": c["aspect"],
                    "area_ratio": c["area_ratio"],
                    "model_input_hw": isize,
                    "features": feats,
                    "scores": scores,
                    "timings_s": timings,
                    "errors": errors,
                }
                photo_recs.append(row)
                peak_rss = max(peak_rss, proc.memory_info().rss)

            with open(rec_path, "a", encoding="utf-8") as f:
                for row in photo_recs:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")

            if args.mode == "crops" and not args.no_visuals:
                boxes = [("full", cands[0]["box"], COLORS["full"])]
                by_rule = max(photo_recs, key=lambda r: r["features"]["rule_score"])
                boxes.append(("rule#%d" % by_rule["cand_id"], by_rule["box"], COLORS["rule"]))
                for m in names:
                    avail = [r for r in photo_recs if m in r["scores"]]
                    if avail:
                        best = max(avail, key=lambda r: r["scores"][m])
                        boxes.append(("%s#%d" % (m, best["cand_id"]), best["box"],
                                      COLORS.get(m, (200, 200, 200))))
                draw_visual(im, boxes, os.path.join(vis_dir, "%s_%02d.jpg" % (args.tag, idx)))

            cpu1 = proc.cpu_times()
            rlog({
                "event": "photo_done", "photo_index": idx, "title": rec["title"],
                "size": [W, H], "n_candidates": len(cands),
                "wall_s": round(time.time() - t_photo, 2),
                "cpu_user_s": round(cpu1.user - cpu0.user, 2),
                "cpu_sys_s": round(cpu1.system - cpu0.system, 2),
                "peak_rss_mb": round(peak_rss / 1e6, 1),
                "sys_mem_pct": round(psutil.virtual_memory().percent, 1),
                "n_model_errors": sum(1 for r in photo_recs if r["errors"]),
                "ts": now_utc(),
            })
        except Exception as e:  # noqa: BLE001
            n_fail += 1
            with open(fail_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"photo_index": idx, "title": rec["title"],
                                    "error": "%s: %s" % (type(e).__name__, str(e)[:500]),
                                    "ts": now_utc()}, ensure_ascii=False) + "\n")
            rlog({"event": "photo_fail", "photo_index": idx, "title": rec["title"],
                  "error": "%s: %s" % (type(e).__name__, str(e)[:300]), "ts": now_utc()})

    rlog({"event": "finished", "photos": len(photos), "failures": n_fail,
          "total_wall_s": round(time.time() - t_all, 2), "ts": now_utc()})


if __name__ == "__main__":
    main()
