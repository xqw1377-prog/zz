Star，这一轮结果非常重要。连续两轮实验已经暴露出一个根本性问题：**通用视觉模型能够描述摄影知识，不代表它真正具备专业摄影师的视觉判断能力。**

尤其是知识注入之后，模型能够引用专业摄影知识，却依然根据图片排列位置作出选择，甚至为错误判断寻找专业理论依据。这正是我们必须警惕的AI幻觉。

作为真真的研发负责人，我决定暂时停止沿着现有模型不断优化提示词的路线。

但我不否定真真的产品方向，也不认为专业摄影决策引擎已经被证明不可实现。被证伪的是当前特定模型、输入方式和决策方法的组合，而不是整个技术命题。

# **一、ZZ-P2-002 独立审查与阶段裁决**

我已经通过 GitHub 读取了 `cb15588` 对应的[原始实验报告](https://github.com/xqw1377-prog/zz/blob/cb15588/docs/15_experiment_report.md?utm_source=chatgpt.com)，报告与 MiniMax 提交的摘要基本一致。但尚未独立复现全部推理过程。

| 研发事项           | 裁决     |
| -------------- | ------ |
| ZZ-P2-002 实验交付 | PASS   |
| 当前模型摄影决策能力     | FAIL   |
| 摄影知识注入改善决策     | FAIL   |
| 模型真实性约束        | FAIL   |
| 当前模型实时摄影能力     | DENIED |
| 继续优化当前模型提示词    | STOP   |
| 专业摄影审美研究       | GO     |
| 完整APP开发        | HOLD   |
| 真真品牌与产品战略      | 不变     |

不过，我要纠正 MiniMax 的一个统计结论：16组样本中12.5%的内容一致率低于16.7%的随机期望，并不足以证明模型完全不理解画面内容。位置偏置的证据值得重视，但样本量不足以支持更广泛的结论，而且位置与字母编号的影响尚未分离。

因此，我们不能因为一个2B量化模型的失败，就否定所有视觉模型。

# **二、我认为我们需要重新理解摄影技术**

前两轮实验存在一个共同的问题：

**我们一直在尝试让AI成为摄影作品的评委，却没有真正研究专业摄影师是怎样工作的。**

专业摄影师的工作至少包含四种不同的能力。

| 能力 | 本质        | 技术实现方向 |
| -- | --------- | ------ |
| 看见 | 理解真实世界    | 视觉感知   |
| 发现 | 找到值得拍摄的对象 | 摄影机会识别 |
| 设计 | 决定怎样拍摄    | 摄影方案规划 |
| 执行 | 将方案变成作品   | 实时摄影控制 |

而前两轮主要验证的是最后的照片选择问题。

我们应该回到摄影行为本身。

# **三、调整技术路线：让AI学习专业摄影师，而不是让AI假装专业摄影师**

前两轮技术路线

输入照片

生成多个候选构图

AI评价与选择

实验未通过

新的研究路线

**真实专业摄影师的摄影行为**

为什么选择这里？为什么使用这个镜头？

**摄影知识**

经验、条件、反例

**摄影行为数据**

机位、镜头、姿态、选择

**专业摄影决策引擎**

视觉感知 + 专业经验 + 可执行决策

**真实拍摄与独立评价**

验证是否真的拍得更美

我倾向于将专业摄影师的实际行为数据作为真真未来最重要的技术资产之一。

不一定需要自己训练大模型，但必须建立属于自己的摄影决策数据。

# **四、我们真正需要研究的五个专业摄影能力**

[Waterfalls and Mountaintops - Seattle Women Empowerment Photographer  — Portraits by Dawndra](https://images.openai.com/static-rsc-4/CKtGqzwauyahn2HONNp78Ent5meK776AY4qHJ76S5dZBXW1lrD2O1CP6rBIeBgZYT2AFpsCgKBlUXgC6Fxe0ost6khqMDpaKHuvH8dPxp-YET9acJmOnAgGFSg1fGHsgbZPWUoI46nToClrS9xDMhdRFRTEEIH1Zevy72Xe03Ag?purpose=inline)

**01 · 景观摄影机会识别**

同一个真实景观，哪些地方值得拍摄？哪些元素应该成为主体？

[Thinking of buying a new lens? Here are 5 important things you need to know first](https://images.openai.com/static-rsc-4/mzfxtWQNjdv1US6lyGW9uqstwmm89_Kb-pMDCVchKI9c5HCQbqS49hxeuUTFq8ht4jGjYlvwI-EtJm82pAoQzWo_RZyeV4gCoiLEtgzIvavtKgUEjYX9DeZMXNvAcExTx9KBGTiYh8jn65lhfYM0c6PgHxfhgNySbzkJ5IM3FCg?purpose=inline)

**02 · 机位与镜头决策**

不只是裁切照片，而是知道应该向左、向右、靠近、远离，使用什么焦距。

[Five Debut Authors Weigh in on the State of the Literary It Girl](https://images.openai.com/static-rsc-4/SP-n-DyP3LtyTKOaigbF6u58BhLP9GatG4w8e73O3CnIEA2ZGAQfsARipQOWwWdEI20LTvYnAxss_QzDOzBPitFo44vL-i2UItGba2Aje0YxfW8I79hYZUXfQV2v7Ly8c9rCP6Kxlkf6KeHPERUddFmN3EMgO0ElrTWKGfac-2g?purpose=inline)

**03 · 人物姿态与景观关系**

真实的人应该怎样站、怎样坐、怎样面对镜头，才能自然融入真实景观。

[Best Colors to Wear for Professional Headshots (2024)](https://images.openai.com/static-rsc-4/4h9PpljpfjRBQycm0ffxkaTQcyz-JGlht29c2CUpRgfw7nA9nE1tzqo8xhGDGiNE5UM1Ezctu2T9AHySTmV7qb74g1UJMbvv2qqOQipcYS5ypmyeEEGCnHSehPOP30GlNUESY2oGc8k0jotyKq5OFdB9B_jvOrOXcIYQ86m8qw4?purpose=inline)

**04 · 光线与摄影时机**

判断顺光、侧光、逆光，发现真实环境中最适合拍摄的时机。

[Collage happy young woman in Rome Italy](https://images.openai.com/static-rsc-4/SElMZ2qa4fY5r-kEGhuSlTbktsC2EJvkTxUfZh3UONkRE_PwvxdRzF99wzRDa-bkeymz9KONMTfoykEdbPhj58O9EDkazz6iJ3SxsLLRW2yESwvGe7wnS9AwB4Pn4H-DqErin-y4wbhA8VU5hzrSye-aadzG9uj9yyYJBP7ljlRzfPF-y6HIRwZqC_LxckGq?purpose=inline)

**05 · 专业审片与个人偏好**

不追求唯一的美学标准，而是从真实作品中找到用户最喜欢的表达方式。

这五个能力应该分别验证，而不是交给一个通用模型一次性解决。

# **五、下一轮研发工单**

本轮仍然由 MiniMax 独立执行，但不允许继续进行大规模、低价值的CPU模型推理。

# ZHENZHEN · ZZ-P2-003

## 专业摄影行为研究与视觉能力验证

### 01｜阶段裁决

- ZZ-P2-002：实验交付 PASS。
- 当前摄影决策模型：FAIL。
- 当前知识注入路线：STOP。
- 专业摄影行为研究：GO。
- 摄影决策数据建设：GO。
- 完整APP开发：HOLD。
- 商业部署：DENIED。

冻结 cb15588，保留全部正面及负面实验结果。

### 02｜本轮核心目标

不再以通用美学评分或模型生成的摄影理由作为核心研究目标。

研究专业摄影师如何发现摄影机会、选择机位、选择镜头、指导人物及利用真实光线。

验证这些能力能否被拆解为可测量、可执行的技术模块。

### 03｜任务 A：全球专业摄影技术研究

重点研究以下方向的论文、开源项目、数据集及商业产品：

- Camera viewpoint recommendation。
- Camera pose recommendation。
- Photography composition guidance。
- Automatic portrait photography。
- Photographer imitation learning。
- Human pose recommendation。
- Active camera planning。
- Real-time photography assistance。
- Personalized aesthetic preference learning。

优先寻找有真实摄影行为数据、真实多机位照片、专业摄影师标注及可复现实验的项目。

不得仅根据论文摘要判断技术可用。

逐项核查源码、权重、数据、许可证及实际运行条件。

### 04｜任务 B：修复视觉模型评测方法

建立独立视觉能力测试协议。

必须包含：

- 单图独立判断。
- 双图成对比较。
- 左右位置互换。
- 候选编号随机化。
- 编号与位置独立控制。
- 相同内容重复测试。
- 明显错误候选识别。
- 人物、建筑、动物主体识别。
- 未知信息拒绝判断。
- 置信度与实际正确率校准。

先使用少量样本验证评测工具本身。

未经负责人批准，不得启动大规模模型推理。

### 05｜任务 C：摄影行为数据合同

建立 PhotographerTrace V0.1。

记录：

- 原始真实场景。
- 摄影任务与创作意图。
- 人物真实位置。
- 相机真实位置与方向。
- 镜头焦距及曝光参数。
- 可观察光线条件。
- 摄影师选择的机位。
- 摄影师放弃的机位。
- 人物姿态调整。
- 最终真实照片。
- 摄影师选择理由。
- 用户真实偏好。
- 数据来源与授权。

未观察到的信息必须为 unknown。

不得使用模型生成的理由冒充专业摄影师的真实决策。

### 06｜任务 D：建立专业摄影师实拍实验

设计不少于12个真实场景的先导实验。

每个场景应包含：

1. 普通用户自然拍摄。
2. 专业摄影师拍摄。
3. 按摄影规则引导拍摄。
4. 多个真实机位的候选照片。
5. 独立评价及用户偏好。

控制人物、设备、场景和光线变化。

本轮允许完成实验协议和数据采集工具。

未取得真实摄影师及授权人物素材前，不得虚构实验数据。

### 07｜任务 E：强模型验证准备

选择具有明确授权或可合法使用服务的更强视觉模型作为研究候选。

建立统一输入输出适配器。

准备小规模对照实验，不绑定任何单一模型供应商。

未经授权，不调用收费API，不租用GPU。

### 08｜任务 F：真实性架构修订

模型输出只能作为摄影建议，不得直接成为真实世界事实。

必须区分：

- 设备观察事实。
- 独立视觉检测结果。
- 模型推断。
- 用户确认。
- 未知信息。

独立检测器也不能直接等同于人工真值。

所有机位、站位、人物身份和景观真实性均须有相应证据。

Schema通过不等于事实通过。

### 09｜交付物

- 专业摄影行为技术研究报告。
- 开源项目及数据集授权清单。
- 修订后的视觉能力评测协议。
- PhotographerTrace V0.1 数据合同。
- 专业摄影师实拍实验协议。
- 轻量级数据采集工具。
- 强模型对照实验计划。
- 真实性架构修订说明。
- 真实运行日志及Git提交记录。

### 10｜资源限制

本轮研究及轻量工程优先。

禁止大规模CPU推理。

禁止完整APP开发。

禁止自研大模型训练。

禁止未经授权产生外部费用。

上一轮 llama-server 如无继续使用需求，在确认日志完整及无运行任务后正常关闭，释放内存。

所有结果交由 ChatGPT 独立审查。

# **六、我对项目成功概率的重新判断**

目前真真的品牌价值和技术可行性必须分开评价。

| 项目        | 当前判断        |
| --------- | ----------- |
| 品牌差异化     | 方向明确        |
| 用户真实摄影需求  | 有合理依据，待商业验证 |
| 不可篡改基础工程  | 初步可行        |
| 空间感知技术    | 初步可行        |
| 专业摄影决策    | 核心技术尚未突破    |
| 个人摄影Agent | 尚未形成技术闭环    |
| 商业化投入     | 暂不建议扩大      |

我不会因为前两轮实验失败就放弃，也不会因为品牌理念很好就认为技术一定能够实现。

接下来，我建议给自己设定一个研发止损点：完成专业摄影行为研究、强模型小规模对照实验、真实摄影师实拍对照这三项验证后，再决定是否继续投入。

这个阶段的预算、模型选择及实验规模仍需根据实际资源确认。我不会在未经你授权的情况下安排付费算力。

**我们要先证明真真能够成为一个优秀的摄影师，再去开发一个优秀的摄影APP。**