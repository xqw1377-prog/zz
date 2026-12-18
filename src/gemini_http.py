# -*- coding: utf-8 -*-
"""ZZ-P2-004R1：Gemini generateContent 的真实 HTTP 实现（标准库 urllib，无新增依赖）。

本文件是新增文件，不修改任何冻结对象。
只在获得授权、且联调检查点通过后使用。

纪律：
  - 密钥只从环境变量 ZH_GEMINI_API_KEY 读取，只写入 x-goog-api-key 请求头；
  - 密钥绝不写入日志、返回值、异常信息或账本；任何输出中的密钥片段一律脱敏；
  - HTTP 4xx/5xx 不做自动重试（重试必须由上层显式决定，避免连续盲目重试）；
  - 原始响应可选落盘，用于保留全部原始输出。

ZZ-P2-005R 修复（错误响应截断）：
  - 旧实现先按 MAX_ERROR_CHARS 截断正文，再把截断后的文本塞进异常，
    导致 quotaMetric / quotaId / quotaValue(limit) / quotaDimensions(model) /
    retryDelay 等判定字段在保存前就丢失，429 无法离线定性；
  - 新实现先完整读取并解析错误响应，再统一脱敏，提取结构化诊断字段，
    通过异常对象的 diagnostics 属性与 raw_log 两条路径保留；
  - MAX_ERROR_CHARS 只用于人类可读的异常摘要，不再用于丢弃诊断字段。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from remote_executor import Disconnected, TransportError, TransportTimeout  # noqa: E402

API_KEY_ENV = "ZH_GEMINI_API_KEY"
DEFAULT_USER_AGENT = "zz-p2-004r1/1.0"

# 仅用于异常摘要与原始片段的长度上限；结构化诊断字段不受此限制。
MAX_ERROR_CHARS = 300
MAX_DIAG_TEXT_CHARS = 4000

# 形如 Google API Key 的字符串，即使不是当前密钥也一律脱敏。
_KEY_LIKE = re.compile(r"AIza[0-9A-Za-z_\-]{8,}")

# 错误文案中的配额行（details 缺失时的兜底解析）：
#   * Quota exceeded for metric: <metric>, limit: <n>, model: <model>
_MSG_QUOTA = re.compile(
    r"Quota exceeded for metric:\s*([^,\n]+),\s*limit:\s*(-?\d+)"
    r"(?:,\s*model:\s*([^\s\n]+))?")
_MSG_RETRY = re.compile(r"Please retry in\s*([0-9]+(?:\.[0-9]+)?\s*[a-zA-Z]+)")


def _redact(text: str, key: str) -> str:
    if not text:
        return ""
    if key:
        text = text.replace(key, "[REDACTED]")
    return _KEY_LIKE.sub("[REDACTED]", text)


def _redact_obj(obj, key: str):
    """递归脱敏：字符串走 _redact，容器保持结构。"""
    if isinstance(obj, str):
        return _redact(obj, key)
    if isinstance(obj, dict):
        return {str(k): _redact_obj(v, key) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_redact_obj(v, key) for v in obj]
    return obj


def parse_error_diagnostics(body_text: str, http_status: int, key: str = "") -> dict:
    """先完整解析错误响应，再脱敏提取诊断字段。

    返回结构固定，缺失项一律为 None / 空列表，不猜测、不补全。
    """
    text = body_text or ""
    diag = {
        "http_status": http_status,
        "parsed": False,
        "grpc_status": None,
        "error_code": None,
        "message": "",
        "quota_violations": [],
        "retry_delay": None,
        "error_info": [],
        "details_types": [],
        "message_quota": None,
        "message_retry": None,
        "body_chars": len(text),
        "body_truncated": False,
        "raw_excerpt": "",
    }

    parsed = None
    try:
        parsed = json.loads(text)
    except Exception:  # noqa: BLE001
        parsed = None

    if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
        parsed = parsed[0]  # OpenAI 兼容端点会把错误体包成单元素数组

    if isinstance(parsed, dict):
        diag["parsed"] = True
        err = parsed.get("error")
        if not isinstance(err, dict):
            err = parsed
        diag["grpc_status"] = err.get("status")
        diag["error_code"] = err.get("code")
        message = err.get("message")
        diag["message"] = _redact(str(message), key)[:MAX_DIAG_TEXT_CHARS] if message else ""
        for d in err.get("details") or []:
            if not isinstance(d, dict):
                continue
            dtype = str(d.get("@type", ""))
            diag["details_types"].append(dtype)
            if dtype.endswith("google.rpc.QuotaFailure"):
                for v in d.get("violations") or []:
                    if not isinstance(v, dict):
                        continue
                    diag["quota_violations"].append({
                        "quota_metric": _redact_obj(v.get("quotaMetric"), key),
                        "quota_id": _redact_obj(v.get("quotaId"), key),
                        "quota_dimensions": _redact_obj(v.get("quotaDimensions"), key),
                        "quota_value": _redact_obj(v.get("quotaValue"), key),
                    })
            elif dtype.endswith("google.rpc.RetryInfo"):
                diag["retry_delay"] = _redact_obj(d.get("retryDelay"), key)
            elif dtype.endswith("google.rpc.ErrorInfo"):
                diag["error_info"].append({
                    "reason": _redact_obj(d.get("reason"), key),
                    "domain": _redact_obj(d.get("domain"), key),
                    "metadata": _redact_obj(d.get("metadata"), key),
                })
    else:
        excerpt = text[:MAX_DIAG_TEXT_CHARS]
        diag["raw_excerpt"] = _redact(excerpt, key)
        diag["body_truncated"] = len(text) > MAX_DIAG_TEXT_CHARS

    msg = diag["message"] or diag["raw_excerpt"]
    m = _MSG_QUOTA.search(msg)
    if m:
        diag["message_quota"] = {
            "metric": m.group(1).strip(),
            "limit": int(m.group(2)),
            "model": (m.group(3) or "").strip() or None,
        }
    m2 = _MSG_RETRY.search(msg)
    if m2:
        diag["message_retry"] = m2.group(1).strip()

    return diag


def summarize_error(diag: dict) -> str:
    """人类可读摘要：优先带上配额判定字段，长度受 MAX_ERROR_CHARS 约束。"""
    head = "HTTP %s" % diag.get("http_status")
    if diag.get("grpc_status"):
        head += " %s" % diag["grpc_status"]
    bits = []
    for v in diag.get("quota_violations") or []:
        dims = v.get("quota_dimensions") or {}
        model = dims.get("model") if isinstance(dims, dict) else None
        bits.append("quotaId=%s metric=%s limit=%s model=%s" % (
            v.get("quota_id"), v.get("quota_metric"), v.get("quota_value"), model))
    mq = diag.get("message_quota")
    if mq and not bits:
        bits.append("metric=%s limit=%s model=%s" % (mq["metric"], mq["limit"], mq["model"]))
    if diag.get("retry_delay"):
        bits.append("retryDelay=%s" % diag["retry_delay"])
    elif diag.get("message_retry"):
        bits.append("retry=%s" % diag["message_retry"])
    if not bits:
        bits.append((diag.get("message") or diag.get("raw_excerpt") or "")[:MAX_ERROR_CHARS])
    return "%s：%s" % (head, "；".join(bits))


def _append_raw(raw_log: Path | None, record: dict) -> None:
    if raw_log is None:
        return
    raw_log.parent.mkdir(parents=True, exist_ok=True)
    with raw_log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def make_http_post(raw_log: Path | None = None, user_agent: str = DEFAULT_USER_AGENT):
    """构造可注入 GeminiTransport 的 http_post 回调。

    返回值契约与 remote_executor.GeminiTransport._post 一致：
    成功时返回解析后的响应字典；失败时抛出 TransportTimeout / Disconnected / TransportError，
    由执行器按保守上限结算。

    HTTP 错误抛出的 TransportError 额外带 diagnostics 属性（结构化诊断字段，已脱敏）。
    """
    key = os.environ.get(API_KEY_ENV, "")

    def http_post(url, headers, body, timeout):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        for name, value in (headers or {}).items():
            req.add_header(name, value)
        req.add_header("user-agent", user_agent)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = resp.getcode()
                text = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            body_text = ""
            try:
                body_text = exc.read().decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                body_text = ""
            diag = parse_error_diagnostics(body_text, exc.code, key)
            _append_raw(raw_log, {"url": _redact(url, key), "http_status": exc.code,
                                  "error_diagnostics": diag})
            err = TransportError(summarize_error(diag))
            err.diagnostics = diag
            raise err
        except socket.timeout:
            raise TransportTimeout("请求超时（%s 秒）" % timeout)
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, socket.timeout):
                raise TransportTimeout("请求超时（%s 秒）" % timeout)
            raise Disconnected("网络错误：%s" % _redact(str(exc.reason), key))
        try:
            parsed = json.loads(text)
        except Exception:  # noqa: BLE001
            diag = parse_error_diagnostics(text, status, key)
            _append_raw(raw_log, {"url": _redact(url, key), "http_status": status,
                                  "error_diagnostics": diag})
            err = TransportError("响应不是合法 JSON（HTTP %s）" % status)
            err.diagnostics = diag
            raise err
        _append_raw(raw_log, {"url": _redact(url, key), "http_status": status,
                              "response": parsed})
        return parsed

    return http_post


class _FakeResp:
    def __init__(self, status, text):
        self._status = status
        self._text = text

    def getcode(self):
        return self._status

    def read(self):
        return self._text.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# 429 完整错误体样例：正文远长于 MAX_ERROR_CHARS，用于证明诊断字段不再被截断丢弃。
QUOTA_429_BODY = json.dumps({
    "error": {
        "code": 429,
        "message": ("You exceeded your current quota, please check your plan and billing "
                    "details. For more information on this error, head to: "
                    "https://aistudio.google.com/docs/rate-limits. To monitor your current "
                    "usage, head to: https://aistudio.google.com/rate-limit. "
                    "* Quota exceeded for metric: "
                    "generativelanguage.googleapis.com/generate_content_free_tier_requests, "
                    "limit: 0, model: gemini-3.1-pro-preview "
                    "Please retry in 10h17m5.723541104s."),
        "status": "RESOURCE_EXHAUSTED",
        "details": [
            {"@type": "type.googleapis.com/google.rpc.QuotaFailure",
             "violations": [{
                 "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
                 "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                 "quotaDimensions": {"location": "global", "model": "gemini-3.1-pro-preview"},
                 "quotaValue": "0"}]},
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "41s"},
            {"@type": "type.googleapis.com/google.rpc.ErrorInfo",
             "reason": "RATE_LIMIT_EXCEEDED", "domain": "googleapis.com",
             "metadata": {"service": "generativelanguage.googleapis.com"}},
        ],
    }
}, ensure_ascii=False)


def selftest() -> int:
    """离线自检：全部使用假 urlopen，不产生任何真实网络请求，不读取真实密钥。"""
    import tempfile
    bad = 0

    def check(name, cond, detail=""):
        nonlocal bad
        ok = bool(cond)
        if not ok:
            bad += 1
        print("%s %-46s %s" % ("OK " if ok else "BAD", name, detail))

    real_urlopen = urllib.request.urlopen
    real_key = os.environ.get(API_KEY_ENV)
    os.environ[API_KEY_ENV] = "selftest-not-a-real-key"
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            raw_log = tmp / "raw.jsonl"
            body = {"contents": [{"parts": [{"text": "看图"}]}]}
            headers = {"content-type": "application/json",
                       "x-goog-api-key": "selftest-not-a-real-key"}
            url = "https://example.invalid/v1beta/models/selftest-model:generateContent"

            ok_payload = {"candidates": [{"content": {"parts": [{"text": "hi"}]},
                                          "finishReason": "STOP"}],
                          "usageMetadata": {"promptTokenCount": 900,
                                            "candidatesTokenCount": 30},
                          "modelVersion": "selftest-model"}

            # 1. 正常 200
            urllib.request.urlopen = lambda req, timeout=None: _FakeResp(
                200, json.dumps(ok_payload, ensure_ascii=False))
            post = make_http_post(raw_log=raw_log)
            resp = post(url, headers, body, 60)
            check("正常响应解析为字典", isinstance(resp, dict)
                  and resp.get("modelVersion") == "selftest-model")

            # 2. HTTP 错误 -> TransportError，且错误信息不含密钥
            def raise_http(req, timeout=None):
                err = urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
                err.read = lambda: b'{"error":{"message":"key selftest-not-a-real-key rejected"}}'
                raise err
            urllib.request.urlopen = raise_http
            try:
                post(url, headers, body, 60)
                check("HTTP 403 转为 TransportError", False, "未抛出")
            except TransportError as exc:
                check("HTTP 403 转为 TransportError", "403" in str(exc))
                check("错误信息不含密钥", "selftest-not-a-real-key" not in str(exc),
                      str(exc)[:60])
                check("403 附带结构化诊断", isinstance(getattr(exc, "diagnostics", None), dict))

            # 3. 429 完整错误体：诊断字段必须完整保留（正文长度远超 MAX_ERROR_CHARS）
            def raise_429(req, timeout=None):
                err = urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
                payload = QUOTA_429_BODY.replace("gemini-3.1-pro-preview",
                                                 "gemini-3.1-pro-preview")
                err.read = lambda: payload.encode("utf-8")
                raise err
            urllib.request.urlopen = raise_429
            try:
                post(url, headers, body, 60)
                check("HTTP 429 转为 TransportError", False, "未抛出")
            except TransportError as exc:
                diag = getattr(exc, "diagnostics", None) or {}
                check("429 诊断：HTTP 状态与 gRPC 状态",
                      diag.get("http_status") == 429
                      and diag.get("grpc_status") == "RESOURCE_EXHAUSTED")
                v = (diag.get("quota_violations") or [{}])[0]
                check("429 诊断：quotaId 完整保留",
                      v.get("quota_id") == "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                      str(v.get("quota_id")))
                check("429 诊断：quotaMetric 完整保留",
                      str(v.get("quota_metric", "")).endswith("generate_content_free_tier_requests"))
                check("429 诊断：limit（quotaValue）完整保留", v.get("quota_value") == "0")
                check("429 诊断：模型维度完整保留",
                      (v.get("quota_dimensions") or {}).get("model") == "gemini-3.1-pro-preview")
                check("429 诊断：retryDelay 完整保留", diag.get("retry_delay") == "41s")
                check("429 诊断：ErrorInfo 保留",
                      (diag.get("error_info") or [{}])[0].get("reason") == "RATE_LIMIT_EXCEEDED")
                check("429 诊断：文案兜底解析出 limit=0",
                      (diag.get("message_quota") or {}).get("limit") == 0)
                check("429 摘要包含 quotaId 与 limit",
                      "GenerateRequestsPerDayPerProjectPerModel-FreeTier" in str(exc)
                      and "limit=0" in str(exc), str(exc)[:80])
                check("429 诊断未因长度被截断", diag.get("parsed") is True
                      and diag.get("body_truncated") is False)

            # 4. 错误体中出现密钥或形似密钥的片段：一律脱敏
            def raise_leak(req, timeout=None):
                err = urllib.error.HTTPError(url, 400, "Bad Request", {}, None)
                err.read = lambda: json.dumps({
                    "error": {"code": 400, "status": "INVALID_ARGUMENT",
                              "message": "key selftest-not-a-real-key and AIzaSyDUMMYDUMMYDUMMY1234 rejected",
                              "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                                           "reason": "API_KEY_INVALID",
                                           "metadata": {"key": "AIzaSyDUMMYDUMMYDUMMY1234"}}]},
                }, ensure_ascii=False).encode("utf-8")
                raise err
            urllib.request.urlopen = raise_leak
            try:
                post(url, headers, body, 60)
                check("含密钥的错误体被拒绝", False, "未抛出")
            except TransportError as exc:
                diag = getattr(exc, "diagnostics", None) or {}
                blob = json.dumps(diag, ensure_ascii=False) + str(exc)
                check("错误体中的密钥被脱敏",
                      "selftest-not-a-real-key" not in blob
                      and "AIzaSyDUMMYDUMMYDUMMY1234" not in blob)
                check("脱敏后仍保留 reason", "API_KEY_INVALID" in blob)

            # 5. 超时 -> TransportTimeout
            def raise_timeout(req, timeout=None):
                raise socket.timeout("timed out")
            urllib.request.urlopen = raise_timeout
            try:
                post(url, headers, body, 60)
                check("超时转为 TransportTimeout", False, "未抛出")
            except TransportTimeout:
                check("超时转为 TransportTimeout", True)

            # 6. 网络错误 -> Disconnected
            def raise_urlerror(req, timeout=None):
                raise urllib.error.URLError("connection refused")
            urllib.request.urlopen = raise_urlerror
            try:
                post(url, headers, body, 60)
                check("网络错误转为 Disconnected", False, "未抛出")
            except Disconnected:
                check("网络错误转为 Disconnected", True)

            # 7. 非 JSON 响应 -> TransportError
            urllib.request.urlopen = lambda req, timeout=None: _FakeResp(200, "not-json")
            try:
                post(url, headers, body, 60)
                check("非 JSON 响应被拒绝", False, "未抛出")
            except TransportError as exc:
                check("非 JSON 响应被拒绝", True)
                check("非 JSON 响应附带诊断",
                      (getattr(exc, "diagnostics", None) or {}).get("parsed") is False)

            # 8. 落盘内容：保留诊断，且不含密钥
            text = raw_log.read_text(encoding="utf-8") if raw_log.exists() else ""
            check("原始响应已落盘", "modelVersion" in text)
            check("错误诊断已落盘", "quota_violations" in text
                  and "GenerateRequestsPerDayPerProjectPerModel-FreeTier" in text)
            check("落盘内容不含密钥",
                  "selftest-not-a-real-key" not in text
                  and "AIzaSyDUMMYDUMMYDUMMY1234" not in text)
    finally:
        urllib.request.urlopen = real_urlopen
        if real_key is None:
            os.environ.pop(API_KEY_ENV, None)
        else:
            os.environ[API_KEY_ENV] = real_key

    print("selftest: %s" % ("全部通过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    ap.error("本模块只提供 http_post 工厂与 --selftest，不会自行发起任何远程请求")
    return 2


if __name__ == "__main__":
    sys.exit(main())
