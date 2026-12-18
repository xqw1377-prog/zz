# ZZ-P2-005｜Git 提交记录

交付日期：2026-12-18

---

## 一、本轮提交

| 项目 | 内容 |
|---|---|
| 提交 | `521dbbe` |
| 分支 | `master` |
| 父提交 | `153817d`（ZZ-P2-004R3.1，冻结标签 `ZZ-P2-004R3.1-V0.4.1` 指向） |
| 远程 | 已推送至 `origin`（https://github.com/xqw1377-prog/zz.git），`153817d..521dbbe` |
| 变更规模 | 85 个文件，全部为新增；1598 行新增，0 行删除 |

### 提交标题

`ZZ-P2-005: V0.4.1 正式冻结、远程执行链路绑定与 Gemini 429 离线核实`

### 提交正文要点

1. 正式冻结：annotated 标签 `ZZ-P2-004R3.1-V0.4.1` → `153817d`；批准记录 `config/eval_contract_v0.4.1_approved.json`（`status = APPROVED`）；冻结原件保持 `REVIEW-PENDING` 字节不变；22 个冻结对象与 3 项证据哈希未改动。
2. 远程执行链路：新增 `src/run_eval_v041.py`，复用既有组件，未另建第二套评分器或预算控制器。
3. 离线验证：72 次模拟调用、0 解析失败；判定 `INVALID`（三条模拟拒绝原因）；`--real` 未加 `--allow-real-calls` 时拒绝执行；真实账本仍为 2 行。
4. Gemini 429：错误正文被 `MAX_ERROR_CHARS = 300` 截断，判定字段缺失；本轮未发起真实调用、未更换模型、未扩大预算。
5. 预算：硬上限 30 元不变，剩余 29.975179 元；总请求剩余 79 次，正式实验 72 次继续 HOLD。
6. 回归：`pytest tests` 87 passed；`eval_gate --selftest` 全部通过。

---

## 二、冻结完整性核对

```
git diff --name-status ZZ-P2-004R3.1-V0.4.1..HEAD
```

结果：**85 条记录全部为 `A`（新增），无任何 `M`（修改）或 `D`（删除）**。

即：本轮未修改任何 V0.4.1 冻结对象，未修改 `config/eval_contract_v0.4.1.json` 原件，未修改 `work/budget/ledger.jsonl`、`config/budget_authorization.json`、`config/model_prices.json`，未覆盖 `work/eval_runs/v04` 等历史冻结证据。

---

## 三、本轮新增文件

| 路径 | 说明 |
|---|---|
| `src/make_approval_v04_1.py` | 生成 V0.4.1 批准记录 |
| `src/run_eval_v041.py` | V0.4.1 远程执行链路绑定 |
| `config/eval_contract_v0.4.1_approved.json` | 批准记录（`status = APPROVED`） |
| `work/eval_runs/v041_sim/` | 离线模拟产物（7 个数据文件 + 72 张渲染图） |
| `docs/ZZ-P2-005_V0.4.1正式冻结与远程链路离线验证.md` | 冻结记录与离线验证结果 |
| `docs/ZZ-P2-005_Gemini429根因与解决路径.md` | 429 根因分析与 OWNER-VERIFICATION-REQUIRED 清单 |
| `docs/ZZ-P2-005_预算纪律与正式实验启动条件.md` | 预算、请求次数与启动条件 |
| `docs/ZZ-P2-005_Git提交记录.md` | 本文件 |

---

## 四、标签

| 标签 | 指向 | 类型 | 远程状态 |
|---|---|---|---|
| `ZZ-P2-004R3.1-V0.4.1` | `153817d` | annotated（标签对象 `af90b0f`） | 已推送 |

标签消息登记：批准来源（Star / ChatGPT 独立 Linux 环境验收）、批准时间（2026-12-18）、审查范围与未覆盖项（独立环境缺 pytest，未复跑 87 项）。

---

## 五、相关历史提交（ZZ-P2-004R3.1，本轮未改动）

| 提交 | 内容 |
|---|---|
| `430e928` | 跨环境一致性收口 V0.4.1（状态 REVIEW-PENDING） |
| `c6eb0bc` | 忽略全新检出验证用的临时克隆目录 |
| `153817d` | 补充缺陷修复、跨环境验证、完整哈希清单与回归结果文档 |

---

## 六、未纳入版本控制的内容

| 路径 | 说明 |
|---|---|
| `work/verify_fresh_checkout_crlf/`、`work/verify_fresh_checkout_lf/` | R3.1 全新检出验证用的临时克隆，已被 `.gitignore` 忽略；受安全策略限制无法删除，仍在磁盘上 |
| `work/explore_m4/` | 与本工单无关的既有未跟踪目录，本轮未触碰 |
