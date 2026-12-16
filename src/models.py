# -*- coding: utf-8 -*-
"""
模型评分器封装：真实推理，不做任何模拟或回退。
每个模型独立计时；任何异常都记录为失败，绝不伪造分数。
"""
import time

import torch

from common import to_tensor

LONG_SIDE = 384


class ModelScorer(object):
    def __init__(self, names, long_side=LONG_SIDE, threads=12):
        import pyiqa
        torch.set_num_threads(threads)
        self.long_side = long_side
        self.metrics = {}
        self.load_info = {}
        for n in names:
            t0 = time.time()
            try:
                m = pyiqa.create_metric(n, device=torch.device("cpu"))
                self.metrics[n] = m
                self.load_info[n] = {"status": "ok", "load_s": round(time.time() - t0, 3),
                                     "lower_better": bool(m.lower_better)}
            except Exception as e:  # noqa: BLE001
                self.load_info[n] = {"status": "fail", "error": "%s: %s" % (type(e).__name__, str(e)[:300])}

    def warmup(self, im):
        t, _ = to_tensor(im, self.long_side)
        for n, m in self.metrics.items():
            with torch.no_grad():
                m(t)

    def score(self, im):
        """返回 (scores dict, timings dict, errors dict, input_size)。"""
        t, size = to_tensor(im, self.long_side)
        scores, timings, errors = {}, {}, {}
        for n, m in self.metrics.items():
            t0 = time.time()
            try:
                with torch.no_grad():
                    s = m(t)
                scores[n] = round(float(s.flatten()[0]), 6)
                timings[n] = round(time.time() - t0, 4)
            except Exception as e:  # noqa: BLE001
                errors[n] = "%s: %s" % (type(e).__name__, str(e)[:300])
        return scores, timings, errors, list(size)
