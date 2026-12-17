# -*- coding: utf-8 -*-
"""ZZ-P2-004 任务 E：预算与调用次数控制器（离线组件）。

本模块只做记账与拦截，不发起任何网络调用，不读取也不接收任何 API 密钥。

工单硬约束：
  - 总预算上限 500 元，须经创始人批准；未批准时任何调用前检查都直接拒绝；
  - 第一批费用上限 300 元，剩余 200 元不得自动启用；
  - 三个模型合计正式调用不超过 216 次，单模型不超过 72 次；
  - 重试、探针及失败调用全部计入成本与次数，总请求硬上限 240 次；
  - 必须实现调用前费用检查、累计预算检查及超限停止。

价格表来自 config/model_prices.json，每条必须带来源与核验日期；
价格未核验的模型一律拒绝，不允许用估算值记账。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PRICES = ROOT / "config" / "model_prices.json"
DEFAULT_LEDGER = ROOT / "work" / "budget" / "ledger.jsonl"

PHASE1_LIMIT_CNY = 300.0
TOTAL_LIMIT_CNY = 500.0
MAX_FORMAL_CALLS = 216
MAX_TOTAL_REQUESTS = 240
PER_MODEL_FORMAL_LIMIT = 72

KINDS = ("formal", "probe", "retry")


class BudgetError(Exception):
    """预算或授权拦截。"""


class AuthorizationRequired(BudgetError):
    """未获得预算/远程调用授权。"""


def load_config(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8-sig"))


class BudgetGuard:
    def __init__(self, ledger_path: Path = DEFAULT_LEDGER,
                 prices_path: Path = DEFAULT_PRICES,
                 authorized: bool = False,
                 phase1_limit: float = PHASE1_LIMIT_CNY,
                 total_limit: float = TOTAL_LIMIT_CNY,
                 max_formal_calls: int = MAX_FORMAL_CALLS,
                 max_total_requests: int = MAX_TOTAL_REQUESTS,
                 per_model_formal_limit: int = PER_MODEL_FORMAL_LIMIT):
        self.ledger_path = Path(ledger_path)
        cfg = load_config(Path(prices_path))
        self.prices = cfg.get("models", {})
        self.fx = cfg.get("fx") or {}
        self.authorized = bool(authorized)
        self.phase1_limit = float(phase1_limit)
        self.total_limit = float(total_limit)
        self.max_formal_calls = int(max_formal_calls)
        self.max_total_requests = int(max_total_requests)
        self.per_model_formal_limit = int(per_model_formal_limit)
        self.reserve_enabled = False
        self.reserve_note = None
        self._entries = self._load_ledger()

    # ---------- 账本 ----------
    def _load_ledger(self) -> list:
        if not self.ledger_path.exists():
            return []
        rows = []
        for line in self.ledger_path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
        return rows

    def _append(self, entry: dict) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.ledger_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._entries.append(entry)

    # ---------- 汇总 ----------
    def summary(self) -> dict:
        cost = sum(float(e.get("cost_cny", 0.0)) for e in self._entries)
        formal = sum(1 for e in self._entries if e.get("kind") == "formal")
        per_model_formal = {}
        per_model_cost = {}
        for e in self._entries:
            m = e.get("model", "unknown")
            if e.get("kind") == "formal":
                per_model_formal[m] = per_model_formal.get(m, 0) + 1
            per_model_cost[m] = round(per_model_cost.get(m, 0.0) + float(e.get("cost_cny", 0.0)), 6)
        return {
            "authorized": self.authorized,
            "reserve_enabled": self.reserve_enabled,
            "total_requests": len(self._entries),
            "formal_calls": formal,
            "cost_cny": round(cost, 6),
            "phase1_limit_cny": self.phase1_limit,
            "total_limit_cny": self.total_limit,
            "effective_limit_cny": self.total_limit if self.reserve_enabled else self.phase1_limit,
            "remaining_cny": round((self.total_limit if self.reserve_enabled else self.phase1_limit) - cost, 6),
            "max_formal_calls": self.max_formal_calls,
            "max_total_requests": self.max_total_requests,
            "per_model_formal_limit": self.per_model_formal_limit,
            "per_model_formal": per_model_formal,
            "per_model_cost_cny": per_model_cost,
        }

    # ---------- 预留额度 ----------
    def enable_reserve(self, note: str) -> None:
        """启用剩余 200 元预留额度。必须带明确授权说明，禁止自动启用。"""
        if not self.authorized:
            raise AuthorizationRequired("未获得预算授权，不能启用预留额度")
        if not note or not str(note).strip():
            raise BudgetError("启用预留额度必须附带明确授权说明")
        self.reserve_enabled = True
        self.reserve_note = str(note).strip()

    # ---------- 估价 ----------
    def estimate(self, model: str, n_images: int = 1,
                 prompt_tokens: int = 0, max_output_tokens: int = 0) -> float:
        p = self.prices.get(model)
        if not p:
            raise BudgetError("模型 %s 无已核验价格，拒绝记账（见 config/model_prices.json）" % model)
        if not p.get("source_url") or not p.get("verified_on"):
            raise BudgetError("模型 %s 的价格缺少来源或核验日期，拒绝使用" % model)
        valid_until = p.get("valid_until")
        if valid_until and time.strftime("%Y-%m-%d") > str(valid_until):
            raise BudgetError("模型 %s 的价格已过期（valid_until=%s），需重新核验" % (model, valid_until))
        currency = str(p.get("currency") or "CNY").upper()
        rate = 1.0
        if currency == "USD":
            fx = self.fx or {}
            if not fx.get("usd_to_cny") or not fx.get("source_url") or not fx.get("verified_on"):
                raise BudgetError("模型 %s 以美元计价，但配置缺少已核验汇率" % model)
            rate = float(fx["usd_to_cny"])
        elif currency != "CNY":
            raise BudgetError("不支持的币种：%s" % currency)
        cost = (float(p.get("input_per_1k_tokens", 0.0)) * prompt_tokens / 1000.0
                + float(p.get("output_per_1k_tokens", 0.0)) * max_output_tokens / 1000.0
                + float(p.get("image_per_image", 0.0)) * n_images)
        return round(cost * rate, 6)

    # ---------- 调用前检查 ----------
    def precheck(self, model: str, kind: str = "formal", n_images: int = 1,
                 prompt_tokens: int = 0, max_output_tokens: int = 0) -> dict:
        if kind not in KINDS:
            raise BudgetError("未知调用类型：%s（允许：%s）" % (kind, ", ".join(KINDS)))
        if not self.authorized:
            raise AuthorizationRequired(
                "未获得预算与远程调用授权：只允许离线准备工作")
        est = self.estimate(model, n_images, prompt_tokens, max_output_tokens)
        s = self.summary()
        if s["total_requests"] + 1 > self.max_total_requests:
            raise BudgetError("总请求硬上限 %d 已达到（含重试与探针）" % self.max_total_requests)
        if kind == "formal":
            if s["formal_calls"] + 1 > self.max_formal_calls:
                raise BudgetError("正式调用上限 %d 已达到" % self.max_formal_calls)
            if s["per_model_formal"].get(model, 0) + 1 > self.per_model_formal_limit:
                raise BudgetError("模型 %s 正式调用已达单模型上限 %d" % (model, self.per_model_formal_limit))
        if s["cost_cny"] + est > s["effective_limit_cny"] + 1e-9:
            raise BudgetError("本次预估 %.6f 元将超出当前额度 %.2f 元（累计 %.6f）" % (
                est, s["effective_limit_cny"], s["cost_cny"]))
        return {"model": model, "kind": kind, "estimated_cost_cny": est,
                "allowed": True, "summary": s}

    # ---------- 记账 ----------
    def record(self, model: str, kind: str, cost_cny: float,
               prompt_tokens: int = 0, output_tokens: int = 0,
               n_images: int = 1, success: bool = True,
               note: str = "") -> dict:
        if kind not in KINDS:
            raise BudgetError("未知调用类型：%s" % kind)
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "model": model,
            "kind": kind,
            "cost_cny": round(float(cost_cny), 6),
            "prompt_tokens": int(prompt_tokens),
            "output_tokens": int(output_tokens),
            "n_images": int(n_images),
            "success": bool(success),
            "note": str(note)[:200],
        }
        self._append(entry)
        return entry


def _selftest_prices(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "note": "自检用合成价格表，非真实报价",
        "models": {
            "selftest-model": {
                "currency": "CNY",
                "input_per_1k_tokens": 0.01,
                "output_per_1k_tokens": 0.03,
                "image_per_image": 0.05,
                "source_url": "https://example.invalid/pricing",
                "verified_on": "2026-12-17",
            },
            "selftest-no-source": {
                "currency": "CNY",
                "input_per_1k_tokens": 0.01,
                "output_per_1k_tokens": 0.03,
                "image_per_image": 0.05,
            },
            "selftest-usd": {
                "currency": "USD",
                "input_per_1k_tokens": 2.0,
                "output_per_1k_tokens": 12.0,
                "image_per_image": 0.0,
                "source_url": "https://example.invalid/pricing",
                "verified_on": "2026-12-17",
            },
            "selftest-stale": {
                "currency": "CNY",
                "input_per_1k_tokens": 0.01,
                "output_per_1k_tokens": 0.03,
                "image_per_image": 0.0,
                "source_url": "https://example.invalid/pricing",
                "verified_on": "2020-01-01",
                "valid_until": "2020-12-31",
            },
            "selftest-eur": {
                "currency": "EUR",
                "input_per_1k_tokens": 1.0,
                "output_per_1k_tokens": 1.0,
                "image_per_image": 0.0,
                "source_url": "https://example.invalid/pricing",
                "verified_on": "2026-12-17",
            },
        },
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def selftest() -> int:
    import tempfile
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        prices = tmp / "prices.json"
        _selftest_prices(prices)
        ledger = tmp / "ledger.jsonl"

        def check(name, cond, detail=""):
            nonlocal bad
            ok = bool(cond)
            if not ok:
                bad += 1
            print("%s %-40s %s" % ("OK " if ok else "BAD", name, detail))

        # 1. 未授权必须拒绝
        g = BudgetGuard(ledger_path=ledger, prices_path=prices, authorized=False)
        try:
            g.precheck("selftest-model")
            check("未授权时拒绝调用", False, "未被拒绝")
        except AuthorizationRequired:
            check("未授权时拒绝调用", True)

        # 2. 未知模型 / 无来源价格必须拒绝
        g = BudgetGuard(ledger_path=ledger, prices_path=prices, authorized=True)
        for model, label in (("unknown-model", "未知模型"), ("selftest-no-source", "价格无来源")):
            try:
                g.precheck(model)
                check("%s 拒绝" % label, False, "未被拒绝")
            except BudgetError:
                check("%s 拒绝" % label, True)

        # 3. 估价与记账
        est = g.estimate("selftest-model", n_images=1, prompt_tokens=1000, max_output_tokens=200)
        check("估价计算", abs(est - (0.01 * 1 + 0.03 * 0.2 + 0.05)) < 1e-9, "est=%.6f" % est)
        g.record("selftest-model", "formal", est, 1000, 200, 1, True, "selftest")
        check("账本写入", len(g._entries) == 1)

        # 4. 单模型正式调用上限
        g2 = BudgetGuard(ledger_path=tmp / "l2.jsonl", prices_path=prices, authorized=True,
                         per_model_formal_limit=2, max_formal_calls=10, max_total_requests=10)
        g2.record("selftest-model", "formal", 0.0)
        g2.record("selftest-model", "formal", 0.0)
        try:
            g2.precheck("selftest-model", "formal")
            check("单模型正式调用上限", False, "未被拒绝")
        except BudgetError as exc:
            check("单模型正式调用上限", "单模型上限" in str(exc))

        # 5. 总请求硬上限（含重试与探针）
        g3 = BudgetGuard(ledger_path=tmp / "l3.jsonl", prices_path=prices, authorized=True,
                         max_total_requests=3, max_formal_calls=10, per_model_formal_limit=10)
        for k in ("formal", "probe", "retry"):
            g3.record("selftest-model", k, 0.0)
        try:
            g3.precheck("selftest-model", "retry")
            check("总请求硬上限", False, "未被拒绝")
        except BudgetError as exc:
            check("总请求硬上限", "总请求硬上限" in str(exc))

        # 6. 第一批额度上限（预留额度未启用）
        g4 = BudgetGuard(ledger_path=tmp / "l4.jsonl", prices_path=prices, authorized=True,
                         phase1_limit=0.10, total_limit=1.0)
        g4.record("selftest-model", "formal", 0.09)
        try:
            g4.precheck("selftest-model", "formal", 1, 0, 0)
            check("第一批额度上限", False, "未被拒绝")
        except BudgetError as exc:
            check("第一批额度上限", "超出当前额度" in str(exc))

        # 7. 预留额度不得自动启用；启用必须带授权说明
        check("预留额度默认关闭", g4.summary()["reserve_enabled"] is False)
        try:
            g4.enable_reserve("")
            check("预留额度缺少说明被拒绝", False, "未被拒绝")
        except BudgetError:
            check("预留额度缺少说明被拒绝", True)
        g4.enable_reserve("自检：模拟负责人书面批准")
        check("预留额度显式启用后生效", g4.summary()["effective_limit_cny"] == 1.0)

        # 8. 未授权不能启用预留额度
        g5 = BudgetGuard(ledger_path=tmp / "l5.jsonl", prices_path=prices, authorized=False)
        try:
            g5.enable_reserve("试图绕过")
            check("未授权不能启用预留额度", False, "未被拒绝")
        except AuthorizationRequired:
            check("未授权不能启用预留额度", True)

        # 9. 美元计价缺汇率必须拒绝；过期价格必须拒绝；不支持币种必须拒绝
        for model, label, expect in (("selftest-usd", "美元缺汇率", "缺少已核验汇率"),
                                     ("selftest-stale", "价格已过期", "价格已过期"),
                                     ("selftest-eur", "不支持币种", "不支持的币种")):
            try:
                g.precheck(model)
                check("%s 拒绝" % label, False, "未被拒绝")
            except BudgetError as exc:
                check("%s 拒绝" % label, expect in str(exc), str(exc)[:60])

        # 10. 美元计价在有汇率时正确换算
        fx_path = tmp / "prices_fx.json"
        cfg = json.loads(prices.read_text(encoding="utf-8"))
        cfg["fx"] = {"usd_to_cny": 7.0, "source_url": "https://example.invalid/fx",
                     "verified_on": "2026-12-17"}
        fx_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        gfx = BudgetGuard(ledger_path=tmp / "l6.jsonl", prices_path=fx_path, authorized=True)
        est_usd = gfx.estimate("selftest-usd", n_images=0, prompt_tokens=1000, max_output_tokens=100)
        check("美元换算为人民币", abs(est_usd - (2.0 + 12.0 * 0.1) * 7.0) < 1e-6,
              "est=%.6f" % est_usd)

        # 11. 账本不得含密钥样式字段
        text = (tmp / "l2.jsonl").read_text(encoding="utf-8")
        leaked = any(tok in text.lower() for tok in ("api_key", "apikey", "bearer", "secret"))
        check("账本不含密钥字段", not leaked)

    print("selftest: %s" % ("全部通过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    ap.add_argument("--prices", default=str(DEFAULT_PRICES))
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.status:
        g = BudgetGuard(ledger_path=Path(args.ledger), prices_path=Path(args.prices),
                        authorized=False)
        print(json.dumps(g.summary(), ensure_ascii=False, indent=2))
        return 0
    ap.error("需要 --selftest 或 --status；本模块不会发起任何网络调用")
    return 2


if __name__ == "__main__":
    sys.exit(main())
