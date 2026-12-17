# -*- coding: utf-8 -*-
"""登记知识库引用的内部来源（工单约束与本项目实验证据），计算文件 SHA-256。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "knowledge" / "sources.json"

INTERNAL = [
    ("internal_work_order_zz_p2_002", "ZZ-P2-002 研发工单（真实性与验收纪律）",
     "docs/00_work_order_zz_p2_002.md",
     "工单原文由技术负责人下达，约束条目见 docs/10_knowledge_base.md 与 README.md"),
    ("internal_p2_001_metrics", "ZZ-P2-001 构图候选排序指标", "results/crops_pos_metrics.json",
     "通用美学评分在 19 张照片 608 候选上的排序指标"),
    ("internal_p2_001_resolution_control", "ZZ-P2-001 分辨率混淆对照", "results/control_resolution.json",
     "像素尺寸相同条件下全画幅与居中裁切的对照结果"),
    ("internal_p2_001_peer_review", "ZZ-P2-001 同行评审判别实验", "results/peer_review_discrimination.json",
     "四个评分器对同行评审正负样本的判别 AUC"),
    ("internal_probe_evidence", "ZZ-P2-002 多模态能力探针原始记录",
     "results/probes/p2_capability_probes.jsonl",
     "本轮模型能力探针的真实推理记录，用于失败案例与约束条目"),
]


def sha256_of(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    by_id = {s["id"]: s for s in data["sources"]}
    for sid, title, rel, note in INTERNAL:
        path = ROOT / rel
        digest = sha256_of(path)
        by_id[sid] = {
            "id": sid, "kind": "internal", "title": title, "url": rel,
            "license": "项目内部材料",
            "accessed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "text_sha256": digest,
            "status": "VERIFIED" if digest else "MISSING",
            "excerpt_quality": "internal",
            "note": note,
        }
        print("[%s] %s -> %s" % (by_id[sid]["status"], sid, rel))
    out = sorted(by_id.values(), key=lambda s: s["id"])
    MANIFEST.write_text(json.dumps({"sources": out}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("total sources: %d" % len(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
