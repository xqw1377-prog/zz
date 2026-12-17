# PhotographerTrace V0.1 数据合同（任务 C）

Schema：`schema/photographer_trace_v0.1.schema.json`
校验器：`src/validate_trace.py`（`--selftest` 自检 13/13 通过）

## 1. 合同要解决的问题

前两轮实验证明：模型能生成「听起来专业」的摄影理由，但这些理由不是摄影师的真实决策。
因此本轮要把**摄影行为本身**变成可记录、可校验的数据，并且从结构上禁止模型冒充摄影师。

## 2. 记录的字段

| 工单要求 | 合同字段 |
|---|---|
| 原始真实场景 | `scene`（描述、来源、参考影像） |
| 摄影任务与创作意图 | `task.brief`、`task.creative_intent` |
| 人物真实位置 | `subjects[].real_position` |
| 相机真实位置与方向 | `camera.chosen.position`、`camera.chosen.orientation` |
| 镜头焦距及曝光参数 | `camera.lens`、`camera.exposure` |
| 可观察光线条件 | `light.observed_conditions` |
| 摄影师选择的机位 | `camera.chosen` |
| 摄影师放弃的机位 | `camera.abandoned[]` |
| 人物姿态调整 | `pose_adjustments[]` |
| 最终真实照片 | `final_photo.media` |
| 摄影师选择理由 | `photographer_reason.text` |
| 用户真实偏好 | `user_preference.text` |
| 数据来源与授权 | `scene.source`、`authorization` |

## 3. 来源五分类

每个事实性字段都是 `{value, provenance, evidence, recorded_by}` 结构，
`provenance` 取值与 `docs/20_truthfulness_architecture.md` 一致：
`device_observed` / `independent_detection` / `model_inference` / `user_confirmed` / `unknown`。

## 4. 硬性规则（校验器 T1–T15）

| 规则 | 内容 |
|---|---|
| T1 | JSON Schema 结构合法 |
| T2 | 字段为空时来源必须是 `unknown`；来源为 `unknown` 时不得有值 |
| T3 | 摄影师选择理由必须来自摄影师本人（`user_confirmed` + 记录者角色 `photographer`） |
| T4 | 真实位置与机位禁止来自 `model_inference` |
| T5 | 存在人物主体时，授权状态必须为 `authorized` 且有 `person_consent` |
| T6 | 设备来源的镜头与曝光参数必须带 `evidence` 或 `exif_reference` |
| T7 | 姿态调整指令禁止来自模型，且引用的主体必须存在 |
| T8 | 用户偏好禁止来自 `model_inference` |
| T9 | 所有来源为 `unknown` 的字段必须登记进 `unknowns` |
| T10 | 选定机位与最终照片不能同时为 `unknown`（否则记录没有可复用信息） |
| T11 | `subject_id` 唯一 |
| T12 | 放弃的机位不得与选定机位完全相同 |
| T13 | 最终照片必须有 `path` 或 `sha256` |
| T14 | 文件内 `trace_id` 唯一 |
| T15 | 只要混入 `model_inference` 字段，`notes` 必须声明其仅为建议 |

## 5. 与真实性架构的关系

- 未观察到的信息必须为 `unknown`，禁止默认值与推断填充；
- 独立检测器输出只能作为 `independent_detection`，不得升级为真值；
- 真值只能来自 `device_observed` 或 `user_confirmed`。

## 6. 本轮状态

- 合同与校验器已完成并自检通过；
- **尚未采集任何真实摄影行为数据**：未取得真实摄影师与授权人物素材前，不得虚构实验数据；
- 采集工具见任务 D 的交付物。

## 7. 校验器自检

自检使用合成夹具，**仅用于验证校验器逻辑，不是真实数据，也不会进入任何数据集**。

```powershell
.\.venv\Scripts\python.exe src\validate_trace.py --selftest
```
