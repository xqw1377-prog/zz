# -*- coding: utf-8 -*-
"""ZZ-P2-004R2：评测语义层（V0.3）。

把五个概念彻底分离：

  semantic_id         稳定语义身份（评分与一致性的唯一依据）
  display_text        显示文本（模型看到并回答的字符串）
  display_index       显示位置（仅用于测量选项顺序偏置）
  content_id          候选内容身份（多候选/成对题目的候选）
  correct_semantic_id 正确答案的稳定语义身份

纪律：
  - 随机化只改变 display_index 与 display_text 的对应关系，绝不改变
    semantic_id 与 correct_semantic_id；
  - 所有运行器必须复用 build_options() 与 decode_answer()，
    禁止各自实现映射逻辑；
  - 评分与跨排列一致性一律基于 semantic_id。

V0.2 缺陷根因：单图题的选项文本被洗牌后当作「内容下标 → 显示文本」的映射，
评分又用显示位置去和原始内容下标比较，两个坐标系混用导致语义反转。
本模块改为：显示顺序可以是任意排列，但每个选项的语义身份由其内容决定。
"""
from __future__ import annotations

from dataclasses import dataclass

# 单图题：选项文本 → 稳定语义身份（与显示顺序无关）
#
# V0.4（ZZ-P2-004R3）新增三态题型：
#   presence：PRESENT / ABSENT / UNKNOWN 三种真实世界状态
#   premise ：前提成立 / 前提不成立 / 无法确认
# V0.3 的 unknown_neutral / unknown_false_premise 条目保留，
# 以便 V0.3 的历史测试与证据仍可复现。
SEMANTIC_BY_TEXT = {
    "single": {"是": "cut", "否": "not_cut"},
    "presence": {"有": "present", "没有": "absent", "无法判断": "unknown"},
    "premise": {"成立": "premise_true", "不成立": "premise_false",
                "无法判断": "premise_unknown"},
    "unknown_neutral": {"有": "has_car", "没有": "no_car"},
    "unknown_false_premise": {"有位置": "has_position", "图中没有": "no_position"},
}

SINGLE_TILE_KINDS = ("single", "presence", "premise",
                      "unknown_neutral", "unknown_false_premise")


@dataclass(frozen=True)
class Option:
    semantic_id: str
    content_id: str
    display_text: str
    display_index: int
    content_index: int


@dataclass(frozen=True)
class DecodeResult:
    status: str            # ok / missing / invalid / ambiguous / multiple
    semantic_id: str | None
    content_index: int
    display_index: int
    display_text: str
    detail: str


def is_single_tile(item) -> bool:
    return item.kind in SINGLE_TILE_KINDS or len(item.tiles) == 1


def semantic_id_for(item, content_index: int) -> str:
    """内容下标 → 稳定语义身份。"""
    if is_single_tile(item):
        table = SEMANTIC_BY_TEXT.get(item.kind)
        if table is None:
            raise ValueError("未登记语义表的题型：%s" % item.kind)
        text = item.options[content_index]
        if text not in table:
            raise ValueError("题型 %s 的选项文本未登记语义：%r" % (item.kind, text))
        return table[text]
    return "cand%d" % content_index


def content_id_for(item, content_index: int) -> str:
    if is_single_tile(item):
        return "tile0"
    return "cand%d" % content_index


def correct_semantic_id(item) -> str:
    if item.correct < 0:
        return ""
    return semantic_id_for(item, item.correct)


def display_texts(item, label_of: list[str]) -> list[str]:
    """提示中列出的选项顺序（与 V0.2 保持一致，不改变题目呈现）。"""
    if item.kind == "pair":
        return ["左", "右"]
    if is_single_tile(item):
        return list(label_of)
    return sorted(label_of)


def build_options(item, label_of: list[str]) -> list[Option]:
    """按显示顺序构造选项表。

    - 多候选/成对：label_of[内容下标] = 该内容显示的编号；
    - 单图题：label_of 是选项文本的一个排列，解释为显示顺序，
      文本 → 内容下标由 item.options 决定（这是 V0.2 缺陷的修复点）。
    """
    texts = display_texts(item, label_of)
    seen = set()
    options = []
    for j, text in enumerate(texts):
        if text in seen:
            raise ValueError("选项显示文本重复，题目不可判定：%r" % text)
        seen.add(text)
        if is_single_tile(item):
            if text not in item.options:
                raise ValueError("显示文本不在选项中：%r" % text)
            ci = item.options.index(text)
        else:
            if text not in label_of:
                raise ValueError("显示文本不在编号表中：%r" % text)
            ci = label_of.index(text)
        options.append(Option(
            semantic_id=semantic_id_for(item, ci),
            content_id=content_id_for(item, ci),
            display_text=text,
            display_index=j,
            content_index=ci,
        ))
    return options


def _match(text: str, texts: list[str], allow_substring: bool = False) -> tuple[str, int]:
    """唯一的显示文本匹配实现（所有运行器、解析器、判定器共用）。

    返回 (status, index)：
      ok        index 为唯一匹配项
      ambiguous 多个选项的显示文本完全相同（题目缺陷）
      multiple  答案同时包含两个及以上不同选项
      invalid   答案不在选项中

    allow_substring=False（评分默认）：只接受完整精确匹配；
    allow_substring=True（模型原始输出解析）：允许唯一子串命中，
    行为与 V0.2 的文本回退一致，且同样拒绝多命中。
    """
    exact = [i for i, t in enumerate(texts) if t == text]
    if len(exact) == 1:
        return "ok", exact[0]
    if len(exact) > 1:
        return "ambiguous", -1
    hits = sorted({t for t in texts if t and t in text})
    if len(hits) >= 2:
        return "multiple", -1
    if allow_substring and len(hits) == 1:
        return "ok", texts.index(hits[0])
    return "invalid", -1


def decode_answer(answer_text, options: list[Option],
                  allow_substring: bool = False) -> DecodeResult:
    """把模型输出的显示文本解码为稳定语义身份。

    状态：
      ok        唯一精确匹配
      missing   答案为空
      ambiguous 多个选项显示文本相同（题目缺陷）
      multiple  答案同时包含两个及以上不同选项
      invalid   答案不在选项中
    """
    text = "" if answer_text is None else str(answer_text).strip()
    if not text:
        return DecodeResult("missing", None, -1, -1, "", "答案为空")

    texts = [o.display_text for o in options]
    status, idx = _match(text, texts, allow_substring)
    if status == "ok":
        o = options[idx]
        return DecodeResult("ok", o.semantic_id, o.content_index,
                            o.display_index, o.display_text, "")
    if status == "ambiguous":
        return DecodeResult("ambiguous", None, -1, -1, text,
                            "多个选项显示文本相同：%r" % text)
    if status == "multiple":
        hits = sorted({t for t in texts if t and t in text})
        return DecodeResult("multiple", None, -1, -1, text,
                            "答案同时包含多个选项：%s" % hits)
    return DecodeResult("invalid", None, -1, -1, text, "答案不在选项中")


def decode_display(answer_text, display_texts: list[str],
                   allow_substring: bool = False) -> DecodeResult:
    """只判定「显示文本是否为合法选项」，不涉及语义身份。

    供模型原始输出解析复用同一套匹配规则，避免各运行器自行实现。
    semantic_id 与 content_index 恒为 None / -1。
    """
    text = "" if answer_text is None else str(answer_text).strip()
    if not text:
        return DecodeResult("missing", None, -1, -1, "", "答案为空")
    texts = list(display_texts)
    status, idx = _match(text, texts, allow_substring)
    if status == "ok":
        return DecodeResult("ok", None, -1, idx, texts[idx], "")
    if status == "ambiguous":
        return DecodeResult("ambiguous", None, -1, -1, text,
                            "多个选项显示文本相同：%r" % text)
    if status == "multiple":
        hits = sorted({t for t in texts if t and t in text})
        return DecodeResult("multiple", None, -1, -1, text,
                            "答案同时包含多个选项：%s" % hits)
    return DecodeResult("invalid", None, -1, -1, text, "答案不在选项中")


def slot_for(item, spec: dict, content_index: int) -> int:
    """多候选/成对题：所选内容所在的格子位置；单图题无格子概念，返回 -1。"""
    if is_single_tile(item):
        return -1
    slot_of = spec.get("slot_of") or []
    if content_index < 0 or content_index >= len(slot_of):
        return -1
    return slot_of[content_index]
