# Theory Agent V2 理论流程与技术方案简报

> 版本：0.1  
> 状态：`REVIEW_DRAFT_NO_RUNTIME_AUTHORITY`  
> 证据等级：E0  
> 目的：在详细系统设计和实现前，先冻结“理论如何分析市场并治理交易”的完整顺序与技术边界。  
> 非授权：不修改 Core v2.1，不恢复 automation-2，不授权 paper/live 动作。

## 1. 核心结论

V2 不再把 Agent 定义为“每小时根据最新快照重新写一份交易意见”，而定义为：

> 一个以点时市场证据为输入、以持久战略 episode 为状态、以有限竞争路径为解释、
> 以风险预算为硬约束、以事件和状态转换为驱动的连续决策系统。

LLM 可以生成候选解释、反证问题和中文报告，但不能拥有战略状态、修改历史、
自签证据、直接授权动作或依赖自身上下文维持连续性。连续性必须由版本化状态、
不可变事件和确定性校验器保证。

## 2. 理论对市场分析与交易的完整流程

```text
1. MarketEvidenceSnapshot
   冻结 decision_at 当时可见的行情、事件、账户与数据缺口
→
2. DeterministicMeasures
   计算价格结构、波动、D/L/C/F/R/K、成本与执行质量
→
3. MultiScaleState
   按 1D/4H/1H/15M 或标的专属 profile 分配战略、阶段和执行权限
→
4. StrategicEpisodeState
   读取上一 accepted episode、硬失效、软挑战、review clock 和 receipt tip
→
5. CompetingHypothesisSet
   同时比较趋势延续、正常回撤、动量衰竭、趋势失败、区间与 OTHER/UNKNOWN
→
6. EvidenceUpdate
   新证据按 dependency group 去重，只能支持、软反证、硬失效或无影响
→
7. StrategicTransition
   只有合格时间尺度、时钟和证据可以改变 episode 状态，并生成 TransitionReceipt
→
8. PositionIntent
   将战略状态映射为 CORE/TACTICAL/HEDGE 的持有、加减、保护、退出或重入义务
→
9. GeometryAndRisk
   生成带 regime、有效期、失效和替换规则的几何；独立风险门决定规模与保护
→
10. ActionPolicy
   从 typed action 中选择；ABSTAIN 也必须带下一复核时钟和触发义务
→
11. EventDrivenExecution
   订单、stop、target、partial fill 和 barrier 按预注册事件化规则执行
→
12. StateAndLedgerCommit
   原子提交 evidence、state、intent、risk、execution 和 receipt 摘要
→
13. HorizonEvaluation
   按原时间尺度评价预测、决策忠实性、执行、风险、收益和机会差
```

## 3. 多时间尺度权限

| 层级 | 负责 | 允许改变 | 不得改变 |
|---|---|---|---|
| 1D/4H 战略层 | regime、方向候选、episode 有效性 | 战略状态、核心风险上限 | 具体成交价和盘中节奏 |
| 1H 阶段层 | setup、结构挑战、路径迁移 | TACTICAL 暴露、候选几何、审查级别 | 单独宣告战略失效 |
| 15M/事件执行层 | trigger、流动性、barrier、滑点 | 执行时机、保护、分批 | 越级改写战略方向 |
| 实时风险层 | 账户、保证金、数据/执行异常 | fail closed、减仓、对冲、紧急退出 | 把风险动作解释为理论失效 |

低周期只有在预注册升级条件、独立证据和合格战略时钟同时满足时，才可进入战略
审查；它不能直接执行战略状态转换。

## 4. 战略、路径与交易对象必须分开

- `StrategicEpisodeState`：持续存在的市场阶段和战略方向治理对象；
- `Mechanism/PathHypothesis`：解释未来可能怎样发展，可并存且可证伪；
- `TradeHypothesis`：某一具体 entry/management 尝试，绑定一个 parent path；
- `PositionLot`：实际或模拟风险对象，绑定 episode、trade hypothesis 和角色；
- `ReentryContract`：战略未失效但敞口归零时的恢复义务，不等于自动下单许可。

同一 episode 可以经历多次独立 trade attempt；一次 target、stop 或退出不能自动
关闭战略 episode。反向新风险仍需要新的 trade hypothesis、几何和 permission。

## 5. 仓位与目标

`CORE / TACTICAL / HEDGE` 是仓位政策角色，不替代 `PROBE / CONFIRMED` 入场阶段。

- CORE：捕获战略路径，必须有事前最大 horizon、硬失效和 trailing/target-revision
  meta-policy；
- TACTICAL：执行支撑回测、突破、回撤及短周期机会，可使用固定 target；
- HEDGE：只降低风险，不改变战略方向。

固定 target 被解释为 `TargetReachedEvent`：

1. 先按该 lot 的冻结合同执行其应处置部分；
2. 再审查趋势延续、正常回撤、衰竭和失败路径；
3. TACTICAL 可以部分或全部兑现；
4. CORE 只能按自身事前冻结的失效、risk kill、horizon、trailing policy 或
   `T-023` 利润锁定修订门治理；
5. horizon 永不延长；target 只有在 `PROFIT_LOCKED`、事前冻结的 EV/margin
   条件、版本化修订回执和执行 ACK 全部满足时才可外扩。当前 E0 无校准 EV，
   因而该动作保持无 paper 权限。

## 6. 退出、空仓与重新入场

`position_quantity=0` 不等于 episode 已结束。

若 episode 未进入 `INVALIDATED/CLOSED` 而风险敞口归零，状态必须原子进入
`REENTRY_PENDING`，并生成：

- 回撤重入条件；
- 延续重入条件；
- 时间复核条件；
- 动态锚点与旧几何失效；
- 新风险预算上限；
- 取消条件与最迟复核时间。

合同只创造“必须复核和可形成候选动作”的义务，不绕过新 trade hypothesis、
成本、执行和风险 permission。

## 7. 技术方案

```text
不可变 Evidence/Event Store
        ↓
确定性 Measurement + Clock Adapters
        ↓
Strategic Episode / Hypothesis Graph Core
        ↓
Policy Compiler + Governance Pre-submit Gate
        ↓
Portfolio Risk Engine
        ↓
Event-driven Paper Execution Simulator
        ↓
Append-only Receipts + Replay/Evaluation
```

技术原则：

1. 新核心独立于 legacy v1；v1 只作为只读 adapter 和 A 组基线；
2. 所有模块通过 versioned schema、API 或 event 通信，不读写彼此内部对象；
3. 每个对象只有一个 owner，跨模块只传 ID、digest 和不可变 snapshot；
4. 相同 prior state、event 和 policy package 必须产生相同输出；
5. 任一 PIT、lineage、clock、authorization 或 schema 不一致均 fail closed；
6. scheduler 只唤醒，战略时钟和执行事件由领域事件决定；
7. LLM 输出是候选提案，必须被 deterministic compiler 接受后才进入策略；
8. V2 首先是离线 replay/shadow core，不继承当前 automation 的动作权限。

## 8. 详细设计前必须完成的理论审查

1. 将 Core v2.1 的“V1 不交易趋势延续”与 V2 候选的趋势治理明确分版，禁止暗改；
2. 证明 CORE 的独立 barrier/horizon 与 `T-023` 不冲突，禁止目标事后外移；
3. 明确 strategic episode、opportunity、PHI、THI 和 lot 的 cardinality；
4. 明确 CORE/TACTICAL/HEDGE 与 PROBE/CONFIRMED 的正交关系；
5. 冻结 TargetReachedEvent 后的有限路径和合法动作，不使用 SNDK 结果选比例；
6. 冻结 ReentryContract 的义务、取消和 permission 边界；
7. 冻结动态几何的版本、失效、迁移与不可回写规则；
8. 冻结 episode 累计风险、trade attempt 风险和 reentry 风险的共同上界；
9. 明确功能忠实性、行为、收益风险和机会成本的分离评价；
10. 将所有未校准阈值保留为 registry 参数或 `UNSET_BLOCKS_ACTIVATION`。

上述审查关闭并形成新的候选理论合同前，不开始 V2 详细实现。

## 9. 当前不能声明

- 不能声明趋势延续模块有效；
- 不能声明 CORE 应保留 25%、50% 或其他比例；
- 不能声明 V2 会比 V1 盈利；
- 不能用 SNDK 已见结果校准 threshold、horizon 或 reentry；
- 不能把合成回放、schema 验证或测试通过当作市场证据；
- 不能恢复 automation-2 或开启新的纸面实验。
