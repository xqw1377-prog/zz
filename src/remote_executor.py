# -*- coding: utf-8 -*-
"""ZZ-P2-004R1 任务 02：远程调用执行器（预算控制器接入实际请求路径）。

纪律：
  - 任何远程请求都必须先持有 BudgetGuard 签发的预留（Reservation），否则传输层直接拒绝；
  - 执行器不得开启预留预算，不得绕过预算控制器；
  - 超时、断网、响应缺少 usage 一律按保守上限结算，不得当作未发生；
  - API 密钥只从环境变量读取，绝不写入返回值、日志或账本；
  - 自检只使用模拟传输与假 HTTP 回调，不产生任何真实请求或费用。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from budget_guard import AuthorizationRequired, BudgetError, BudgetGuard  # noqa: E402


_FAKE_ANSWER = '{"choice": "A", "confidence": 0.5}'


class TransportError(Exception):
    """传输层错误。"""


class TransportTimeout(TransportError):
    pass


class Disconnected(TransportError):
    pass


class ProcessCrash(BaseException):
    """模拟进程崩溃：派生自 BaseException，表示不执行任何后续清理。"""


class PolicyError(Exception):
    """素材或权限策略拦截。"""


class Reservation:
    """预算预留凭证。只有 BudgetGuard 能签发。"""

    def __init__(self, entry: dict):
        self.request_id = entry["request_id"]
        self.model = entry["model"]
        self.kind = entry["kind"]
        self.estimate_cny = entry["estimate_cny"]
        self.issued_by_guard = True


class BaseTransport:
    def send(self, reservation: Reservation, payload: dict) -> dict:
        raise NotImplementedError

    @staticmethod
    def _require_reservation(reservation):
        if not isinstance(reservation, Reservation) or not getattr(reservation, "issued_by_guard", False):
            raise TransportError("未持有预算预留，禁止发起远程请求")


class SimulatedTransport(BaseTransport):
    """模拟传输：用于验证预算执行链路，不产生任何网络请求。"""

    def __init__(self, mode: str = "ok", usage: dict | None = None, latency: float = 0.0):
        self.mode = mode
        self.usage = usage
        self.latency = latency
        self.calls = []

    def send(self, reservation: Reservation, payload: dict) -> dict:
        self._require_reservation(reservation)
        self.calls.append({"request_id": reservation.request_id, "model": reservation.model})
        if self.latency:
            time.sleep(self.latency)
        if self.mode == "timeout":
            raise TransportTimeout("模拟超时")
        if self.mode == "disconnect":
            raise Disconnected("模拟断网")
        if self.mode == "crash":
            raise ProcessCrash("模拟进程崩溃")
        if self.mode == "unknown_usage":
            return {"text": _FAKE_ANSWER, "usage": None}
        if self.mode == "invalid_choice":
            return {"text": json.dumps({"choice": "__NOT_AN_OPTION__",
                                         "confidence": 0.5}, ensure_ascii=False),
                    "usage": {"prompt_tokens": 1200, "output_tokens": 40}}
        text = _FAKE_ANSWER
        if payload.get("simulated_choice") is not None:
            text = json.dumps({"choice": payload["simulated_choice"],
                               "confidence": 0.5}, ensure_ascii=False)
        usage = self.usage or {"prompt_tokens": 1200, "output_tokens": 40}
        return {"text": text, "usage": dict(usage)}


class GeminiTransport(BaseTransport):
    """Gemini generateContent 传输。

    注意：本类尚未对真实服务做过联调（未获得授权前不得联调），
    自检只用假 HTTP 回调验证请求构造、密钥处理与 usage 解析。
    """

    ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, api_key_env: str = "ZH_GEMINI_API_KEY", http_post=None,
                 timeout: int = 60):
        self.api_key_env = api_key_env
        self._http_post = http_post
        self.timeout = timeout

    def _post(self, url, headers, body, timeout):
        if self._http_post is not None:
            return self._http_post(url, headers, body, timeout)
        raise TransportError("未注入 HTTP 实现：真实联调必须在获得授权后单独接入")

    def build_body(self, payload: dict) -> dict:
        parts = [{"text": payload.get("prompt", "")}]
        for img in payload.get("images") or []:
            data = Path(img).read_bytes()
            mime = "image/png" if str(img).lower().endswith(".png") else "image/jpeg"
            parts.append({"inline_data": {"mime_type": mime,
                                          "data": base64.b64encode(data).decode("ascii")}})
        return {"contents": [{"parts": parts}],
                "generationConfig": {"temperature": 0.0,
                                     "maxOutputTokens": int(payload.get("max_output_tokens", 200))}}

    def send(self, reservation: Reservation, payload: dict) -> dict:
        self._require_reservation(reservation)
        key = os.environ.get(self.api_key_env, "")
        if not key:
            raise TransportError("缺少 API 密钥环境变量 %s" % self.api_key_env)
        url = self.ENDPOINT.format(model=reservation.model)
        body = self.build_body(payload)
        headers = {"content-type": "application/json", "x-goog-api-key": key}
        resp = self._post(url, headers, body, self.timeout)
        if not isinstance(resp, dict):
            raise TransportError("响应格式异常")
        text = ""
        try:
            cands = resp.get("candidates") or []
            parts = (cands[0].get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts)
        except Exception as exc:  # noqa: BLE001
            raise TransportError("响应解析失败：%r" % exc)
        um = resp.get("usageMetadata") or {}
        usage = None
        if um.get("promptTokenCount") is not None and um.get("candidatesTokenCount") is not None:
            usage = {"prompt_tokens": int(um["promptTokenCount"]),
                     "output_tokens": int(um["candidatesTokenCount"])}
        return {"text": text, "usage": usage}


class RemoteExecutor:
    def __init__(self, guard: BudgetGuard, transport: BaseTransport,
                 image_policy: str = "synthetic_only"):
        self.guard = guard
        self.transport = transport
        self.image_policy = image_policy

    def enable_reserve(self, *args, **kwargs):
        raise PolicyError("执行器不得开启预留预算；追加预算只能由授权记录决定")

    def call(self, request_id: str, model: str, payload: dict, kind: str = "formal",
             n_images: int = 1, prompt_tokens: int = 0, max_output_tokens: int = 200,
             image_kind: str = "synthetic") -> dict:
        if self.image_policy == "synthetic_only" and image_kind != "synthetic":
            raise PolicyError("当前策略只允许合成场景图，拒绝 image_kind=%s" % image_kind)
        entry = self.guard.reserve(request_id, model, kind, n_images,
                                   prompt_tokens, max_output_tokens,
                                   note="executor")
        reservation = Reservation(entry)
        t0 = time.time()
        try:
            resp = self.transport.send(reservation, payload)
        except ProcessCrash:
            raise  # 预留已落盘，未结算；由 recover() 按保守上限处理
        except (TransportTimeout, Disconnected) as exc:
            settled = self.guard.settle_unknown(request_id, "%s: %s" % (type(exc).__name__, exc))
            return {"ok": False, "request_id": request_id, "error": repr(exc),
                    "error_diagnostics": getattr(exc, "diagnostics", None),
                    "settled": "unknown", "cost_cny": settled["cost_cny"],
                    "latency_sec": round(time.time() - t0, 3), "text": "", "usage": None}
        except TransportError as exc:
            settled = self.guard.settle_unknown(request_id, "TransportError: %s" % exc)
            return {"ok": False, "request_id": request_id, "error": repr(exc),
                    "error_diagnostics": getattr(exc, "diagnostics", None),
                    "settled": "unknown", "cost_cny": settled["cost_cny"],
                    "latency_sec": round(time.time() - t0, 3), "text": "", "usage": None}
        latency = round(time.time() - t0, 3)
        usage = resp.get("usage")
        if not usage:
            settled = self.guard.settle_unknown(request_id, "响应缺少 usage")
            return {"ok": True, "request_id": request_id, "text": resp.get("text", ""),
                    "usage": None, "settled": "unknown",
                    "cost_cny": settled["cost_cny"], "latency_sec": latency}
        cost = self.guard.estimate(model, n_images, usage["prompt_tokens"],
                                   usage["output_tokens"])
        self.guard.settle(request_id, cost, usage["prompt_tokens"],
                          usage["output_tokens"], n_images, True, note="executor")
        return {"ok": True, "request_id": request_id, "text": resp.get("text", ""),
                "usage": usage, "settled": "actual", "cost_cny": cost,
                "latency_sec": latency}


# ---------- 自检 ----------

def _fixtures(tmp: Path, status="APPROVED", hard_limit=30.0, formal=72,
               max_requests=80, concurrency=1):
    tmp.mkdir(parents=True, exist_ok=True)
    prices = {
        "note": "自检用合成价格表，非真实报价",
        "fx": {"usd_to_cny": 7.0, "source_url": "https://example.invalid/fx",
               "verified_on": "2026-12-17"},
        "models": {"selftest-model": {"currency": "CNY", "input_per_1k_tokens": 0.01,
                                     "output_per_1k_tokens": 0.03, "image_per_image": 0.05,
                                     "source_url": "https://example.invalid/pricing",
                                     "verified_on": "2026-12-17"}},
    }
    auth = {"status": status,
            "approved_by": "selftest" if status == "APPROVED" else None,
            "approved_at": "2026-12-17" if status == "APPROVED" else None,
            "hard_limit_cny": hard_limit, "formal_calls": formal,
            "max_requests": max_requests, "max_concurrency": concurrency,
            "models_allowed": ["selftest-model"],
            "reserve_extra_budget_allowed": False}
    (tmp / "prices.json").write_text(json.dumps(prices, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    (tmp / "auth.json").write_text(json.dumps(auth, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
    return BudgetGuard(ledger_path=tmp / "ledger.jsonl", prices_path=tmp / "prices.json",
                       authorization_path=tmp / "auth.json", lock_path=tmp / "ledger.lock")


def selftest() -> int:
    import tempfile
    bad = 0

    def check(name, cond, detail=""):
        nonlocal bad
        ok = bool(cond)
        if not ok:
            bad += 1
        print("%s %-44s %s" % ("OK " if ok else "BAD", name, detail))

    payload = {"prompt": "测试提示", "images": [], "max_output_tokens": 200}

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # 1. 未授权：执行器无法发起任何请求
        g = _fixtures(tmp / "a", status="PENDING")
        ex = RemoteExecutor(g, SimulatedTransport("ok"))
        try:
            ex.call("r0", "selftest-model", payload)
            check("未授权时执行器拒绝", False, "未被拒绝")
        except AuthorizationRequired:
            check("未授权时执行器拒绝", True)

        # 2. 传输层拒绝无预留的请求
        t = SimulatedTransport("ok")
        try:
            t.send({"request_id": "fake"}, payload)
            check("无预留凭证的请求被传输层拒绝", False, "未被拒绝")
        except TransportError as exc:
            check("无预留凭证的请求被传输层拒绝", "预算预留" in str(exc))

        # 3. 正常响应：预留 -> 请求 -> 按实际 usage 结算
        g = _fixtures(tmp / "b")
        ex = RemoteExecutor(g, SimulatedTransport("ok"))
        r = ex.call("r1", "selftest-model", payload, prompt_tokens=1200, max_output_tokens=200)
        check("正常响应按实际 usage 结算", r["ok"] and r["settled"] == "actual"
              and r["usage"]["prompt_tokens"] == 1200, "cost=%.6f" % r["cost_cny"])

        # 4. 超时：按保守上限结算
        g = _fixtures(tmp / "c")
        ex = RemoteExecutor(g, SimulatedTransport("timeout"))
        r = ex.call("r1", "selftest-model", payload, prompt_tokens=1200, max_output_tokens=200)
        check("超时按保守上限结算", (not r["ok"]) and r["settled"] == "unknown"
              and r["cost_cny"] > 0, "cost=%.6f" % r["cost_cny"])

        # 5. 断网：按保守上限结算
        g = _fixtures(tmp / "d")
        ex = RemoteExecutor(g, SimulatedTransport("disconnect"))
        r = ex.call("r1", "selftest-model", payload, prompt_tokens=1200, max_output_tokens=200)
        check("断网按保守上限结算", (not r["ok"]) and r["settled"] == "unknown")

        # 6. 响应缺少 usage：按保守上限结算
        g = _fixtures(tmp / "e")
        ex = RemoteExecutor(g, SimulatedTransport("unknown_usage"))
        r = ex.call("r1", "selftest-model", payload, prompt_tokens=1200, max_output_tokens=200)
        check("未知 usage 按保守上限结算", r["settled"] == "unknown" and r["usage"] is None)

        # 7. 重复请求：同一 request_id 幂等，不会重复计费
        g = _fixtures(tmp / "f")
        ex = RemoteExecutor(g, SimulatedTransport("ok"))
        ex.call("dup", "selftest-model", payload, prompt_tokens=1200, max_output_tokens=200)
        try:
            ex.call("dup", "selftest-model", payload, prompt_tokens=1200, max_output_tokens=200)
            check("重复 request_id 被拒绝复用", False, "未被拒绝")
        except BudgetError:
            check("重复 request_id 被拒绝复用", True)
        check("重复请求未重复计数", g.status()["total_requests"] == 1)

        # 8. 并发：未结算预留达到上限时拒绝第二个请求
        g = _fixtures(tmp / "g", concurrency=1)
        ex = RemoteExecutor(g, SimulatedTransport("crash"))
        try:
            ex.call("c1", "selftest-model", payload, prompt_tokens=100, max_output_tokens=100)
            check("崩溃场景抛出 ProcessCrash", False, "未抛出")
        except ProcessCrash:
            check("崩溃场景抛出 ProcessCrash", True)
        ex2 = RemoteExecutor(g, SimulatedTransport("ok"))
        try:
            ex2.call("c2", "selftest-model", payload, prompt_tokens=100, max_output_tokens=100)
            check("并发上限拒绝第二个请求", False, "未被拒绝")
        except BudgetError:
            check("并发上限拒绝第二个请求", True)

        # 9. 进程崩溃恢复
        rec = g.recover()
        check("崩溃后恢复按保守上限结算", len(rec) == 1 and g.status()["n_outstanding"] == 0,
              "recovered=%d" % len(rec))

        # 10. 执行器不得开启预留预算
        try:
            ex.enable_reserve("自行追加")
            check("执行器不得开启预留预算", False, "未被拒绝")
        except PolicyError:
            check("执行器不得开启预留预算", True)

        # 11. 真人照片策略
        g = _fixtures(tmp / "h")
        ex = RemoteExecutor(g, SimulatedTransport("ok"))
        try:
            ex.call("p1", "selftest-model", payload, image_kind="real_person")
            check("真人照片被策略拒绝", False, "未被拒绝")
        except PolicyError:
            check("真人照片被策略拒绝", True)

        # 12. Gemini 传输：请求构造、密钥处理与 usage 解析（假 HTTP，不联网）
        captured = {}

        def fake_post(url, headers, body, timeout):
            captured["url"] = url
            captured["headers"] = dict(headers)
            captured["body"] = body
            return {"candidates": [{"content": {"parts": [{"text": _FAKE_ANSWER}]}}],
                    "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 30}}

        img = tmp / "tiny.png"
        img.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="))
        os.environ["ZH_GEMINI_API_KEY"] = "selftest-not-a-real-key"
        gt = GeminiTransport(http_post=fake_post)
        g = _fixtures(tmp / "i")
        ex = RemoteExecutor(g, gt)
        r = ex.call("g1", "selftest-model", {"prompt": "看图", "images": [str(img)],
                                             "max_output_tokens": 200},
                    prompt_tokens=900, max_output_tokens=200)
        check("Gemini 请求 URL 正确", captured["url"].endswith("models/selftest-model:generateContent"),
              captured["url"][-46:])
        check("Gemini 请求体含内联图片", "inline_data" in json.dumps(captured["body"]))
        check("Gemini usage 解析正确", r["ok"] and r["usage"]["output_tokens"] == 30)
        leak = json.dumps(r, ensure_ascii=False) + json.dumps(captured["body"], ensure_ascii=False)
        check("密钥未出现在返回与请求体", "selftest-not-a-real-key" not in leak)
        ledger_text = (tmp / "i" / "ledger.jsonl").read_text(encoding="utf-8")
        check("密钥未写入账本", "selftest-not-a-real-key" not in ledger_text)
        del os.environ["ZH_GEMINI_API_KEY"]

        # 13. 缺少密钥环境变量：不得发出请求，且按保守上限结算
        gt2 = GeminiTransport(http_post=fake_post)
        g = _fixtures(tmp / "j")
        ex = RemoteExecutor(g, gt2)
        before = captured.get("url")
        r13 = ex.call("g2", "selftest-model", {"prompt": "看图", "images": []},
                       prompt_tokens=100, max_output_tokens=100)
        check("缺少密钥时不发出请求且按保守上限结算",
              (not r13["ok"]) and r13["settled"] == "unknown"
              and captured.get("url") == before and r13["cost_cny"] > 0,
              "settled=%s cost=%.6f" % (r13["settled"], r13["cost_cny"]))

    print("selftest: %s" % ("全部通过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    ap.error("需要 --selftest；本模块不会自行发起任何远程请求")
    return 2


if __name__ == "__main__":
    sys.exit(main())
