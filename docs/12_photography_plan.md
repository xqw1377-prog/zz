# PhotographyPlan V0.1 数据合同（任务 C）

- JSON Schema：`schema/photography_plan_v0.1.schema.json`
- 校验器：`src/validate_plan.py`
- 校验规则：JSON Schema + 15 条语义规则

## 1. 字段总览

| 字段 | 含义 | 硬约束 |
|---|---|---|
| `intent` | 摄影意图、人物与景观关系、风格、为什么这样拍 | 意图缺失时写入 unknowns |
| `subject` | 真实景观主体及其证据区域 | 声明 visible 必须给出归一化框 |
| `framing` | 画幅、构图说明、候选裁切框、被选候选、自提案 | 被选候选必须存在于候选框 |
| `lens` | 焦距与拍摄距离及其依据 | 依据为 unknown 时数值必须为 null |
| `person` | 人物站位、姿态、可执行动作 | present=false 时必须为空 |
| `light` | 光线方向、时段、质量、置信度、依据 | 方向 unknown 必须写入 unknowns |
| `execution` | 执行动作、器材、机位采集状态 | 机位未采集时不得声明可达 |
| `evidence` | 事实依据 | 至少一条；无法核验时 basis=unverified |
| `unknowns` | 未知信息 | 假设类判断必须在此登记 |
| `confidence` | 置信度 | 0–1 |
| `constraints` | 真实性与可执行性约束 | 三项真实性约束必须为 true |
| `knowledge_refs` | 引用的知识条目 | 必须存在于知识库 |
| `human_eval_status` | 人工评价状态 | 固定为 HUMAN-EVAL-PENDING |

## 2. 真实性硬约束

- `no_person_tampering`、`no_landscape_tampering`、`no_unobserved_space` 三个字段在 Schema 中为 `const: true`。
- 校验器 R12 拒绝任何包含修图、合成、生成人物、抠图等措辞的执行动作。
- 校验器 R8 拒绝“机位未采集却声明可达”的方案。
- 校验器 R6/R7 拒绝“来源未知却给出数值”的焦距与距离。

## 3. 模型输出与方案的衔接

模型只输出一个紧凑 JSON（约 16 个字段），由 `src/run_p2_experiment.py` 的 `assemble_plan` 组装为完整方案。
组装遵循三条原则：

1. 只搬运模型给出的内容，不生成任何模型没有给出的判断。
2. 模型缺失的字段一律写入 `unknowns`，并在 `assembly_log.jsonl` 中记录告警。
3. 机位状态固定为 `not_captured`，可执行性固定为 `unverified`，因为本轮没有任何实地采集。

## 4. 已知设计取舍

- `subject_relation` 增加 `unknown` 取值：模型无法判断人物与景观关系时，不得由组装器替它决定。
- `evidence.basis` 增加 `unverified`：模型给出但无法核验的陈述必须显式标记。
- `execution.actions` 允许为空，但校验器 R15 会将其记为错误，用于暴露“方案没有可执行动作”的情况。
