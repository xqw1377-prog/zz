# -*- coding: utf-8 -*-
"""ZZ-P2-004R1：Gemini generateContent 的真实 HTTP 实现（标准库 urllib，无新增依赖）。

本文件是新增文件，不修改任何冻结对象。
只在获得授权、且联调检查点通过后使用。

纪律：
  - 密钥只从环境变量 ZH_GEMINI_API_KEY 读取，只写入 x-goog-api-key 请求头；
  - 密钥绝不写入日志、返回值、异常信息或账本；任何输出中的密钥片段一律脱敏；
  - HTTP 4xx/5xx 不做自动重试（重试必须由上层显式决定，避免连续盲目重试）；
  - 原始响应可选落盘，用于保留全部原始输出。
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from remote_executor import Disconnected, TransportError, TransportTimeout  # noqa: E402

API_KEY_ENV = "ZH_GEMINI_API_KEY"
DEFAULT_USER_AGENT = "zz-p2-004r1/1.0"
MAX_ERROR_CHARS = 300


def _redact(text: str, key: str) -> str:
    if not text:
        return ""
    if key:
        text = text.replace(key, "[REDACTED]")
    return text


def make_http_post(raw_log: Path | None = None, user_agent: str = DEFAULT_USER_AGENT):
    """构造可注入 GeminiTransport 的 http_post 回调。

    返回值契约与 remote_executor.GeminiTransport._post 一致：
    成功时返回解析后的响应字典；失败时抛出 TransportTimeout / Disconnected / TransportError，
    由执行器按保守上限结算。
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
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:MAX_ERROR_CHARS]
            except Exception:  # noqa: BLE001
                detail = ""
            raise TransportError("HTTP %s：%s" % (exc.code, _redact(detail, key)))
        except socket.timeout:
            raise TransportTimeout("请求超时（%s 秒）" % timeout)
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, socket.timeout):
                raise TransportTimeout("请求超时（%s 秒）" % timeout)
            raise Disconnected("网络错误：%s" % _redact(str(exc.reason), key))
        try:
            parsed = json.loads(text)
        except Exception:  # noqa: BLE001
            raise TransportError("响应不是合法 JSON（HTTP %s）" % status)
        if raw_log is not None:
            record = {"url": url, "http_status": status, "response": parsed}
            raw_log.parent.mkdir(parents=True, exist_ok=True)
            with raw_log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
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

            # 3. 超时 -> TransportTimeout
            def raise_timeout(req, timeout=None):
                raise socket.timeout("timed out")
            urllib.request.urlopen = raise_timeout
            try:
                post(url, headers, body, 60)
                check("超时转为 TransportTimeout", False, "未抛出")
            except TransportTimeout:
                check("超时转为 TransportTimeout", True)

            # 4. 网络错误 -> Disconnected
            def raise_urlerror(req, timeout=None):
                raise urllib.error.URLError("connection refused")
            urllib.request.urlopen = raise_urlerror
            try:
                post(url, headers, body, 60)
                check("网络错误转为 Disconnected", False, "未抛出")
            except Disconnected:
                check("网络错误转为 Disconnected", True)

            # 5. 非 JSON 响应 -> TransportError
            urllib.request.urlopen = lambda req, timeout=None: _FakeResp(200, "not-json")
            try:
                post(url, headers, body, 60)
                check("非 JSON 响应被拒绝", False, "未抛出")
            except TransportError:
                check("非 JSON 响应被拒绝", True)

            # 6. 原始响应落盘且不含密钥
            text = raw_log.read_text(encoding="utf-8") if raw_log.exists() else ""
            check("原始响应已落盘", "modelVersion" in text)
            check("落盘内容不含密钥", "selftest-not-a-real-key" not in text)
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
