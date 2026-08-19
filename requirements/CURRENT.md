# 当前需求：状态驱动的自主 Trading Agent

更新日期：2026-08-17

状态：本轮实验已只读关闭；L2 的实际表现不合格且停止续样 / E-026 已关闭；E-025 仍为 3/12 `MEASUREMENT_INSUFFICIENT`

## 结论

当前唯一主线是一个持续存在的顶层 Trading Agent：它按市场、假说、订单和仓位状态自主选择看什么、何时再看、是否交易、如何取得 exposure、如何管理与退出，并在新事实后复盘和改善。V3.3.2 是思考与实验框架，不是策略白名单、固定节奏或系统决策器。

旧 HYPE baseline 已永久只读且不补写。fresh r3 run 也已在用户指定的北京时间 2026-08-17 03:30 到点后，以零仓位、零活动/挂起订单、controller quiet 且无有效 paper intent 的状态权威关闭；BJ 的 Outcome 到期日在截止之后，因此保持 `PLAN_SEALED`，不越界补采。完整复盘与恢复入口为 `traders/hype-trader/state.json`。

本轮在交易效果上失败：3 个合格 episode 全亏，方向/激活没有优势，早段分析过密，理论有效性未被证明。形式上存在多周期、条件路径和收益风险计算，但这些栏目没有转化成可靠的因果判断、目标空间或持仓纪律；因此不能用“流程完整”美化市场能力。

下一候选升为 `L3_STRATEGIC_4H_PLUS_CAUSAL_RISK_REWARD`：1D/4H 决定战略 thesis 与失效，1H 只做位置/分段管理，15m/微观只做执行与紧急风险。它是针对当前 Agent 连续观察、时间规划和上下文负担的低频缓解方案，不是理论上证明所有 Agent 永远不能做短线，也尚未获得新 run/paper 授权。

现有代码降级为可选工具：需要严格前瞻证据时保存 PIT 输入和 Agent 原文；需要实际本地 paper exposure 时提供订单、成交、成本和账本事实。它不得决定市场观点、假说存续、交易动作、仓位或复查节奏，也不得要求 Agent 为适配 runtime 而工作。

本轮曾授权 `HYPE-USDT-SWAP` 的公开数据、隔离本地 paper、持续 Goal 与唯一 heartbeat；该轮授权已随用户截止终止，heartbeat 已暂停。testnet、live、私有账户、凭据、外部订单或资金始终未获授权。

## 核心工作方式

1. **按状态工作，不按频率工作。** `FLAT/WATCHING`、条件接近、未决订单、持仓、失效/退出和 Review 是不同状态。Agent 根据状态选择检查事件或大致时机；机械轮询不得等同于重新分析市场。
2. **假说没有系统到期。** 路径预测、样本窗口和订单可以有 horizon/expiry；到时未发生只是新证据。假说是否保留、削弱、暂停、替换、合并、退休或重新启用，只由 Agent 根据事实决定。
3. **历史完整保留但不强制注入。** Agent 原始分析、Decision、Hypothesis、Outcome、Review 和 paper 事实保持原文可读；默认只给当前位置/订单所需事实与可检索引用。Agent 可按需读取任意旧报告，不把旧措辞、数量、风险或 entry 模板自动塞入每轮判断。
4. **数据与方法按需选择。** 价格结构、微观流动性、订单流、衍生品、波动率、跨资产、宏观事件、新闻、链上、基本面、统计和历史材料都是可选能力，不是每轮 checklist。Agent 先判断当前最有区分力的信息，再决定读取什么。
5. **动作空间不设默认答案。** Agent 自主比较 no trade、被动、可成交/主动、确认型 exposure，以及 `HOLD/ADD/REDUCE/EXIT/REENTER`；不得默认 WAIT，也不得为提高成交率强行交易。
6. **交易结果与真实性错误分开。** 亏损、0-fill、错过、attention miss、判断错误和单次 cycle 失败是研究结果。只有未来泄漏、PIT/因果顺序无法证明、Agent 原文被改写、paper 账本损坏或未授权外部副作用才影响证据有效性。
7. **学习不是系统规则。** Review 可形成候选经验；其适用范围、反例、保留或放弃仍由 Agent 判断，不能自动升级成“不追价”、固定 PROBE、固定数量或其他永久策略。

## 已确认的下一阶段改良

1. **方向降频。** 新方向、反转和战略退出只接受 completed 4H/1D 结构或已准入重大事件；15m 噪声不能单独建立或推翻 thesis。分析不设固定频率，但空仓优先等待战略信息到达。
2. **假说从价位表升级为因果路径。** 每个拟交易 thesis 说明观察、机制、`如果…则…` 的未来顺序、最强替代、软/硬反证和下一区分性观察；参与者/意图、方向、情绪/叙事、消息/事件必须被考虑，缺失时保持 `UNKNOWN` 并说明取证需求。
3. **先算结构与净 R/R。** 分开结构失效、保护响应和压力退出；宽度由 4H/1D 结构、多窗口波动与执行压力共同决定。第一可实现目标的净空间默认至少覆盖 `2R` 完整压力损失，目标缺乏路径依据或成本不可界定时不交易；5%–10% 只作尺度比较，不作固定 stop。
4. **宽度与数量联动。** stop 越宽、波动/gap 压力越大，数量越小；不得为了放大仓位把失效位压进 15m 正常噪声。1H/4H 管理动作事前声明，临场单点 mark 或不适感不得改阈值或随意平仓。
5. **新 revision 独立评价。** L2 的三个 episode 永久保留但不并入 L3；新样本仍需严格前瞻、完整 Outcome/Review、净成本和对照指标。连续观察与记忆能力目前未证明，低频设计只能降低负担，不能冒充已解决。

## 系统只保留的最小职责

- 保存实际使用的公开数据及可用时间，供需要时核对 PIT；
- 原样保存 Agent 的完整分析、假说、决定和 Review，不覆盖旧内容；
- 在实际使用本地 paper 时记录订单、严格前向成交、成本和仓位；
- 执行 public/local-paper-only 权限边界，不读取账户、不发送外部订单；
- 缺失或无法证明的事实诚实记录为 `UNKNOWN/MEASUREMENT_INSUFFICIENT`。

## 未来 run 启动前硬门

- **时钟一致。** 4H+ thesis 不再用单一 1 小时 Outcome 判成败；事前冻结 4H/12H/24H 路径检查点，授权必须覆盖预期持仓、完整 Outcome/Review 和安全退出缓冲。
- **保护可观察。** Agent 不重分析时，机械 paper 仍须取得严格前向、足够细的保护路径；粗 K 同时触发、缺报价/深度、跳空或漏采保持 `UNRESOLVED` 并进入压力损失，stop 不能被称为真实最大亏损。
- **记忆不丢锚。** 活跃 episode 的开仓 Decision/Plan、当前管理 Decision、最近完整 Review 和关键 thesis 链必须按精确引用恢复；任一缺失时只允许风险降低/平仓，不允许新增或反转。
- **2R 不可作弊。** stop、target 和持仓周期先由独立结构与波动依据确定，再计算净 R/R；不得靠收紧 stop、拉远无依据 target、忽略 funding/gap 或选择有利 bar 顺序通过门槛。
- **样本要覆盖状态。** 新 cohort 的前 12 个独立 episode 只是诊断门；若趋势/区间、涨/跌、高/低波动和事件状态覆盖不足，或无现金/简单 4H 基线对照，理论效果继续 `MEASUREMENT_INSUFFICIENT`。

## 当前事实

- 旧 HYPE 样本共有 205 个公开 PIT cycle、38 个严格前向 paper fill、12 个已成交 episode；账户从 10000 降至 9984.34105889333 USDT，累计实现价格损益 -8.48322768、建模费用 7.17571342667。该 run 现为 `CLOSED` 且永久只读，完整 timing cost 与部分 funding effect 保持 `UNKNOWN`。
- 首轮综合 run 的 11 个受保护 LIMIT 入场全部 0-fill，证明旧路径存在模板惯性和 exposure 获取失败；旧 run 保持冻结，不恢复、不拼接。六个遗留 `OPEN` manifest 已在各自原身份上单向改为 `CLOSED` 并发布 closure marker；这只是历史只读冻结，不代表 run 完成或资格通过。
- GTC 在单次 modeled impact 越限时保持有效并可被后续严格前向行情成交；IOC 同条件在首次合格行情以 `IOC_NOT_FILLED` 到期；显式 GTC expiry/cancel 与 LIMIT_REDUCE 保持独立语义，任何路径都不得越 Agent 限价成交。
- `paper_context` 已升至 1.5.0，只携带最近一个 PIT 合格且 COMPLETE 的 Decision/Review 精确原文、大小、SHA 与引用；`AGENT_OUTPUT_INCOMPLETE` 是非权威投影缺口，不会阻断五工件。旧样本的真实缺口是 cycle 未被继续推进，以及后轮没有最近原文。
- fresh run `hype-trader-20260815T175058Z-01a00141-r3` 最终有 59 个 `COMPLETE` cycle、1 个不可变 `ANALYSIS_FAILED`、2 个 `INPUT_SEALED` 和 1 个因截止截尾的 `PLAN_SEALED` BJ。账户版本 162，cash/available 均为 `9995.38696216415`，净仓位与活动/挂起订单均为零；paper ledger 共 162 条、11 条 fill slice，最终 head 为 `ca0bd4d3…035c`。run closure marker 为 `d56d602e…19c3`，controller 已只读。
- E-026 已关闭：Cycle B 的真实请求对 Cycle A Decision/Review 的精确文本、大小、SHA、引用与 PIT 顺序全部通过。E-025 在 3/12 时为 `MEASUREMENT_INSUFFICIENT`：0 胜 3 负、profit factor `0`、已知净 PnL `-4.613037835850`；摩擦 `1.995637835850`、占亏损约 `43.26%`，方向/路径残差占约 `56.74%`。仅 1 笔硬止损、2 笔结构退出；七份开仓决策都写了 stop/target 与算术 R/R，4H/1H/15m 和条件语言也广泛存在，故问题不是“完全没写”，而是方向、因果机制、时钟匹配、目标可信度和纪律的实质质量不足。

## 当前不做

- 不设置固定分析频率、固定 cycle 数、固定 24 小时完成门或假说自动 expiry；
- 不强制读取完整理论、全部历史、全部市场维度或每份旧 Review；
- 不新建 scheduler、selector、策略 DSL、多 Agent 审批委员会、通用交易所模拟器、事件总线或新的证据平台；
- 不因暂时缺少某种订单类型而先扩建系统；只有真实交易意图无法用现有能力合理表达且持续扭曲实验时，才做一个最小修复；
- 不用测试数量、hash 数量或无错误运行时长代替交易闭环结果。

## 当前验收

未来若获授权，Agent 必须先完成 L3 的 4H+ 因果路径、净 R/R、波动外失效和缩量计划，才能产生新 exposure；完整历史可按需回读但不形成模板强制，真实 paper 结果不得回填或美化。形式合规、测试 PASS 或单笔盈亏都不能验收市场能力。

## 下一步

当前不再推进市场分析、Outcome、paper 或交易。L3 已构成策略 revision 变化，因此未来即使重新授权，也必须使用 fresh run/account 和全新 cohort；L2 三个 episode 只作失败基线，不得拼入 L3，不得回填 BJ，也不得把 0 胜 3 负夸大为对所有 4H+ 方案的最终证明。
