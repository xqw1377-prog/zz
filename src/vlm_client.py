# -*- coding: utf-8 -*-
"""本地 llama.cpp 多模态服务客户端（真实推理，不做任何结果模拟）。

服务地址默认 http://127.0.0.1:8089，由 models/llamacpp/llama-server.exe 常驻。
所有调用都记录墙钟耗时、token 用量与失败原因，写入 JSONL 供实验复算。
"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

DEFAULT_BASE = "http://127.0.0.1:8089"


@dataclass
class VLMResult:
    ok: bool
    text: str = ""
    error: str = ""
    wall_s: float = 0.0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def as_record(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "error": self.error,
            "wall_s": round(self.wall_s, 3),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "text": self.text,
        }


def encode_image(path: str | Path) -> str:
    data = Path(path).read_bytes()
    suffix = Path(path).suffix.lower()
    mime = "image/png" if suffix == ".png" else "image/jpeg"
    return "data:" + mime + ";base64," + base64.b64encode(data).decode("ascii")


class VLMClient:
    def __init__(self, base_url: str = DEFAULT_BASE, model: str = "qwen3-vl-2b-instruct",
                 timeout: int = 900):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.session = requests.Session()

    def health(self) -> bool:
        try:
            r = self.session.get(self.base_url + "/health", timeout=10)
            return r.status_code == 200
        except Exception:  # noqa: BLE001
            return False

    def chat(
        self,
        user_text: str,
        images: list[str | Path] | None = None,
        system_text: str | None = None,
        max_tokens: int = 512,
        temperature: float = 0.0,
        json_mode: bool = False,
        seed: int | None = 0,
    ) -> VLMResult:
        messages: list[dict[str, Any]] = []
        if system_text:
            messages.append({"role": "system", "content": system_text})
        content: list[dict[str, Any]] = []
        for img in images or []:
            content.append({"type": "image_url", "image_url": {"url": encode_image(img)}})
        content.append({"type": "text", "text": user_text})
        messages.append({"role": "user", "content": content})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        if seed is not None:
            payload["seed"] = seed
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        t0 = time.perf_counter()
        try:
            resp = self.session.post(
                self.base_url + "/v1/chat/completions", json=payload, timeout=self.timeout
            )
            wall = time.perf_counter() - t0
            if resp.status_code != 200:
                return VLMResult(ok=False, error="HTTP %d: %s" % (resp.status_code, resp.text[:300]),
                                 wall_s=wall)
            data = resp.json()
            text = data["choices"][0]["message"]["content"] or ""
            usage = data.get("usage", {})
            return VLMResult(
                ok=True,
                text=text,
                wall_s=wall,
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                raw=data,
            )
        except Exception as exc:  # noqa: BLE001
            return VLMResult(ok=False, error=repr(exc)[:300], wall_s=time.perf_counter() - t0)


def extract_json(text: str) -> tuple[dict[str, Any] | None, str]:
    """从模型输出中提取第一个 JSON 对象；失败返回 (None, 原因)。"""
    if not text:
        return None, "empty"
    s = text.strip()
    fence = chr(96) * 3
    if s.startswith(fence):
        parts = s.split(fence)
        s = parts[1] if len(parts) >= 2 else s
        if s.lower().startswith("json"):
            s = s[4:]
        s = s.strip()
    start = s.find("{")
    if start < 0:
        return None, "no-brace"
    depth = 0
    for i in range(start, len(s)):
        ch = s[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = s[start:i + 1]
                try:
                    return json.loads(candidate), ""
                except json.JSONDecodeError as exc:
                    return None, "json-error: %s" % exc.msg
    return None, "unbalanced"
