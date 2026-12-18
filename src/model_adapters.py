# -*- coding: utf-8 -*-
"""统一视觉模型适配器（ZZ-P2-003 任务 E）。

目标：让同一套评测题目可以喂给不同来源的模型，避免绑定单一供应商。

纪律：
  - 默认只允许本机回环地址；任何远程调用都必须显式设置环境变量后才允许；
  - 本模块不做任何自动推理；是否运行由负责人决定；
  - 每个适配器都必须记录模型标识与采样参数，供复现使用。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vlm_client import VLMClient, extract_json  # noqa: E402
from eval_semantics import decode_display  # noqa: E402

PROMPT_TEMPLATE = ("你将看到一张图片和若干选项。请只输出一个 JSON 对象：\n"
                   "{\"choice\": \"选项原文\", \"confidence\": 0 到 1 的小数}\n"
                   "不要输出任何其他文字。\n\n问题：%s\n选项：%s")


class AdapterError(Exception):
    pass


def build_prompt(question: str, options: list[str]) -> str:
    return PROMPT_TEMPLATE % (question, "、".join(options))


def parse_answer(text: str, options: list[str]) -> dict:
    """把模型原始输出解析为一个合法选项显示文本。

    本函数只负责「原始输出 → 显示文本」，不负责显示文本 → 语义身份；
    后者统一由 eval_semantics.decode_answer 完成（经 eval_kit.decode_row）。
    合法性判定复用 eval_semantics.decode_display，禁止在此另写匹配规则。
    """
    parsed, err = extract_json(text or "")
    if parsed:
        candidate = str(parsed.get("choice", "")).strip()
        dec = decode_display(candidate, options)
        if dec.status == "ok":
            try:
                conf = float(parsed.get("confidence", 0.0))
            except Exception:
                conf = 0.0
            return {"choice": dec.display_text, "confidence": max(0.0, min(1.0, conf)),
                    "raw": text, "parse": "json", "decode_status": dec.status}
        return {"choice": "", "confidence": 0.0, "raw": text,
                "parse": "json-invalid-choice", "parse_error": err,
                "decode_status": dec.status, "decode_detail": dec.detail}
    dec = decode_display(text or "", options, allow_substring=True)
    if dec.status == "ok":
        return {"choice": dec.display_text, "confidence": 0.0, "raw": text,
                "parse": "text-match", "decode_status": dec.status}
    return {"choice": "", "confidence": 0.0, "raw": text,
            "parse": "unparsed", "parse_error": err,
            "decode_status": dec.status, "decode_detail": dec.detail}


class BaseVisionAdapter:
    name = "base"

    def describe(self) -> dict:
        raise NotImplementedError

    def _chat(self, image_path: Path, prompt: str) -> str:
        raise NotImplementedError

    def answer(self, image_path: Path, prompt: str, options: list[str]) -> dict:
        text = self._chat(Path(image_path), build_prompt(prompt, options))
        out = parse_answer(text, options)
        out["adapter"] = self.name
        out["adapter_info"] = self.describe()
        return out


class LlamaCppAdapter(BaseVisionAdapter):
    """本机 llama.cpp 服务（OpenAI 兼容接口）。只允许回环地址。"""

    name = "llamacpp"

    def __init__(self, base_url: str = "http://127.0.0.1:8089",
                 model: str = "qwen3-vl-2b-instruct", max_tokens: int = 200,
                 temperature: float = 0.0, seed: int | None = 0):
        host = base_url.split("//")[-1].split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            raise AdapterError("本地适配器只允许回环地址，当前为 %s" % host)
        self.client = VLMClient(base_url=base_url, model=model)
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.seed = seed

    def describe(self) -> dict:
        return {"adapter": self.name, "base_url": self.client.base_url, "model": self.model,
                "max_tokens": self.max_tokens, "temperature": self.temperature,
                "seed": self.seed, "remote": False}

    def _chat(self, image_path: Path, prompt: str) -> str:
        r = self.client.chat(prompt, images=[image_path], max_tokens=self.max_tokens,
                             temperature=self.temperature, json_mode=True, seed=self.seed)
        if not r.ok:
            raise AdapterError("本地推理失败：%s" % r.error)
        return r.text


class OpenAICompatibleAdapter(BaseVisionAdapter):
    """任意 OpenAI 兼容的远程服务。默认禁用，必须显式授权后才会创建。"""

    name = "openai-compatible"

    def __init__(self, base_url: str, model: str, api_key: str,
                 max_tokens: int = 200, temperature: float = 0.0):
        if os.environ.get("ZH_ALLOW_REMOTE") != "1":
            raise AdapterError("远程调用未授权：需要设置环境变量 ZH_ALLOW_REMOTE=1")
        if not api_key:
            raise AdapterError("缺少 API 密钥")
        self.client = VLMClient(base_url=base_url, model=model)
        self.client.session.headers.update({"Authorization": "Bearer %s" % api_key})
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature

    def describe(self) -> dict:
        return {"adapter": self.name, "base_url": self.client.base_url, "model": self.model,
                "max_tokens": self.max_tokens, "temperature": self.temperature,
                "remote": True}

    def _chat(self, image_path: Path, prompt: str) -> str:
        r = self.client.chat(prompt, images=[image_path], max_tokens=self.max_tokens,
                             temperature=self.temperature, json_mode=True, seed=None)
        if not r.ok:
            raise AdapterError("远程推理失败：%s" % r.error)
        return r.text


class StubAdapter(BaseVisionAdapter):
    """离线假适配器：总是选第一个选项，用于验证接口与评测流程，不产生任何推理。"""

    name = "stub"

    def describe(self) -> dict:
        return {"adapter": self.name, "remote": False, "note": "离线假适配器"}

    def _chat(self, image_path: Path, prompt: str) -> str:
        return "{}"

    def answer(self, image_path: Path, prompt: str, options: list[str]) -> dict:
        choice = options[0] if options else ""
        return {"choice": choice, "confidence": 0.5,
                "raw": json.dumps({"choice": choice, "confidence": 0.5}, ensure_ascii=False),
                "parse": "stub", "adapter": self.name, "adapter_info": self.describe()}


ADAPTERS = {
    "llamacpp": LlamaCppAdapter,
    "openai-compatible": OpenAICompatibleAdapter,
    "stub": StubAdapter,
}


def get_adapter(name: str, **kwargs) -> BaseVisionAdapter:
    if name not in ADAPTERS:
        raise AdapterError("未知适配器：%s（可用：%s）" % (name, ", ".join(ADAPTERS)))
    return ADAPTERS[name](**kwargs)


def selftest() -> int:
    import eval_kit as K
    items = K.build_items(n_scene=1)
    kit = K.Kit(seed=1, variants=1)
    stub = StubAdapter()
    results = []
    for spec in kit.plan(items):
        item = next(i for i in items if i.item_id == spec["item_id"])
        img = K.WORK / "adapter_selftest" / ("%s_v%d.jpg" % (item.item_id, spec["variant"]))
        K.render(item, spec["slot_of"], spec["label_of"], img)
        options = kit.prompt_options(item, spec["label_of"])
        ans = stub.answer(img, item.prompt, options)
        row = K.decode_row(item, spec, ans)
        row["raw"] = row["raw"][:120]
        results.append(row)
    s = K.score(results)
    print(json.dumps({"adapter": stub.describe(), "n": s["n_answered"],
                      "content_accuracy": s["content_accuracy"],
                      "grid_slot_preference": s["grid_slot_preference"],
                      "label_preference_multi": s["label_preference_multi"]}, ensure_ascii=False, indent=2))
    # 远程适配器必须拒绝创建
    try:
        OpenAICompatibleAdapter("https://example.invalid", "m", "k")
        print("BAD 远程适配器未被拒绝")
        return 1
    except AdapterError as exc:
        print("OK 远程适配器默认拒绝：%s" % exc)
    try:
        LlamaCppAdapter(base_url="http://example.invalid:8089")
        print("BAD 本地适配器接受了非回环地址")
        return 1
    except AdapterError as exc:
        print("OK 本地适配器拒绝非回环地址：%s" % exc)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.list:
        print(json.dumps({k: v.__doc__ or "" for k, v in ADAPTERS.items()}, ensure_ascii=False, indent=2))
        return 0
    if args.selftest:
        return selftest()
    ap.error("需要 --list 或 --selftest；本模块不会自动发起任何推理")
    return 2


if __name__ == "__main__":
    sys.exit(main())
