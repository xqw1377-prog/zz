"""ZZ-P2-004：按冻结合同估算一次完整 72 调用实验的费用（离线计算，不发起网络调用）。

图片 token 规则（来源：https://ai.google.dev/gemini-api/docs/image-understanding ，2026-12-17 核验）：
  - 两边都 <= 384 像素时为 258 token；
  - 更大的图按 768x768 切片，每片 258 token。
该规则只读到上述两句，后续细节未逐字核验，因此本估算标记为「估算」，
正式实验必须以实际返回的 usage 为准。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))
from budget_guard import BudgetGuard  # noqa: E402

TILE_W, TILE_H, LABEL_H, COLS = 288, 192, 28, 3
TOKENS_PER_TILE = 258
TEXT_TOKENS_PER_CALL = 100      # 提示文本保守估计
MAX_OUTPUT_TOKENS = 200         # 与 src/model_adapters.py 默认一致


def sheet_size(kind):
    if kind == "multi":
        return COLS * TILE_W, 2 * (TILE_H + LABEL_H)
    if kind == "pair":
        return 2 * TILE_W, (TILE_H + LABEL_H)
    return TILE_W, (TILE_H + LABEL_H)


def image_tokens(w, h):
    if w <= 384 and h <= 384:
        return TOKENS_PER_TILE
    tiles = -(-w // 768) * -(-h // 768)
    return tiles * TOKENS_PER_TILE


def main():
    cfg = json.loads((ROOT / "config" / "eval_contract_frozen.json").read_text(encoding="utf-8-sig"))
    q = cfg["questions"]
    n_scene, variants = q["n_scene"], q["variants"]
    per_scene = {"multi": 2, "pair": 1, "single": 3}   # 每场景 6 题：2 多选 + 1 成对 + 1 单图 + 2 未知
    img_tokens = 0
    for kind, count in per_scene.items():
        w, h = sheet_size(kind)
        img_tokens += count * image_tokens(w, h)
    img_tokens *= n_scene * variants
    n_calls = n_scene * 6 * variants
    in_tokens = img_tokens + TEXT_TOKENS_PER_CALL * n_calls
    out_tokens = MAX_OUTPUT_TOKENS * n_calls
    guard = BudgetGuard(authorized=False)
    rows = []
    for model in guard.prices:
        try:
            cny = guard.estimate(model, n_images=0, prompt_tokens=in_tokens,
                                 max_output_tokens=out_tokens)
        except Exception as exc:  # noqa: BLE001
            rows.append({"model": model, "error": str(exc)})
            continue
        rows.append({"model": model, "cost_cny": cny})
    print(json.dumps({
        "n_calls": n_calls,
        "image_tokens_total": img_tokens,
        "input_tokens_total": in_tokens,
        "output_tokens_total": out_tokens,
        "estimates": rows,
        "caveat": "估算：图片 token 规则只核验到前两句；Gemini 4 系列的输出价包含 thinking tokens，"
                  "实际费用可能高于本估算，必须以实际 usage 为准。",
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
