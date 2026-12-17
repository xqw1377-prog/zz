# -*- coding: utf-8 -*-
"""原始推理日志的读取与去重。

实验过程中推理服务曾因后台任务时限被终止，续跑时同一 (scene_id, arm) 会留下
多条记录（失败重试）。统计口径：
  - 全部记录原样保留，不删除任何失败记录；
  - 统计时按 (scene_id, arm) 取最后一条记录，避免重复计数；
  - 失败记录数与重复尝试数单独报告，不混进模型能力指标。
"""
from __future__ import annotations

import json
from pathlib import Path


def load_raw(path: Path):
    if not path.exists():
        return [], {"records_total": 0, "unique_calls": 0, "failed_records": 0,
                    "duplicate_attempts": 0, "failed_unique_calls": 0}
    recs = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    latest = {}
    for r in recs:
        latest[(r["scene_id"], r["arm"])] = r
    uniq = list(latest.values())
    stats = {
        "records_total": len(recs),
        "unique_calls": len(uniq),
        "duplicate_attempts": len(recs) - len(uniq),
        "failed_records": sum(1 for r in recs if not r.get("ok")),
        "failed_unique_calls": sum(1 for r in uniq if not r.get("ok")),
    }
    return uniq, stats
