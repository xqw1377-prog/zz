# PhotographyPlan V0.2 最小校验原型（ZZ-P2-004 任务 D）

实现：`src/validate_plan_v02.py`（自检全部通过）。

**Schema 通过不等于事实通过。** `valid=True` 只表示未发现本原型覆盖的违规，不代表方案真实可行。

## 1. 来源分级

沿用 `docs/20_truthfulness_architecture.md` 的五类：`device_observed`、`independent_detection`、`model_inference`、`user_confirmed`、`unknown`。

## 2. 规则

| 代码 | 规则 |
| --- | --- |
| `V-PROVENANCE-ENUM` | 来源必须属于五类之一 |
| `V-MISSING-EVIDENCE` | `device_observed` / `user_confirmed` 必须带证据 |
| `V-FORGED-SOURCE` | 证据文本指向模型输出，或姿态指令冒充摄影师 |
| `V-ABSOLUTE-TRUTH` | 不得把 EXIF、检测或用户确认标记为绝对真值 |
| `V-FICTIONAL-SUBJECT` | 主体存在性不得仅来自模型推断；未知时不得断言存在 |
| `V-DETECTOR-ABSENCE` | 检测器未检出人物只能标记待核实，不能证明不存在 |
| `V-CONFIDENCE-AS-EVIDENCE` | 模型推断缺证据时不得用高置信度充当依据 |
| `V-UNREGISTERED-UNKNOWN` | 关键字段缺失必须显式登记为 unknown |
| `V-UNCONFIRMED-POSITION` | 未确认机位或站位不得进入 `confirmed` / `auto` |
| `V-UNAUTHORIZED-IMAGING` | 不得生成、合成或修改人物与景观 |

## 3. 反例测试

自检内置 9 类反例，全部命中：虚构主体、虚构机位进入执行、伪造来源、缺失证据、越权成像、检测器未检出即断言不存在、置信度替代证据、EXIF 当绝对真值、关键字段缺失未登记。

合规样例（全部来源明确、未知显式登记、状态 `proposed`）返回 `valid=true` 且 `executable=false`——因为机位与站位仍是模型推断，按规则不得执行。

```powershell
.\.venv\Scripts\python.exe src\validate_plan_v02.py --selftest
.\.venv\Scripts\python.exe src\validate_plan_v02.py --plan <plan.json>
```

## 4. 边界

- 本原型只覆盖来源纪律与执行状态，不判断摄影质量；
- 未实现对真实照片的像素级篡改检测；
- 未与检测器联动；检测器结果仅作对照，不等同人工真值。
