# -*- coding: utf-8 -*-
"""ZZ-P2-004R1 任务 02：预算与调用次数控制器 V2（离线组件）。

V2 相对 V1 的修复（对应工单指出的四个缺口）：
  1. precheck/record 分离 -> 改为「请求前持久化预留 + 请求后结算」，请求发出前额度已被占用；
  2. 无并发原子性 -> 预留与额度检查在文件锁内完成（O_CREAT|O_EXCL），并限制未结算预留数；
  3. 非法金额未拒绝 -> 金额、token、价格、汇率全部做有限性与非负校验；
  4. 预留额度仅凭说明即可启用 -> 改为必须由授权记录显式批准，执行器无法自行开启。

新增能力：唯一 request_id 与幂等记账、进程中断后的未结算请求恢复、未知费用按保守上限占用预算、
创始人授权记录与执行权限绑定。

本模块不发起任何网络调用，不读取也不接收任何 API 密钥。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PRICES = ROOT / "config" / "model_prices.json"
DEFAULT_AUTH = ROOT / "config" / "budget_authorization.json"
DEFAULT_LEDGER = ROOT / "work" / "budget" / "ledger.jsonl"

KINDS = ("formal", "probe", "retry")
LOCK_STALE_SECONDS = 120
MAX_SANE_TOKENS = 10_000_000


class BudgetError(Exception):
    """预算、额度或数据合法性拦截。"""


class AuthorizationRequired(BudgetError):
    """未获得创始人授权。"""


class ConcurrencyError(BudgetError):
    """并发或锁冲突。"""


# ---------- 数值校验 ----------

def check_money(value, field="cost"):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BudgetError("%s 必须是数字，收到 %r" % (field, value))
    v = float(value)
    if math.isnan(v) or math.isinf(v):
        raise BudgetError("%s 不得为 NaN 或 Infinity" % field)
    if v < 0:
        raise BudgetError("%s 不得为负数，收到 %r" % (field, value))
    return v


def check_tokens(value, field="tokens"):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BudgetError("%s 必须是数字，收到 %r" % (field, value))
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        raise BudgetError("%s 不得为 NaN 或 Infinity" % field)
    if float(value) != int(value):
        raise BudgetError("%s 必须是整数，收到 %r" % (field, value))
    v = int(value)
    if v < 0:
        raise BudgetError("%s 不得为负数，收到 %r" % (field, value))
    if v > MAX_SANE_TOKENS:
        raise BudgetError("%s 超出合理上限 %d" % (field, MAX_SANE_TOKENS))
    return v


def check_rate(value, field):
    v = check_money(value, field)
    return v


def load_json(path: Path) -> dict:
    if not Path(path).exists():
        return {}
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


class FileLock:
    """基于 O_CREAT|O_EXCL 的跨进程互斥锁。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.fd = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(self.fd, json.dumps({"pid": os.getpid(),
                                         "ts": time.time()}).encode("utf-8"))
            return self
        except FileExistsError:
            try:
                age = time.time() - self.path.stat().st_mtime
            except OSError:
                age = 0.0
            if age > LOCK_STALE_SECONDS:
                try:
                    self.path.unlink()
                except OSError:
                    pass
                return self.acquire()
            raise ConcurrencyError("预算账本被其他进程占用（锁文件 %s）" % self.path)

    def release(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        try:
            self.path.unlink()
        except OSError:
            pass

    def __enter__(self):
        return self.acquire()

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False


class BudgetGuard:
    def __init__(self, ledger_path: Path = DEFAULT_LEDGER,
                 prices_path: Path = DEFAULT_PRICES,
                 authorization_path: Path = DEFAULT_AUTH,
                 lock_path: Path | None = None):
        self.ledger_path = Path(ledger_path)
        self.prices_path = Path(prices_path)
        self.authorization_path = Path(authorization_path)
        self.lock_path = Path(lock_path) if lock_path else self.ledger_path.with_suffix(".lock")
        self._prices_cfg = load_json(self.prices_path)
        self.prices = self._prices_cfg.get("models", {})
        self.fx = self._prices_cfg.get("fx") or {}
        self.auth = load_json(self.authorization_path)
        self.reserve_enabled = bool(self.auth.get("reserve_extra_budget_allowed"))

    # ---------- 授权 ----------
    @property
    def authorized(self) -> bool:
        a = self.auth
        return (str(a.get("status", "")).upper() == "APPROVED"
                and bool(str(a.get("approved_by") or "").strip())
                and bool(str(a.get("approved_at") or "").strip()))

    def _require_authorization(self):
        if not self.authorized:
            raise AuthorizationRequired(
                "未获得创始人授权（status=%s）：只允许离线准备工作" % (
                    self.auth.get("status"),))

    @property
    def hard_limit_cny(self) -> float:
        return check_money(self.auth.get("hard_limit_cny", 0.0), "hard_limit_cny")

    @property
    def effective_limit_cny(self) -> float:
        base = self.hard_limit_cny
        if self.reserve_enabled:
            return base + check_money(self.auth.get("reserve_extra_budget_cny", 0.0),
                                      "reserve_extra_budget_cny")
        return base

    @property
    def max_formal_calls(self) -> int:
        return check_tokens(self.auth.get("formal_calls", 0), "formal_calls")

    @property
    def max_total_requests(self) -> int:
        return check_tokens(self.auth.get("max_requests", 0), "max_requests")

    @property
    def max_concurrency(self) -> int:
        return check_tokens(self.auth.get("max_concurrency", 1), "max_concurrency")

    @property
    def models_allowed(self) -> list:
        m = self.auth.get("models_allowed") or []
        return [str(x) for x in m]

    # ---------- 账本重放 ----------
    def _entries(self) -> list:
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

    def _replay(self, entries=None) -> dict:
        rows = self._entries() if entries is None else entries
        reserves, settled, released = {}, {}, set()
        for row in rows:
            t = row.get("type")
            rid = row.get("request_id")
            if t == "reserve" and rid:
                reserves[rid] = row
            elif t == "settle" and rid:
                settled[rid] = row
            elif t == "release" and rid:
                released.add(rid)
        outstanding = [r for rid, r in reserves.items()
                       if rid not in settled and rid not in released]
        spent = sum(float(s.get("cost_cny", 0.0)) for s in settled.values())
        reserved = sum(float(r.get("estimate_cny", 0.0)) for r in outstanding)
        formal = sum(1 for r in reserves.values() if r.get("kind") == "formal")
        per_model_formal, per_model_cost = {}, {}
        for r in reserves.values():
            m = r.get("model", "unknown")
            if r.get("kind") == "formal":
                per_model_formal[m] = per_model_formal.get(m, 0) + 1
        for s in settled.values():
            m = s.get("model", "unknown")
            per_model_cost[m] = round(per_model_cost.get(m, 0.0) + float(s.get("cost_cny", 0.0)), 6)
        return {
            "reserves": reserves,
            "settled": settled,
            "released": released,
            "outstanding": outstanding,
            "spent_cny": round(spent, 6),
            "reserved_cny": round(reserved, 6),
            "committed_cny": round(spent + reserved, 6),
            "total_requests": len(reserves),
            "formal_calls": formal,
            "per_model_formal": per_model_formal,
            "per_model_cost_cny": per_model_cost,
            "n_outstanding": len(outstanding),
        }

    def status(self) -> dict:
        s = self._replay()
        return {
            "authorized": self.authorized,
            "authorization_status": self.auth.get("status"),
            "approved_by": self.auth.get("approved_by"),
            "reserve_enabled": self.reserve_enabled,
            "hard_limit_cny": self.hard_limit_cny,
            "effective_limit_cny": self.effective_limit_cny,
            "max_formal_calls": self.max_formal_calls,
            "max_total_requests": self.max_total_requests,
            "max_concurrency": self.max_concurrency,
            "models_allowed": self.models_allowed,
            "total_requests": s["total_requests"],
            "formal_calls": s["formal_calls"],
            "n_outstanding": s["n_outstanding"],
            "spent_cny": s["spent_cny"],
            "reserved_cny": s["reserved_cny"],
            "committed_cny": s["committed_cny"],
            "remaining_cny": round(self.effective_limit_cny - s["committed_cny"], 6),
            "per_model_formal": s["per_model_formal"],
            "per_model_cost_cny": s["per_model_cost_cny"],
        }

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
            rate = check_rate(fx["usd_to_cny"], "usd_to_cny")
            if rate <= 0:
                raise BudgetError("汇率必须大于 0")
        elif currency != "CNY":
            raise BudgetError("不支持的币种：%s" % currency)
        in_rate = check_rate(p.get("input_per_1k_tokens", 0.0), "input_per_1k_tokens")
        out_rate = check_rate(p.get("output_per_1k_tokens", 0.0), "output_per_1k_tokens")
        img_rate = check_rate(p.get("image_per_image", 0.0), "image_per_image")
        n_images = check_tokens(n_images, "n_images")
        prompt_tokens = check_tokens(prompt_tokens, "prompt_tokens")
        max_output_tokens = check_tokens(max_output_tokens, "max_output_tokens")
        cost = (in_rate * prompt_tokens / 1000.0
                + out_rate * max_output_tokens / 1000.0
                + img_rate * n_images)
        return round(cost * rate, 6)

    # ---------- 预留（请求前） ----------
    def reserve(self, request_id: str, model: str, kind: str = "formal",
                n_images: int = 1, prompt_tokens: int = 0,
                max_output_tokens: int = 0, note: str = "") -> dict:
        self._require_authorization()
        if kind not in KINDS:
            raise BudgetError("未知调用类型：%s（允许：%s）" % (kind, ", ".join(KINDS)))
        if not str(request_id).strip():
            raise BudgetError("request_id 不能为空")
        if self.models_allowed and model not in self.models_allowed:
            raise BudgetError("模型 %s 不在授权允许列表内：%s" % (model, self.models_allowed))
        estimate = self.estimate(model, n_images, prompt_tokens, max_output_tokens)

        with FileLock(self.lock_path):
            s = self._replay()
            existing = s["reserves"].get(request_id)
            if existing:
                if request_id in s["settled"] or request_id in s["released"]:
                    raise BudgetError("request_id %s 已结算或已释放，不得复用；重试必须使用新的 request_id"
                                      % request_id)
                out = dict(existing)
                out["idempotent_repeat"] = True
                return out
            if s["total_requests"] + 1 > self.max_total_requests:
                raise BudgetError("总请求上限 %d 已达到（含探针与重试）" % self.max_total_requests)
            if kind == "formal" and s["formal_calls"] + 1 > self.max_formal_calls:
                raise BudgetError("正式调用上限 %d 已达到" % self.max_formal_calls)
            if s["n_outstanding"] + 1 > self.max_concurrency:
                raise ConcurrencyError("并发上限 %d：已有 %d 个未结算预留" % (
                    self.max_concurrency, s["n_outstanding"]))
            if s["spent_cny"] > self.effective_limit_cny + 1e-9:
                raise BudgetError("已发生超支（累计 %.6f > 额度 %.2f），拒绝任何新请求" % (
                    s["spent_cny"], self.effective_limit_cny))
            if s["committed_cny"] + estimate > self.effective_limit_cny + 1e-9:
                raise BudgetError("本次预估 %.6f 元将超出额度 %.2f 元（已承诺 %.6f）" % (
                    estimate, self.effective_limit_cny, s["committed_cny"]))
            entry = {
                "type": "reserve",
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "request_id": request_id,
                "model": model,
                "kind": kind,
                "estimate_cny": estimate,
                "prompt_tokens": check_tokens(prompt_tokens, "prompt_tokens"),
                "max_output_tokens": check_tokens(max_output_tokens, "max_output_tokens"),
                "n_images": check_tokens(n_images, "n_images"),
                "note": str(note)[:200],
            }
            self._append(entry)
        return dict(entry, idempotent_repeat=False)

    # ---------- 结算（请求后） ----------
    def _settle_entry(self, request_id, cost_cny, prompt_tokens, output_tokens,
                      n_images, success, usage_known, note):
        with FileLock(self.lock_path):
            s = self._replay()
            r = s["reserves"].get(request_id)
            if not r:
                raise BudgetError("request_id %s 没有预留记录，拒绝结算" % request_id)
            if request_id in s["released"]:
                raise BudgetError("request_id %s 已释放，不得再结算" % request_id)
            prev = s["settled"].get(request_id)
            if prev:
                if abs(float(prev.get("cost_cny", 0.0)) - float(cost_cny)) < 1e-9:
                    out = dict(prev)
                    out["idempotent_repeat"] = True
                    return out
                raise BudgetError("request_id %s 已结算为 %.6f，不得改为 %.6f" % (
                    request_id, float(prev.get("cost_cny", 0.0)), float(cost_cny)))
            entry = {
                "type": "settle",
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "request_id": request_id,
                "model": r.get("model"),
                "kind": r.get("kind"),
                "cost_cny": round(float(cost_cny), 6),
                "prompt_tokens": check_tokens(prompt_tokens, "prompt_tokens"),
                "output_tokens": check_tokens(output_tokens, "output_tokens"),
                "n_images": check_tokens(n_images, "n_images"),
                "success": bool(success),
                "usage_known": bool(usage_known),
                "note": str(note)[:200],
            }
            self._append(entry)
        return dict(entry, idempotent_repeat=False)

    def settle(self, request_id: str, cost_cny: float, prompt_tokens: int = 0,
               output_tokens: int = 0, n_images: int = 1, success: bool = True,
               note: str = "") -> dict:
        self._require_authorization()
        cost = check_money(cost_cny, "cost_cny")
        return self._settle_entry(request_id, cost, prompt_tokens, output_tokens,
                                 n_images, success, True, note)

    def settle_unknown(self, request_id: str, reason: str, success: bool = False) -> dict:
        """usage 未知时，按预留的保守上限结算。"""
        self._require_authorization()
        s = self._replay()
        r = s["reserves"].get(request_id)
        if not r:
            raise BudgetError("request_id %s 没有预留记录" % request_id)
        cost = check_money(r.get("estimate_cny", 0.0), "estimate_cny")
        return self._settle_entry(request_id, cost, r.get("prompt_tokens", 0),
                                 r.get("max_output_tokens", 0), r.get("n_images", 1),
                                 success, False, "usage 未知，按保守上限结算：%s" % reason)

    def release(self, request_id: str, reason: str, confirm_not_sent: bool = False) -> dict:
        """仅当确认请求从未发出时才允许释放额度。"""
        self._require_authorization()
        if not confirm_not_sent:
            raise BudgetError("释放额度必须显式确认请求未发出（confirm_not_sent=True）")
        with FileLock(self.lock_path):
            s = self._replay()
            if request_id not in s["reserves"]:
                raise BudgetError("request_id %s 没有预留记录" % request_id)
            if request_id in s["settled"]:
                raise BudgetError("request_id %s 已结算，不得释放" % request_id)
            if request_id in s["released"]:
                out = {"type": "release", "request_id": request_id, "idempotent_repeat": True}
                return out
            entry = {"type": "release", "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                     "request_id": request_id, "reason": str(reason)[:200]}
            self._append(entry)
        return dict(entry, idempotent_repeat=False)

    # ---------- 中断恢复 ----------
    def recover(self, assume_sent: bool = True) -> list:
        """把未结算的预留按保守上限结算（进程崩溃、网络中断等）。"""
        self._require_authorization()
        s = self._replay()
        recovered = []
        for r in s["outstanding"]:
            rid = r.get("request_id")
            if not assume_sent:
                self.release(rid, "recover: 确认请求未发出", confirm_not_sent=True)
                recovered.append({"request_id": rid, "action": "release"})
                continue
            entry = self._settle_entry(rid, check_money(r.get("estimate_cny", 0.0), "estimate_cny"),
                                      r.get("prompt_tokens", 0), r.get("max_output_tokens", 0),
                                      r.get("n_images", 1), False, False,
                                      "recover: 进程中断后恢复，usage 未知，按保守上限结算")
            recovered.append({"request_id": rid, "action": "settle_unknown",
                              "cost_cny": entry.get("cost_cny")})
        return recovered

    # ---------- 预留额度 ----------
    def enable_reserve(self, note: str = "") -> None:
        """启用追加额度。只能由授权记录决定，执行器无法自行开启。"""
        self._require_authorization()
        if not self.auth.get("reserve_extra_budget_allowed"):
            raise BudgetError("授权记录未批准追加预算，执行器不得自行开启（说明文本不构成授权）")
        if not str(self.auth.get("reserve_extra_budget_approved_by") or "").strip():
            raise BudgetError("授权记录缺少追加预算的批准人")
        self.reserve_enabled = True


# ---------- 自检 ----------

def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _selftest_fixtures(tmp: Path, status="APPROVED", hard_limit=30.0,
                       formal=72, max_requests=80, concurrency=1,
                       reserve_allowed=False) -> dict:
    prices = {
        "note": "自检用合成价格表，非真实报价",
        "fx": {"usd_to_cny": 7.0, "source_url": "https://example.invalid/fx",
               "verified_on": "2026-12-17"},
        "models": {
            "selftest-model": {"currency": "CNY", "input_per_1k_tokens": 0.01,
                               "output_per_1k_tokens": 0.03, "image_per_image": 0.05,
                               "source_url": "https://example.invalid/pricing",
                               "verified_on": "2026-12-17"},
            "selftest-usd": {"currency": "USD", "input_per_1k_tokens": 2.0,
                             "output_per_1k_tokens": 12.0, "image_per_image": 0.0,
                             "source_url": "https://example.invalid/pricing",
                             "verified_on": "2026-12-17"},
            "selftest-bad-price": {"currency": "CNY", "input_per_1k_tokens": -1.0,
                                   "output_per_1k_tokens": 0.0, "image_per_image": 0.0,
                                   "source_url": "https://example.invalid/pricing",
                                   "verified_on": "2026-12-17"},
            "selftest-no-source": {"currency": "CNY", "input_per_1k_tokens": 0.01,
                                   "output_per_1k_tokens": 0.03, "image_per_image": 0.0},
            "selftest-stale": {"currency": "CNY", "input_per_1k_tokens": 0.01,
                               "output_per_1k_tokens": 0.03, "image_per_image": 0.0,
                               "source_url": "https://example.invalid/pricing",
                               "verified_on": "2020-01-01", "valid_until": "2020-12-31"},
        },
    }
    auth = {
        "status": status,
        "approved_by": "selftest" if status == "APPROVED" else None,
        "approved_at": "2026-12-17" if status == "APPROVED" else None,
        "hard_limit_cny": hard_limit,
        "formal_calls": formal,
        "max_requests": max_requests,
        "max_concurrency": concurrency,
        "models_allowed": ["selftest-model", "selftest-usd", "selftest-bad-price",
                          "selftest-no-source", "selftest-stale"],
        "reserve_extra_budget_allowed": reserve_allowed,
        "reserve_extra_budget_cny": 20.0,
        "reserve_extra_budget_approved_by": "selftest" if reserve_allowed else None,
    }
    _write(tmp / "prices.json", prices)
    _write(tmp / "auth.json", auth)
    return {"prices": tmp / "prices.json", "auth": tmp / "auth.json",
            "ledger": tmp / "ledger.jsonl", "lock": tmp / "ledger.lock"}


def selftest() -> int:
    import tempfile
    bad = 0

    def check(name, cond, detail=""):
        nonlocal bad
        ok = bool(cond)
        if not ok:
            bad += 1
        print("%s %-46s %s" % ("OK " if ok else "BAD", name, detail))

    def guard(fx, **kw):
        return BudgetGuard(ledger_path=fx["ledger"], prices_path=fx["prices"],
                           authorization_path=fx["auth"], lock_path=fx["lock"])

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # 1. 未授权必须拒绝
        fx = _selftest_fixtures(tmp / "a", status="PENDING")
        g = guard(fx)
        try:
            g.reserve("r1", "selftest-model")
            check("未授权时拒绝预留", False, "未被拒绝")
        except AuthorizationRequired:
            check("未授权时拒绝预留", True)

        # 2. 授权生效 + 预留持久化
        fx = _selftest_fixtures(tmp / "b")
        g = guard(fx)
        res = g.reserve("r1", "selftest-model", "formal", 1, 1000, 200)
        check("预留成功并持久化", fx["ledger"].exists() and res["estimate_cny"] > 0,
              "est=%.6f" % res["estimate_cny"])
        st = g.status()
        check("预留占用额度", st["reserved_cny"] > 0 and st["spent_cny"] == 0.0,
              "reserved=%.6f" % st["reserved_cny"])

        # 3. request_id 幂等预留
        again = g.reserve("r1", "selftest-model", "formal", 1, 1000, 200)
        check("重复预留幂等不重复计数", again.get("idempotent_repeat") is True
              and g.status()["total_requests"] == 1)

        # 4. 并发上限（未结算预留数）
        try:
            g.reserve("r2", "selftest-model", "formal", 1, 1000, 200)
            check("并发上限拒绝第二个未结算预留", False, "未被拒绝")
        except ConcurrencyError:
            check("并发上限拒绝第二个未结算预留", True)

        # 5. 锁冲突
        lock = FileLock(fx["lock"])
        lock.acquire()
        try:
            g.reserve("r3", "selftest-model", "formal", 1, 1000, 200)
            check("锁冲突时拒绝", False, "未被拒绝")
        except ConcurrencyError:
            check("锁冲突时拒绝", True)
        finally:
            lock.release()

        # 6. 结算与幂等
        s1 = g.settle("r1", 0.05, 1000, 150, 1, True, "selftest")
        s2 = g.settle("r1", 0.05, 1000, 150, 1, True, "selftest")
        check("重复结算幂等", s2.get("idempotent_repeat") is True)
        try:
            g.settle("r1", 0.06, 1000, 150, 1, True, "改金额")
            check("已结算金额不得篡改", False, "未被拒绝")
        except BudgetError:
            check("已结算金额不得篡改", True)

        # 7. 已结算 request_id 不得复用
        try:
            g.reserve("r1", "selftest-model")
            check("已结算 request_id 不得复用", False, "未被拒绝")
        except BudgetError:
            check("已结算 request_id 不得复用", True)

        # 8. 非法金额与 token
        for value, label in ((-1.0, "负数金额"), (float("nan"), "NaN 金额"),
                            (float("inf"), "Infinity 金额"), ("abc", "非数字金额")):
            try:
                g.settle("rX", value)
                check("%s 拒绝" % label, False, "未被拒绝")
            except BudgetError:
                check("%s 拒绝" % label, True)
        for value, label in ((-5, "负数 token"), (1.5, "非整数 token"),
                            (MAX_SANE_TOKENS + 1, "超上限 token")):
            try:
                g.reserve("rT", "selftest-model", "formal", 1, value, 10)
                check("%s 拒绝" % label, False, "未被拒绝")
            except BudgetError:
                check("%s 拒绝" % label, True)

        # 9. 非法价格 / 缺来源 / 过期 / 缺汇率
        for model, expect in (("selftest-bad-price", "不得为负数"),
                              ("selftest-no-source", "缺少来源"),
                              ("selftest-stale", "价格已过期")):
            try:
                g.reserve("rP-" + model, model)
                check("%s 拒绝" % model, False, "未被拒绝")
            except BudgetError as exc:
                check("%s 拒绝" % model, expect in str(exc), str(exc)[:50])
        fx_nofx = _selftest_fixtures(tmp / "c")
        cfg = json.loads(fx_nofx["prices"].read_text(encoding="utf-8"))
        cfg.pop("fx", None)
        _write(fx_nofx["prices"], cfg)
        try:
            guard(fx_nofx).reserve("rF", "selftest-usd")
            check("美元缺汇率 拒绝", False, "未被拒绝")
        except BudgetError as exc:
            check("美元缺汇率 拒绝", "缺少已核验汇率" in str(exc))

        # 10. 未知 usage 按保守上限结算
        fx2 = _selftest_fixtures(tmp / "d")
        g2 = guard(fx2)
        r = g2.reserve("u1", "selftest-model", "formal", 1, 1000, 200)
        su = g2.settle_unknown("u1", "模拟超时")
        check("未知 usage 按保守上限结算",
              abs(su["cost_cny"] - r["estimate_cny"]) < 1e-9 and su["usage_known"] is False,
              "cost=%.6f" % su["cost_cny"])

        # 11. 进程崩溃恢复
        fx3 = _selftest_fixtures(tmp / "e")
        g3 = guard(fx3)
        g3.reserve("c1", "selftest-model", "formal", 1, 1000, 200)
        del g3  # 模拟进程崩溃：预留已落盘，结算未发生
        g3b = guard(fx3)
        before = g3b.status()["n_outstanding"]
        rec = g3b.recover()
        after = g3b.status()
        check("崩溃后未结算预留被恢复", before == 1 and len(rec) == 1
              and after["n_outstanding"] == 0 and after["spent_cny"] > 0,
              "recovered=%d spent=%.6f" % (len(rec), after["spent_cny"]))

        # 12. release 必须显式确认
        fx4 = _selftest_fixtures(tmp / "f")
        g4 = guard(fx4)
        g4.reserve("x1", "selftest-model")
        try:
            g4.release("x1", "未确认")
            check("release 缺少确认被拒绝", False, "未被拒绝")
        except BudgetError:
            check("release 缺少确认被拒绝", True)
        g4.release("x1", "确认未发出", confirm_not_sent=True)
        check("release 成功后额度归还", g4.status()["n_outstanding"] == 0)

        # 13. 执行器不得自行开启预留预算
        fx5 = _selftest_fixtures(tmp / "g", reserve_allowed=False)
        g5 = guard(fx5)
        try:
            g5.enable_reserve("我自行决定追加")
            check("未授权不得开启预留预算", False, "未被拒绝")
        except BudgetError:
            check("未授权不得开启预留预算", True)
        fx6 = _selftest_fixtures(tmp / "h", reserve_allowed=True)
        g6 = guard(fx6)
        g6.enable_reserve()
        check("授权记录批准后方可开启", g6.status()["effective_limit_cny"] == 50.0)

        # 14. 预算上限与请求上限
        fx7 = _selftest_fixtures(tmp / "i", hard_limit=0.10, formal=2, max_requests=3)
        g7 = guard(fx7)
        g7.reserve("b1", "selftest-model", "formal", 1, 1000, 200)
        g7.settle("b1", 0.09, 1000, 200, 1, True)
        try:
            g7.reserve("b2", "selftest-model", "formal", 1, 1000, 200)
            check("预算上限拒绝", False, "未被拒绝")
        except BudgetError as exc:
            check("预算上限拒绝", "超出额度" in str(exc))

        fx8 = _selftest_fixtures(tmp / "j", hard_limit=100.0, formal=1, max_requests=1)
        g8 = guard(fx8)
        g8.reserve("q1", "selftest-model", "formal", 1, 10, 10)
        g8.settle("q1", 0.001, 10, 10, 1, True)
        try:
            g8.reserve("q2", "selftest-model", "probe", 1, 10, 10)
            check("总请求上限拒绝", False, "未被拒绝")
        except BudgetError as exc:
            check("总请求上限拒绝", "总请求上限" in str(exc))

        # 15. 超支后拒绝新请求
        fx9 = _selftest_fixtures(tmp / "k", hard_limit=0.06)
        g9 = guard(fx9)
        g9.reserve("o1", "selftest-model", "formal", 1, 100, 100)
        g9.settle("o1", 0.08, 100, 100, 1, True)
        try:
            g9.reserve("o2", "selftest-model", "formal", 1, 10, 10)
            check("超支后拒绝新请求", False, "未被拒绝")
        except BudgetError as exc:
            check("超支后拒绝新请求", "超支" in str(exc))

        # 16. 账本不含密钥字段
        text = fx["ledger"].read_text(encoding="utf-8").lower()
        leaked = any(tok in text for tok in ("api_key", "apikey", "bearer", "secret", "authorization"))
        check("账本不含密钥字段", not leaked)

    print("selftest: %s" % ("全部通过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--recover", action="store_true")
    ap.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    ap.add_argument("--prices", default=str(DEFAULT_PRICES))
    ap.add_argument("--authorization", default=str(DEFAULT_AUTH))
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    g = BudgetGuard(ledger_path=Path(args.ledger), prices_path=Path(args.prices),
                    authorization_path=Path(args.authorization))
    if args.recover:
        print(json.dumps({"recovered": g.recover()}, ensure_ascii=False, indent=2))
        return 0
    if args.status:
        print(json.dumps(g.status(), ensure_ascii=False, indent=2))
        return 0
    ap.error("需要 --selftest、--status 或 --recover；本模块不会发起任何网络调用")
    return 2


if __name__ == "__main__":
    sys.exit(main())
