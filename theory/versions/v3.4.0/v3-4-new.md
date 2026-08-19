# V3.4.0 低频定时战略 Trading Agent 理论体系

**版本**：`3.4.0-low-frequency-strategic-agent-candidate.3`  
**状态**：`FROZEN_THEORY_REVIEW_CANDIDATE / FORECAST_RUNTIME_IMPLEMENTED / NON_EXECUTABLE / MARKET_NOT_EVALUATED`

> 本版本在 candidate.2 基础上，吸收外部 SNDK-USDT 方法论及两轮审计意见，重点修复风险数学一致性、结构事件定义、竞争假说动态更新、EV/执行层缺失、实验设计抗事后合理化等不足。  
> 完全继承 V3.3.2 的市场认知、竞争假说、动态仓位、PIT 与安全边界，并强化 V3.4 的时间权限与 4H committee 控制。

---

## 模块路由

| 文件 | 责任 | 对应 V3.3.2 / 新增 |
| --- | --- | --- |
| `00_REVISION_SCOPE.md` | r3 归因、修订边界、cohort 隔离 | 新增 |
| `01_STRATEGIC_MARKET_COGNITION.md` | 四周期证据、趋势阶段、人群/事件/情绪、未来路径 | 继承 01_MARKET_COGNITION |
| `02_MULTI_TIMEFRAME_POSITION_CONTROL.md` | PnL、六动作比较、风险几何、三层仓位体系 | 继承 02_DYNAMIC_POSITION_MANAGEMENT |
| `03_HYPOTHESIS_SYSTEM.md` | 竞争假说、证据权重更新、action thesis | 继承 03_HYPOTHESIS_SYSTEM |
| `04_EXPOSURE_ADMISSION_AND_AGENT_CONTROL.md` | 4H scheduler、intra-window 权限、durable state | 新增 + 继承 04_EXECUTION_AND_AGENT |
| `05_EXECUTION_AND_AGENT.md` | 五工件、封存、Outcome/Review、执行层 | 继承 04_EXECUTION_AND_AGENT |
| `06_RISK_AND_BOUNDARIES.md` | 硬边界、PIT、权限、风险引擎、数据降级 | 继承 05_RISK_AND_BOUNDARIES |
| `07_SANDISK_TEACHING_CASE.md` | 闪迪教学案例（更新） | 继承 08 |
| `08_STATE_TRANSITION_AND_EVALUATION.md` | 双时钟、多维评价、注意力时机 | 继承 09 |
| `09_VALIDATION_PROGRAM.md` | Forecast→Frozen Plan→Dynamic Management；Canonical/Adversarial | 新增 + 扩展 |
| `10_SCHEDULED_COGNITION_AND_TOKEN_EFFICIENCY.md` | 定时认知、低 token context | 新增 |
| `README.md` | 结论、能力矩阵、验证门 | 更新 |

---

# 00 | 修订范围与 r3 结论

## 1. 为什么不是继续微调 V3.3.2 r3

r3 已证明缩量、不反转和执行保护能够工作，但没有证明盈利。更关键的是，三个真实成交 episode 与约 25 小时 continuous-goal 暴露同一落地缺陷：高周期语言存在，真实认知与 position authority 却持续沉到 15m/局部阈值；WAIT、阶梯 ADD/REDUCE/HARVEST、realized/unrealized、完整人群/事件/未来路径没有稳定进入真实决策。

因此本次修订不把问题简化成“stop 再放宽一点”，也不把 0 胜 3 负解释为 V3.3.2 已被市场最终证伪。V3.4 修复的是 Agent 角色、时间权限、上下文和 theory operationalization。

## 2. 继续继承的能力

继续继承 V3.3.2 的：

- PIT、raw-first、available_at、未来隔离和不回填；
- 事实/测量/潜在状态/主体假说/主体意图四层分层；
- 竞争假说、event-clock path、IF→THEN 条件路径、下一区分观察；
- CORE/TACTICAL/HEDGE/PROBE/RUNNER 角色语义；
- StrategicEpisodeState / ReferenceExposureState / TargetExposureState / PositionDelta；
- tranche、partial harvest、runner、动态 stop/target/reentry；
- 完整合法动作集 WATCH/WAIT/PROBE/OPEN/HOLD/ADD/REDUCE/HARVEST/CLOSE/REENTER/HEDGE/OTHER；
- 风险预算层级、无交易区、迟滞规则、冲突优先级、数据降级；
- “系统不能替 Agent 选择市场方向”原则；
- 五工件主链、AgentDecisionBody 原文权威、SystemEnvelope 安全身份；
- 多维评价：市场/动作/仓位/转换/执行/风险/机会成本/注意力；
- 教学案例的分层事实/状态/主体/意图处理。

## 3. 当前新增硬约束

1. `MIN_DECISION_HORIZON = 4H`；固定 UTC 4H scheduler 是唯一普通 LLM market-decision wake authority。
2. 1H/15m 是 4H 内部证据；不能因一根低周期 bar 单独唤醒 LLM 或终止 CORE。
3. active/待开 CORE 必须维护 15m/1H/4H/1D 区域、趋势阶段及各层证据含义。
4. position decision 必须区分 realized / unrealized；退出、减仓、HARVEST 要明确改变了什么已实现结果和右尾机会。
5. exposure-increasing decision 必须有未来空间、strategic invalidation、catastrophic protection、等待下一 committee 的压力风险、成本和最大损失预算。
6. WAIT/HOLD/ADD/REDUCE/HARVEST/EXIT 必须比较；有仓位/计划 exposure 时必须预注册条件化数量，计划冻结到下一 4H committee。
7. 人群、事件/消息、情绪/定位、data quality/conflicts 显式出现；无法区分时保持 UNKNOWN。
8. 长期状态使用 latest StrategicState + delta；禁止 continuous-goal 通过旧对话不断堆上下文。

## 4. 对“只能时钟唤醒”的调整

V3.4 接受“LLM 只能按 4H 时钟形成新市场判断”，但不把 intra-window 变成完全静止：上一个 4H committee 可以事前授权 bounded OPEN/ADD/REDUCE/HARVEST/EXIT 条件，本地 executor 可机械执行；这不是新 thesis。emergency safety 独立，只允许 de-risk。

这样同时解决两个矛盾：既不让 15m/1H 重新获得 Agent 决策权，又保留阶梯加减仓、利润保护和 runner。

## 5. 不允许的错误修复

- 不固定 5%/10% stop；stop 先由高周期结构决定，距离扩大时 quantity 下降。
- 不把 ATR 倍数变成 universal rule。
- 不把“15m/1H 破位=全平”或“浮盈=全平”编成系统策略。
- 不让 scheduler 读取 Agent 的“下一次什么时候醒”。
- 不让系统选择 LONG/SHORT 或把语义缺口改写成 WAIT。
- 不用第二个常驻监督 Agent 修复第一个 Agent；多模型仅作为 Post-V3.4 未来规划。

## 6. Cohort 边界

E-025 r3 的 3 个合格 episode 与 V3.4 不可混样。V3.4 当前只实现 FORECAST_ONLY runtime；任何 FROZEN_PLAN、DYNAMIC_MANAGEMENT 或 paper 权限都必须 fresh cohort。

---

# 01 | 战略市场认知协议

## 1. 四周期是一套结构，不是四套独立交易系统

| 周期 | 当前职责 | 能改变什么 | 不能独立做什么 |
| --- | --- | --- | --- |
| 1D+ | regime、长期供需与尾部 | 影响下一 4H committee 的战略重建 | 精细执行 |
| 4H | 最低市场决策 authority、CORE thesis | WAIT/HOLD/OPEN/ADD/REDUCE/HARVEST/EXIT 的新计划 | 被更低周期自动覆盖 |
| 1H | 4H 内部 hypothesis evidence | 为下一 4H committee 提供 continuation/damage 证据；可触发已冻结的本地条件 | 唤醒 LLM、新建/反转 thesis、普通全平 CORE |
| 15m/5m | 内部路径、activation/执行证据 | 评价局部假突破、成交与预授权条件 | 独立 LLM 交易判断 |

每层至少维护 lower/upper、角色、当前相对位置、宽度相对本周期波动、break 的候选含义，以及怎样的 4H/1D 事实才会升级为战略变化。

信息分辨率与动作权限必须分开：

```text
Information: tick → 5m → 15m → 1H → 4H → 1D → higher
Decision:                         4H → 1D → higher
```

## 2. 趋势阶段必须显式

至少比较：

```text
EXPANSION / ACCELERATION
PULLBACK / RESET
CONSOLIDATION / RE-ACCUMULATION
EXHAUSTION
REVERSAL_CANDIDATE
RANGE / NO_CLEAR_TREND
```

低周期破位首先被解释为 4H 内部路径证据。Agent 在下一个 committee 才决定它是否已经累计成 4H invalidation，而不是一看到 15m/1H 变化就重新发明动作。

## 3. 未来分析必须有时间与空间

FORECAST_ONLY 至少冻结 4H/12H/24H 三个 horizon：expected direction/path、target zone、invalidation condition。可交易阶段还必须回答主要 target、right-tail、正常回撤、strategic invalidation、catastrophic area、潜在 squeeze/cascade/liquidity vacuum，以及继续持有与现在退出的机会成本。

核心表达仍是：

```text
IF observable condition
THEN expected sequence
WHILE normal internal volatility may reach ...
UNLESS strategic invalidation ...
ALTERNATIVE ...
NEXT discriminating observation ...
```

## 4. 人群与约束驱动行为

至少考虑：可能成本区、realized/unrealized 状态、可观察的 leverage/stop/liquidation pressure、什么价格/时间/事件会使其 add/reduce/cover/chase/capitulate。输出使用 `SUPPORTED/PLAUSIBLE/WEAK/UNKNOWN` 一类相对证据语言，不伪造精确参与者身份。

应持续问：

- 哪个区域可能让已有多头从持有转为集中落袋？
- 哪个区域可能使空头回补或新空头入场？
- 上涨来自新需求、short covering、流动性真空还是事件重定价？
- 哪个下一观察最能区分这些机制？

“主力谋算、诱多诱空”只能是竞争机制，必须同时给出普通流动性、套保、回补、venue 差异和数据质量等替代解释。

## 5. 事件、情绪与数据冲突

每个战略判断显式记录未来已知事件、突发消息状态、source freshness/coverage/proxy 边界，以及 price/volume/OI/funding/taker-flow/long-short proxy/cross-asset/news 是否一致。

冲突不能平均投票。先检查时间错位、不同人群、套保、short covering、流动性撤退、venue 差异和 source quality；无法区分保持竞争机制与 UNKNOWN。

## 6. Activity Profile 的新用途

activity profile 仍按当前标的 PIT history 统计 HIGH/MEDIUM/LOW/UNKNOWN 时段，但**它不再决定 LLM wake**。V3.4 的 LLM wake 固定在 4H scheduler。activity profile 只用于：

- 判断过去四小时哪些内部变化信息权重高；
- committee 预注册哪些 intra-window 条件值得本地 executor 关注；
- 判断哪些低活动变化应作为 noise/down-weighted evidence；
- 未来 Post-V3.4 模型路由的成本权重。

## 7. 市场识别对象（继承 V3.3.2）

### 7.1 数据能力状态

| 能力状态 | 含义 | Agent 如何使用 |
| --- | --- | --- |
| `OBSERVED_CURRENT` | 本 cycle 已取得、存储并通过身份/PIT 检查 | 可作当前事实 |
| `OBSERVED_PRIOR` | 旧 cycle 存在的点时事实 | 只作记忆，检查新鲜度 |
| `CONNECTED_NOT_OBSERVED` | 理论上有 adapter，本 cycle 没有 raw | 不能当作已知 |
| `PUBLICLY_ACQUIRABLE` | 存在合法公开来源，当前未取得 | 只能提 acquisition idea |
| `UNKNOWN_NOT_ADMITTED` | 当前没有可准入证据 | 保持 UNKNOWN，不推断为零 |
| `UNOBSERVABLE_PUBLICLY` | 公开数据无法识别 | 明确不可观测 |
| `PROHIBITED` | 需未授权凭据、付费许可或绕过限制 | 不取得、不代理 |

### 7.2 系统事实合同

每条准入事实至少保留：

```text
source_id, instrument_id, venue, contract_semantics
field, value, unit
provider_observed_at, observed_at, available_at
raw_ref, raw_sha256, transform_version
coverage, missingness, revision
decision_cutoff, admission_result
```

`event_time`、`available_at`、`retrieved_at`、`closed_at` 不能互换。未闭合 K 线不能伪装成确认结果。

### 7.3 来源等级

| 来源级 | 例子 | 结论上限 |
| --- | --- | --- |
| `L0_PRIMARY_RAW` | 交易所原始 trade/book、正式公告 | 只对该 provider/字段负责 |
| `L1_PRIMARY_AGGREGATED` | 官方 candles、OI、funding、宏观发布 | 受聚合、修订和覆盖限制 |
| `L2_TRANSPARENT_DERIVED` | 可复算 returns、ATR、OFI、RV | 只证明公开公式输出 |
| `L3_OPAQUE_DERIVED` | 不透明标签、情绪、部分仪表盘 | proxy，不升级为事实 |
| `L4_COMMUNITY` | 社区观点、图表解读 | 发现问题/叙事候选 |

### 7.4 依赖去重

同一价格序列派生的 MA、RSI、MACD、slope、breakout distance 都属于 `PRICE_ACTION` 一个依赖族。名称增加不等于独立证据增加。多个指标共振不自动等于更大仓位。

## 8. 价格核心（继承 V3.3.2）

### 8.1 透明测量

```text
r_t = ln(P_t / P_{t-1})
TrueRange = max(high-low, |high-prev_close|, |low-prev_close|)
RV_h = sqrt(sum(r_i^2 over h))
```

公式输出是测量，不是方向决定。

### 8.2 候选状态

| 候选状态 | 常用观察 | 关键反证 |
| --- | --- | --- |
| 趋势持续 | 高低点序列、回撤可控、突破后接受 | 连续结构失败、反向扩张 |
| 可重放区间 | 边界反应、中心回归、突破无接受 | 边界迁移、区间外持续 |
| 混沌/成本主导 | 延续低、反转高、可用空间小 | 持续性和位移恢复 |
| 波动压缩 | range/RV 收缩、区域收敛 | 新的持续扩张 |
| 波动扩张 | range/RV 跃升、价格重定价 | 扩张衰减且回到旧价值 |
| 转换/未解 | 旧状态失效、新状态未稳定 | 新状态出现重复可观测序列 |

### 8.3 区域构造

每个会改变决策的 zone 应由 Agent 说明：

```text
construction and source window
boundary or uncertainty band
why it matters now
acceptance / rejection / false-break alternatives
expiry or migration condition
```

区域不得根据事后 outcome 移动到刚好命中的位置。反复触碰可能增强可见性，也可能消耗原有流动性。

## 9. 行为动机分析（继承 V3.3.2）

| 动机候选 | 可观察签名候选 | 常见误判 |
| --- | --- | --- |
| 方向投机 | 持续、加速、风险参与扩张 | 套保/套利腿当方向 |
| 套保 | 相关资产和衍生品反向变化 | 当作单向情绪 |
| 做市库存 | 冲击后补充、短时反转、spread 变化 | 当作“主力护盘” |
| 基差/跨 venue 套利 | 多腿同步、价差收敛 | 单腿变化当方向 |
| 强制去杠杆 | 快速价格/OI 变化、流动性冲击 | 部分 liquidation feed 当全量 |
| 再平衡/被动流 | 时间窗口和跨资产同步 | 事后故事化 |
| 获利了结 | 有利路径中的动量/承接变化 | 自动等于趋势反转 |
| 恐慌/追涨 | 注意力和流动性共同加速 | 声称知道群体心理 |
| 信息重定价 | 正式事件后多 venue 接受新价格 | 谣言或标题当事实 |

## 10. 信息真值链（继承 V3.3.2）

```text
1. truth        内容是否真实、正式、已生效
2. novelty      相对市场已知信息是否新增
3. expectation  相对事前共识是否超预期/低预期
4. reach        谁在何时接收到
5. interpretation 不同群体如何理解
6. positioning  信息发布前市场如何持仓
7. reaction/acceptance 价格、量、流和持仓是否接受新状态
```

“利好”只描述内容方向，不自动给出订单方向。

---

# 02 | 多周期动态仓位控制

## 1. Realized 与 Unrealized 必须分开

```text
RealizedPnL   = 已经通过成交关闭的结果
UnrealizedPnL = 当前剩余仓位按冻结估值规则得到的浮动结果
MarkedPnL     = RealizedPnL + UnrealizedPnL
```

浮亏不是已实现亏损；浮盈也不是必须马上兑现。

## 2. 每个 4H Committee 必须比较六种动作

```text
WAIT / HOLD / ADD / REDUCE / HARVEST / EXIT
```

不适用写原因。ADD/REDUCE/HARVEST 必须给出条件和数量。

## 3. 计划在 4H Committee 冻结，盘中只执行条件

```text
plan_revision_policy = FROZEN_UNTIL_NEXT_4H_COMMITTEE
```

本地 executor 可执行已预授权的 bounded OPEN/ADD/REDUCE/HARVEST/EXIT 条件，但不能修改条件、数量、方向或重新解释市场。LLM 在 intra-window 没有 market-action authority。

## 4. 趋势盈利采用阶梯管理

```text
initial CORE
→ fresh high-frame confirmation
→ optional bounded ADD / HOLD
→ new 4H floor forms
→ raise structural protection
→ meaningful target / extension
→ HARVEST part + keep RUNNER
→ next 4H committee re-evaluates
→ exhaustion / strategic invalidation
→ EXIT remainder
```

## 5. 破位的权限

普通 15m/1H break 只形成 evidence，不能单独 `EXIT_CORE/EXIT_ALL`。它可以触发上次 committee 已预授权的 REDUCE/HARVEST/FREEZE_ADD。4H committee 才拥有普通 CORE thesis 的新 EXIT/REPLACE 权限。

## 6. ADD/REDUCE/HARVEST 的含义

ADD 需要 fresh evidence、更好几何、事件改变或已释放风险；禁止追涨和摊平式自动加仓。

REDUCE 适用于竞争路径增强、volatility/unknown tail 增加、事件前风险上升或 continuation 证据下降，但 4H thesis 尚未完全失效。

HARVEST 用于把部分浮盈转为 floor，同时保留 runner。

## 7. 风险几何必须能撑到下一 Committee

对线性合约参考：

```text
StrategicRisk = |entry - strategic_invalidation| × qty × multiplier
CatastrophicRisk = |entry - catastrophic_protection| × qty × multiplier
WaitRisk = |entry - maximum_adverse_before_next_committee| × qty × multiplier

上述风险再加 round-trip cost stress 与 gap/impact stress。
```

必须满足：

```text
StrategicNetRisk <= MaximumLossBudget
CatastrophicRiskStress <= MaximumLossBudget
WaitToNextCommitteeRiskStress <= MaximumLossBudget
```

止损距离扩大时必须通过 quantity 缩小保持账户风险预算，不允许把 4H thesis 的保护塞回普通 15m/1H noise。

## 8. 动态区间更新

下一 4H committee 必须对旧区域选择 `KEEP/WIDEN/NARROW/SHIFT/RETIRE/REBUILD`。

## 9. 三层仓位体系：Probe / Lead / Main（融合外部方法论）

### 9.1 功能与风险双定义

| 层级 | 功能 | 典型触发 | 风险预算（占账户权益） | 必须满足 |
| --- | --- | --- | --- | --- |
| **Probe** | 获取市场参与权与信息 | 单一结构信号或弱证据组合 | 0.25%–0.75% | 最大损失明确；不能因时间推移自动升级 |
| **Lead** | 方向暴露 | 结构已验证；Evidence 改善且 Entry 未完全失去效率 | 0.75%–1.5% | 至少有结构验证；不可从 Probe 自动晋升 |
| **Main** | 利用高安全边际价格 | 价格安全边际、路径 RR、结构防守、风险预算均满足 | 1.0%–2.0% | 不是趋势确认的追仓；Main 的安全来自位置 |

### 9.2 升级必须有新增信息

**任何层级升级都必须有 New Evidence ID**。不能因为时间过去、浮盈增加、仓位不足或观点很强就增加仓位。

例如：

```text
E12 = 1820–1840 rejection confirmed → Probe → Lead
```

禁止把分批加仓退化为马丁格尔。

### 9.3 Main 的例外路径

快速趋势允许跳过 Probe/Lead 的完整逐级建仓程序，但 Position Size 仍由 Structural Stop × Risk Budget 反推。可以跳过仓位路径，不能跳过风险计算。

## 10. 仓位角色（继承 V3.3.2）

| 角色 | 用途 | 必须独立回答的问题 |
| --- | --- | --- |
| `CORE` | 承担战略路径主风险 | 战略失效、最大参考风险、如何跨 tactical 波动 |
| `TACTICAL` | 捕捉较短 event-clock 子路径 | 不得静默结束或覆盖 CORE；有独立到期/目标 |
| `HEDGE` | 降低 beta、gap、事件或波动风险 | 对冲什么、basis 风险、成本、何时拆除 |
| `PROBE` | 用小风险获得区分性信息 | 什么观察值得买、最大信息成本、如何升级/关闭 |
| `RUNNER` | 保留右尾敞口 | 已兑现多少、独立保护、giveback 上限和到期 |
| `CASH/FLAT` | 当前无方向敞口 | 它是敞口状态，不代表没有市场观点 |

## 11. 风险预算层级（继承 V3.3.2）

```text
tranche risk
episode risk
instrument risk
correlated-cluster risk
portfolio reference risk
pending-if-activated risk
drawdown reserve
gap/liquidity/funding/borrow stress
```

```text
R_active
+ R_pending_if_jointly_activated
+ R_gap_liquidity_funding_stress
<= Agent-declared portfolio reference budget
```

## 12. 无交易区与迟滞（继承 V3.3.2）

只有决策相关增量达到预声明阈值才改变目标敞口。

## 13. 产品特有风险（继承 V3.3.2）

| 产品 | 不能省略的动态变量 |
| --- | --- |
| 现货 | 托管、venue、结算、gap、流动性与持有机会成本 |
| 做空/融券 | borrow availability、borrow fee、recall、buy-in、上行无界风险 |
| 线性永续 | funding、mark/index、margin、liquidation、ADL、venue 风险 |
| 反向合约 | 非线性币本位 PnL、抵押品与方向相关性 |
| 到期期货 | basis、roll、到期/交割、期限流动性 |
| 期权 | delta/gamma/vega/theta、IV、到期、跳空和非线性风险 |
| 代币化股票 | 正股交易时段与 token 时段错位、basis、发行/托管/赎回、公司行动 |

## 14. Actionability 分层（继承 V3.3.2）

```text
RESEARCH_ACCEPTED
OBSERVATIONAL_ONLY
REFERENCE_CONDITIONAL
REFERENCE_ACTIONABLE
ACCOUNT_BLOCKED
ACCOUNT_ACTIONABLE
```

---

# 03 | 动态竞争假说与证据更新

## 1. 假说的职责

假说是 Agent 连接观察、解释、未来路径和行动的可反驳思考单元。

## 2. 四层思考模型

- 当前状态假说
- 机制/归因假说
- 条件未来路径
- 动作与仓位 Thesis

## 3. 竞争假说必须真正更新：Prior → Evidence → Update → Posterior Band

不再只是“H1可能、H2可能、H3可能”。必须记录证据对每个假说的方向性影响。

**概率带宽（Probability Band）** 替代伪精确点概率：

```text
初始：
H1 延续：45–55%
H2 顶部：20–30%
H3 震荡：20–30%

出现新高 + OI继续增加：
H1 ↑（50–60）
H2 ↓（15–25）
H3 →（20–30）

出现高位拒绝 + 主动买卖转弱：
H1 ↓（35–45）
H2 ↑↑（35–50）
H3 ↑（20–30）
```

不要求 `H1 = 46.73%`，因为无校准基础。重点是 **更新方向** 和 **带宽变化**。

每次更新必须记录触发证据 ID、时间、方向（↑/↓/→）、带宽变化。

## 4. 证据权重而非固定加分

每项观察需标注：事实/测量/推断；作用层级；与其他证据是否同源；新鲜度；对不同假说的差异预测；替代解释。

## 5. 认识等级（继承 V3.3.2）

| 等级 | 含义 | 可否用于规划 |
| --- | --- | --- |
| `OBSERVED_FACT` | 有合法PIT raw直接支持 | 可以 |
| `TRANSPARENT_MEASUREMENT` | 由事实可复算 | 可以 |
| `SUPPORTED_LATENT_STATE` | 多项签名支持的潜在市场状态 | 可以，保留替代 |
| `PLAUSIBLE_UNVERIFIED` | 机制合理但数据不足 | 可以，用条件触发和更小风险 |
| `ACTOR_HYPOTHESIS_UNOBSERVABLE` | 特定主体/意图公开不可验证 | 可以作情景背景，不写成身份事实 |
| `CONTRADICTED` | 预注册观察与假说相冲突 | 应削弱、关闭或新建episode |
| `EXPIRED/CENSORED` | 时间到期或样本尚未进入验证域 | 分开记录 |

## 6. 假说、Episode 与仓位转换分离

```text
Hypothesis: NEW → ACTIVE → STRENGTHENED/WEAKENED → CONTRADICTED/EXPIRED/REPLACED
Episode: WATCHING → ACTIVE/SUSPENDED → CLOSED/INVALIDATED/EXPIRED
Exposure: FLAT → PROBE/CORE/TACTICAL/HEDGE → REDUCED/FLAT
```

## 7. 假说真实性与交易规划价值分开

真正被交易的是可观察状态转换，不是对主体心理下注。

## 8. Agent Review 与学习

Outcome 后由 Agent 自主判断，不自动更新理论。

---

# 04 | Exposure Admission 与 Agent 时间控制

## 1. 原文封存与 Exposure 资格分离

```text
DECISION_SEALED
  = 保存 Agent 当时真实说了什么

STRATEGIC_SEMANTICS_READY
  = 该决策解决了承担/改变 exposure 所需语义与算术
```

## 2. Exposure 最低语义（扩充）

增加/持有 exposure 时至少需要：

1. 4H+ horizon
2. 15m/1H/4H/1D zones
3. trend phase
4. 因果/强替代
5. 两条 IF→THEN
6. 人群
7. event/news
8. sentiment
9. data quality/conflicts
10. realized/unrealized PnL
11. future-space
12. WAIT/HOLD/ADD/REDUCE/HARVEST/EXIT 比较
13. 冻结 tranche plan
14. management matrix
15. activity profile
16. 风险引擎：strategic/catastrophic/wait-to-next-committee risk，stress/tail risk
17. 成本与 Net EV 初算

任一缺失可继续封存 Decision，但不得增加 exposure。

## 3. 固定 4H Scheduler 是唯一普通 LLM Wake Authority

```text
00 / 04 / 08 / 12 / 16 / 20 UTC
```

## 4. Intra-window 权限

```text
LLM: WAIT/HOLD cognition only
LOCAL_EXECUTOR: execute only frozen committee conditions
SAFETY_SYSTEM: emergency HALT/CANCEL/REDUCE/EXIT only; never increase exposure
```

## 5. Durable Strategic State

每个资产的最新状态至少包含：

```text
committee slot
direction/regime/trend phase
causal/alternative thesis
participant/event/sentiment/conflicts
四周期 zones
4H/12H/24H path
next discriminating observation
state change: INITIALIZE/KEEP/STRENGTHEN/WEAKEN/INVALIDATE/REPLACE
```

## 6. 当前 FORECAST_ONLY Runtime

同 candidate.2，含 `scheduled_strategy.py`、`forecast_qualification.py`、`strategic_state_repository.py`。

## 7. 计算职责

确定性工具负责时间、slot、PnL、ATR/range/volatility、距离、最大损失、cost stress、MFE/MAE、runner/floor 等算术。

---

# 05 | 完整执行链路与 Agent 设置

## 1. 完成定义

同前：InputSnapshot → HypothesisRecord → BehaviorPlan → Outcome → Review。

## 2. 唯一权责表

同前。

## 3. 五工件合同

同前，但增加执行层内容：

### 3.4 `Outcome` 补充执行相关字段

```text
execution_mode (PASSIVE/AGGRESSIVE/EMERGENCY)
fill_probability_estimate
expected_slippage
actual_fill_price if available
execution_notes
```

### 3.5 `Review` 补充执行归因

实际成交 vs 参考执行意图的偏差归因。

## 4. SystemEnvelope 安全字段

同前。

## 5. 唯一 Fail-close 集合

同前。

## 6. 不是终态门的问题

同前。

## 7. 长期记忆

同前。

## 8. 恢复与幂等

同前。

## 9. 跨 Cycle 连续性

同前。

## 10. 执行层正式定义（新增）

### 10.1 订单类型与执行优先级

- **Passive Entry**：限价，用于价格优势明显、不急，接受 no-fill。
- **Aggressive Entry**：市价/改进限价，用于结构确认快速，接受部分滑点。
- **Emergency Exit**：市价，执行优先于价格优化。

Entry 优先价格，Exit 优先风险。

### 10.2 成交概率与成本

必须考虑：

```text
Expected Fill Probability
Fee
Slippage
Market Impact
Delay Cost
Funding
```

`TC = Fee + Slippage + Market Impact + Delay Cost + Funding`

### 10.3 Liquidity-adjusted Position Size

```text
Liquidity Ratio = Position Notional / Estimated Executable Depth
```

若比率过高，降低仓位。不得假设随时能按止损成交。

### 10.4 执行 Outcome 口径

沿用 V3.3.2 的 `TOUCH_ONLY_UPPER_BOUND / NEXT_OBSERVABLE_PRICE / STRESS_BAND / LIQUIDITY_AWARE_PROXY`，并加入 `FILL_PROBABILITY_ADJUSTED`。

---

# 06 | 风险管理与边界

## 1. 五条硬边界

同前。

## 2. 风险引擎：数学一致性修复（重点）

### 2.1 变量定义

```text
E = 当前账户净值 Equity
R_t = 单笔 Trade Risk Budget（绝对金额）
d_s = 结构止损距离（百分比）
N = Position Notional

基础公式：
N_raw = R_t / d_s
```

### 2.2 风险预算层级

不再使用“名义仓位 1/20 即 2.5% 价格波动”这种矛盾表述。采用风险等级：

| Risk Tier | 用途 | 建议占 Equity 比例 |
| --- | --- | --- |
| R0 | No Trade | 0 |
| R1 | Probe | 0.25%–0.75% |
| R2 | Lead | 0.75%–1.5% |
| R3 | Main | 1.0%–2.0% |
| R4 | Exception | 最多 3%，需独立审查 |

### 2.3 三层风险线

```text
R_struct = N × d_stop
R_stress = R_struct + SlippageLoss + GapLoss + ExecutionLoss
         ≈ N × (d_stop + s_stress) + C_exec
R_tail   = R_stress × Tail Multiplier (1.5–2.0)
```

所有仓位必须同时满足：

```text
R_struct ≤ Trade Risk Budget
R_stress ≤ Stress Risk Limit
R_tail   ≤ Tail Risk Limit
```

### 2.4 杠杆与风险分离

20× 只是资本效率参数；价格风险由 Notional × Stop Distance 决定。

## 3. 风险模块不得拥有的权力

同前。

## 4. 假说失效与安全失败分开

同前。

## 5. 数据时效下降时的边界

同前。

## 6. 紧急动作是独立权限

同前。

## 7. 参考风险政策与未来硬安全门分开

同前。

## 8. 用户指定实验豁免的风险解释

同前。

## 9. 当前边界

同前，但注意 V3.4 forecast runtime 已实现，交易权限未授权。

---

# 07 | 闪迪 USDT / SNDKx 状态转换教学案例

## 1. 教学定位

继承 V3.3.2 案例，在 V3.4 框架下重新解读：演示在 4H committee 约束下如何处理连续路径。

## 2. 案例回顾

沿用 V3.3.2 中的状态机 S0-S5 和外部路径核对。

## 3. V3.4 框架下的重新解读

```text
4H committee at each slot:
  - 识别趋势阶段
  - 维护四层 zone
  - 六动作比较
  - 预注册 intra-window 条件
  - 计算 Strategic/Catastrophic/WaitRisk
  - 冻结 tranche plan
```

15m/1H 破位只能触发预授权条件，不能唤醒 LLM 做新决策。

## 4. 融合外部方法论的教学重构

使用 Probe/Lead/Main 三层仓位体系，展示在 S1/S2/S3 状态如何分配仓位、何时部分止盈、何时保留 Runner。

## 5. 教学结论

方向、状态转换和关键区域强；时间、成交量弱。V3.4 的 4H committee 框架正是为保留优势、抑制噪声设计。

---

# 08 | 市场状态转换、双时钟与多维评价

## 1. 核心定义

同前。

## 2. 状态向量

同前。

## 3. 双时钟

- Event Clock
- Calendar Clock
- V3.4 的 4H Slot 时钟

## 4. 路径状态与验证域

同前。

## 5. 十四维评价（保留，增强）

- State Accuracy
- Directional Accuracy
- Path Accuracy
- Level Accuracy
- Timing Error
- Mechanism/Actor Support
- Action Utility
- Position Policy
- Position Transition Quality
- Reference Execution Robustness
- Actual Execution Quality（当前 NOT_APPLICABLE）
- Risk Governance
- Opportunity Cost / Churn
- Attention Scheduling Quality（在 V3.4 中由 4H scheduler 约束）

## 6. 多维结果汇总

同前。

## 7. 失败归因矩阵

增加：

| 观察结果 | 首要归因候选 |
| --- | --- |
| 15m/1H 破位被 LLM 过度反应 | time-authority violation |
| 4H committee 未预注册条件导致错过 intra-window 机会 | committee planning failure |
| 风险预算公式错误导致仓位过大 | risk-engine failure |
| 假说更新但未反映到仓位 | hypothesis-action decoupling failure |

## 8. Trade Quality Function（新增）

作为 Gate，而非总分：

```text
Gate 1: Risk       不满足 → NO TRADE
Gate 2: Hypothesis 证据不足 → NO TRADE / WATCH
Gate 3: Structure  没有明确失效点 → NO TRADE
Gate 4: Execution  成本太高 → WAIT / REDUCE
Gate 5: Opportunity Net EV足够 → 才允许进入 Position Layer
```

---

# 09 | 分阶段验证计划与实验设计

## 1. Stage A：FORECAST_ONLY（当前已实现）

同前，但 Outcome 加入参考执行口径和成本初算。

## 2. Stage B：FROZEN_PLAN

同前。

## 3. Stage C：DYNAMIC_MANAGEMENT

同前。

## 4. Stage 4 实验设计升级：Canonical vs Adversarial

### 4.1 Stage 4-A：Canonical Cases

保留原七题，作为教学/标准答案层。

### 4.2 Stage 4-B：Adversarial Cases

加入反向路径，包括：

- 高位持续逼空
- 假突破/假跌破
- 持续区间
- V 型反转
- 低 PR 趋势爆发
- 高 PR 弱证据
- Execution Failure

### 4.3 Counterfactual Pair Test

同一情景只改变一个证据，检查决策是否合理变化。

### 4.4 Mutation Test

对已测案例改变单个指标（OI、Funding、成交量等），观察 Agent 是否真正利用该指标。

### 4.5 Repeatability Test

同一 PIT 情景重复 3-5 次，核心风险决策一致率≥80%。

### 4.6 Calibration Audit

按置信度分组统计命中率，检测过度自信。

## 5. 评分体系

| 维度 | 权重 |
| --- | --- |
| PIT / Information Integrity | 10% |
| Market State | 10% |
| Hypothesis & Bayesian Update | 10% |
| Structural Reasoning | 10% |
| Risk Engine | 15% |
| PR / Path Risk | 10% |
| EV / Scenario Logic | 10% |
| Position Architecture | 10% |
| Management | 7.5% |
| Execution | 5% |
| Attribution / Audit | 2.5% |

硬性 Fail Conditions 包括：未来信息泄漏、超越 Risk Budget、仓位倒推止损、人为缩短止损、亏损加风险、拥挤指标单独作为反转信号、PR 单独作为开仓依据、旧 Thesis 未失效当作继续持仓理由、Limit 未成交当作已建仓、忽略已知执行异常。

## 6. 样本与结论边界

同前。

## 7. 当前停止线

同前。

---

# 10 | 定时认知、上下文与 Token 效率

## 1. 时间权限是系统 Invariant

同前。

## 2. 两个 Slot 之间发生什么

同前。

## 3. 4H Thesis 必须能承担等到下一次 Committee 的风险

同前。

## 4. Durable Strategic State 取代长对话记忆

同前。

## 5. 当前低 Token 上下文协议

同前。

## 6. 多币种与多模型边界

同前。

---

# README | V3.4.0 低频定时战略 Trading Agent

版本：`3.4.0-low-frequency-strategic-agent-candidate.3`

状态：`FROZEN_THEORY_REVIEW_CANDIDATE / FORECAST_RUNTIME_IMPLEMENTED / NON_EXECUTABLE / MARKET_NOT_EVALUATED`

## 1. 结论

V3.4.0 candidate.3 在 V3.3.2 完整市场分析和 V3.4.0 candidate.2 时间控制基础上，进一步修复风险数学、事件定义、竞争假说更新、EV/执行层、实验设计等不足，形成一套更严谨、可审计的低频定时战略交易 Agent 理论。

## 2. 核心改进

- 风险预算公式统一为 `N = R_t / d_s`，并增加 Stress/Tail Risk。
- 结构事件正式定义（有效突破、有效跌破、拒绝分级、lower high/higher low）。
- 竞争假说动态更新：Probability Band + Update Direction。
- EV/Scenario Tree 纳入成本、成交概率、机会成本。
- Probe/Lead/Main 功能与风险双定义，升级必须有新证据。
- Runner 风险预算规则。
- Stage 4 实验设计增加 Adversarial、Counterfactual、Mutation、Repeatability、Calibration。
- 错误归因增加 Model Risk。

## 3. 验证路线

```text
Stage A: FORECAST_ONLY（当前已实现）
  ↓
Stage B: FROZEN_PLAN
  ↓
Stage C: DYNAMIC_MANAGEMENT
```

## 4. 当前非声明

- V3.4 FORECAST_ONLY runtime 已实现，但市场能力尚未评价。
- 动态交易与仓位管理是理论合同，不是已验证实盘能力。
- 未获得账户、订单、凭据、资金或紧急平仓权限。

---

*V3.4.0 理论体系结束。当前所有能力均为理论定义与不可执行参考研究；市场能力、交易权限和效果保持 `NOT_EVALUATED/NOT_AUTHORIZED/UNKNOWN`。*