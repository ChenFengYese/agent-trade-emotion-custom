# 当前理论入口

当前审查候选：3.3.2-complete-market-analysis-candidate.3

状态：FROZEN_THEORY_REVIEW_CANDIDATE / USER_REVIEW_REQUIRED / NON_EXECUTABLE / MARKET_NOT_EVALUATED

边界：PUBLIC_OR_LEGALLY_ADMITTED_DATA / NO_ACTIVE_EXPERIMENT / NO_ACCOUNT_OR_ORDER_AUTHORITY

## 核心原则

Agent 独占市场认知、竞争假说、最终动作、entry/stop/targets、动态仓位、注意力节奏和 Outcome 后复盘。系统只负责合法数据、PIT、工具、记忆、原文封存、安全边界、时间、纸面事实和 Outcome/Review 调度；监控 Agent、数据系统和账户系统都不得替 Agent选择市场观点。

数据不足不删除可能存在的主体或意图机制。未验证假说可以进入条件规划，但必须与事实、透明测量、潜在状态和主体证据分层；路径命中不能自动证明机构身份或意图。

当前用户解释优先：**假说本身没有系统到期时间**。文档中的 horizon、expiry 或“到期”只描述某条预测路径、订单、样本窗口或 episode 的观察边界；未按时发生是提供给 Agent 的新证据，不会自动删除假说。假说是否继续存在、削弱、暂停、替换、合并、退休或重新启用，只由 Trading Agent 决定。candidate.3 冻结正文保持原字节，不用新版本或 runtime 状态机改写这一判断权。

## 文档分类

- 市场知识、假说、动态交易/仓位/注意力语义、风险、案例和评价：本理论包。
- Goal、唤醒、多资产 Agent、数据站、纸面账户/订单/成交、日志、UI、恢复和实现：系统类 [design/CURRENT_BLUEPRINT.md](../design/CURRENT_BLUEPRINT.md)。
- 两类文档只通过五工件、完整 Agent 原文和明确事实合同连接，不复制系统架构到理论包。

入口与总合同：[versions/v3.3.2/README.md](./versions/v3.3.2/README.md)

冻结 manifest：[versions/v3.3.2/MANIFEST.json](./versions/v3.3.2/MANIFEST.json)

```text
manifest_size_bytes = 6111
theory_manifest_digest = a6487a1bcad4a06c9d0c26d82f925da1754f36c435bcc2c504907967e0efdd24
digest_scope = exact MANIFEST.json raw bytes
```

## 按问题读取

| 问题 | 唯一 owner |
|---|---|
| 用户范围、候选备份与冻结 | [00_USER_DIRECTED_EXPERIMENTAL_SCOPE.md](./versions/v3.3.2/00_USER_DIRECTED_EXPERIMENTAL_SCOPE.md) |
| 数据、K线、成交、微观、杠杆、人群、事件、情绪、技术面与标准流程 | [01_MARKET_COGNITION.md](./versions/v3.3.2/01_MARKET_COGNITION.md) |
| 动态交易、仓位、风险预算、参考执行与注意力选择 | [02_DYNAMIC_POSITION_MANAGEMENT.md](./versions/v3.3.2/02_DYNAMIC_POSITION_MANAGEMENT.md) |
| 竞争假说、主体/意图分层、路径、更新与失效 | [03_HYPOTHESIS_SYSTEM.md](./versions/v3.3.2/03_HYPOTHESIS_SYSTEM.md) |
| 五工件、跨 cycle 连续性、Agent 原文与注意力语义 | [04_EXECUTION_AND_AGENT.md](./versions/v3.3.2/04_EXECUTION_AND_AGENT.md) |
| PIT、raw、权限、风险门和数据降级 | [05_RISK_AND_BOUNDARIES.md](./versions/v3.3.2/05_RISK_AND_BOUNDARIES.md) |
| 闪迪 USDT/SNDKx 教学案例 | [08_SANDISK_USDT_TEACHING_CASE.md](./versions/v3.3.2/08_SANDISK_USDT_TEACHING_CASE.md) |
| 状态转换、双时钟、14 维评价与注意力时机 | [09_STATE_TRANSITION_AND_EVALUATION.md](./versions/v3.3.2/09_STATE_TRANSITION_AND_EVALUATION.md) |

按当前问题读取一个 owner，不默认通读全包。

## 冻结与能力边界

- V3.3.1 保持冻结前身，manifest SHA-256 仍为 f34257994438dbbcc1500d09da3f8dfe6d96adaca6bf65abb1fe6499d1148061；旧 run 不恢复、不回填、不用新语义解释。
- candidate.1 与 candidate.2 均有精确外部恢复归档；candidate.3 冻结后不原地语义修改。
- 秒级 Goal/子 Agent恢复探针只属于系统局部证据，不是理论或市场证据。
- V3.3.2 理论身份保持冻结；runtime、纸面系统和实验状态只由 [requirements/CURRENT.md](../requirements/CURRENT.md) 与 [design/CURRENT_BLUEPRINT.md](../design/CURRENT_BLUEPRINT.md) 管理，不在理论入口重复声明。
- 当前不能声明预测有效、动态仓位有效、注意力安排有效、成本后盈利、长期自主监控、paper/live 或生产可用。
