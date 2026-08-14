# 当前需求：V3.3.2 自主交易行为验证

更新日期：2026-08-14

状态：部分完成 / 首轮综合实验已冻结，下一阶段是短期自主交易行为资格，不是再次直接运行 24 小时

## 结论

当前目标是让一个持续存在的顶层 Trading Goal 使用真实、合法、严格前瞻的公开市场数据，依照 V3.3.2 完成市场认知、竞争假说、交易与仓位决策、复查、Outcome、复盘和学习。V3.3.2 是思考与实验框架，不是交易技巧白名单；系统只提供数据、PIT 隔离、本地 paper 执行、事实记录与安全边界，不替 Agent 选择方向、动作、仓位或检查时机。

用户授权 `HYPE-USDT-SWAP` 的公开数据采集和隔离本地 paper；不授权 testnet、live、私有账户、凭据、外部订单或资金操作。

## 当前验收

1. Agent 独占市场状态、假说、LONG/SHORT/WAIT、入场方式、仓位、风险、退出和复查时机的最终判断；监督端不得批准或代做交易。
2. Decision 只使用当时可得事实，Outcome 在到期后采集；不得倒灌未来数据、改写 Decision 或用事后 K 线补成交。
3. 机械 paper observer 只处理前向公开报价、可见量、订单、保护单、成本和仓位，不分析市场或触发交易判断。
4. 普通亏损、错过、零成交、WAIT、注意力错过和策略惯性都是实验结果，不是整场污染；身份/PIT 错误、Decision 篡改、账本损坏、未授权外部副作用或实现身份漂移才是真实性硬失败。
5. 每轮必须从当前市场重新比较合法动作及机会成本；系统不得把历史的 `PROBE`、固定数量/风险、被动限价或“不追价”变成默认策略。
6. Review 分开评价预测、执行、仓位管理、注意力和费用后 paper 结果；方向后来正确不等于订单可成交或策略有收益。
7. 先做 fresh Trading Behavior Qualification；只有自然出现并可评价 `认知 → 动作 → execution → exposure → 管理 → Review` 后，才冻结规则并启动新的 86,400 秒 confirmatory run。

## 当前事实

| 状态 | 事项 |
|---|---|
| 已完成 | 顶层 Trading Goal 的 Decision/Review、公开 HYPE 数据、PIT Outcome、本地 paper 账本、受保护订单、成本、仓位和只读复盘主路径。 |
| 已完成 | MARKET_ANALYSIS、HYPOTHESIS_GENERATION、TRADING_DECISION、POSITION_MANAGEMENT、ATTENTION_SCHEDULING 的独立 fresh 样本，以及一个真实受保护 POSITION 样本；这些只证明局部能力，不证明综合交易或盈利。 |
| 已冻结 | 首轮综合 run 运行约 11 小时 41 分钟后因过期 attention window 仍创建 D43 而停止。此前 40 个 decision cycle 完整；D40–D42 未终结，D43 仅有空白 REQUESTED 事实。旧 run 不恢复、不回填、不与新 run 拼接，也不能冒充完整 24 小时。 |
| 未通过 | 11 个获准入场意图全部采用受保护 LIMIT bracket，全部 0-fill 后到期；综合实验没有自然进入持仓，因此尚未验证从自身判断入场后进行 ADD/REDUCE/EXIT 等完整管理闭环。 |
| 已修正 | 新 identity 在 cycle 创建前用当前 Goal、正式 attention 和可信时间拒绝已过期窗口；attention 尝试按 cycle 启动时间归因；Review 回溯同 cycle 的历史 attention，而不是误取当前其他 cycle。 |
| 已修正 | Agent 空仓且无活动或未决订单时不再接收全部旧 execution intent 正文和固定参数；存在仓位或订单时仍保留完整管理历史，最新已封存 Review、账本与旧工件保持可读。 |

## 当前执行能力边界

- 可用：WAIT/WATCH/CONDITIONAL 记录、双向受保护 LIMIT（包括在价格上可成交的 bounded marketable limit）、standalone MARKET、HOLD、CANCEL、REDUCE/LIMIT_REDUCE/CLOSE、保护 stop 和 targets。
- 当前不应假装可用：原生受保护 STOP_ENTRY、同一 intent 多段入场、原子 cancel-replace、方向对称的受保护 ADD/REENTER、独立 hedge leg。
- 缓解原则：先由 Agent 表达理想交易动作，再映射到现有合法工具；无法合理表达时记为 `UNSUPPORTED_ACTION_SPACE`，不得悄悄改成 WAIT，也不得立即扩建交易系统。

## 当前不做

- 不再为普通 cycle/heartbeat/attention miss 新建终态、协议、调度器、selector、证据层或通用 runtime。
- 不把成交率、交易次数或使用更多订单类型作为资格 KPI，不为通过测试而强制开仓。
- 不加载旧 run 的全部 Decision/Review/intent 正文给 fresh Agent；只提供抽象失败模式和不可变证据引用。
- 不访问私有账户、key、testnet/live，不发送外部订单或操作资金。

## 下一步

提交并合并当前最小改动后，从主工作树新建一个 fresh Trading Goal，进行有明确时间/样本停止线的 Trading Behavior Qualification。重点观察 Agent 是否依据市场状态自主比较即时、被动、确认和不交易，并在自然取得 exposure 后完成管理与复盘；得到 `VALID_POSITIVE / VALID_NEGATIVE / MEASUREMENT_INSUFFICIENT / INVALID` 之一即停止，不自动进入 24 小时实验。
