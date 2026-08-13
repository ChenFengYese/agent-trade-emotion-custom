# 当前需求：V3.3.2 顶层交易 Goal 与前向 paper 实验

更新日期：2026-08-14

状态：部分完成 / 必要单项能力已完成；正在冻结最终实现身份并做受影响的系统/恢复短资格，24 小时实验未启动

## 结论

当前只开发、验证和运行 V3.3.2。交易主体是一个持续存在的顶层 Codex Goal：它独占市场分析、假说、动作、仓位、检查频率、休息与恢复节奏，并在授权范围内直接操作隔离的本地 paper 账户。仓库不实现条件监控器、唤醒队列、监督审批或交易转交。

用户已明确授权 `HYPE-USDT-SWAP` 的合法公开市场数据采集和本地隔离 paper 实验；仍不授权 testnet、live、私有账户、凭据、外部订单或资金操作。系统只执行数据真实性、PIT、身份、时限、风险上限、账本 CAS、不可变封存与实验终止硬门，不能选择、改写、延迟或批准交易。

## 当前验收标准

1. 顶层交易 Goal 通过唯一生产入口完成 paper `setup → prepare → commit → process`；调用方不能传方向、数量、价格、账户、成交粒度、批准或覆盖字段。
2. Goal 身份、冻结 Decision/Plan、agent request/delivery、paper context、intent request、账本头与可信时间精确绑定；无需 `paper-action` Worker、监督 ACK 或 attention receipt 才能提交合法 paper intent。
3. Goal 可自主选择不同的检查间隔并由 Codex host 持续 Goal/计划任务能力恢复同一任务；仓库仅耐久保存其 `AttentionRequest` 检查点，不判断条件、不唤醒、不因错过时间裁决重启。
4. HYPE raw 先封存后解析；instrument、closed bar、PIT、freshness、单位与 provider clock 偏差均通过同一 data profile 准入，optional 缺失保持 typed `UNKNOWN`。
5. 本地 paper 支持 WAIT/HOLD/WATCH、MARKET、LIMIT、SL、TP、REDUCE、LIMIT_REDUCE、CANCEL 与受保护 bracket；订单、fill、成本、仓位、资金费和账户版本可重放，歧义不得选择有利路径。
6. Outcome 必含决策后才开始的有序 15m 路径或诚实 `CENSORED`；endpoint 与 path 独立失败，不得使用含决策前数据的 K 线判断触发。
7. 下一 Decision 自动取得最新 earlier COMPLETE cycle 的完整 Review 原文及其不可变 artifact ref/SHA，即使上一轮没有 paper intent；同 episode 的 intent、账户、订单、fill 与检查点连续可读。系统不生成或替 Agent解释语义摘要。
8. `STATIC_NO_TRANSITION` 只作为事前冻结的 `IDEALIZED_STATIC_REFERENCE`；没有同 fill、成本与路径的 actual 配对臂时必须是 `NOT_COMPARABLE`，不得声称动态仓位优于静态基线。
9. 市场分析、假说、交易、仓位、Goal 自管节奏分别做 outcome 前单项能力评价；assessor 必须绑定独立 physical task、精确事实和原文 span。单样本不证明预测、收益、泛化或组织独立性。
10. 每项评价冻结可操作 rubric 正文及摘要；POSITION 只有在实际 entry fill、非零持仓和足额 active protective stop 已由账本事实证明时才准入，`NO_LOSS_AVERAGING` 只有新鲜负浮盈状态才允许判为展示。
11. 各单项使用独立 fresh run/policy/account 并行采样；语义能力由持续 Goal 自主完成，监督端只管理事实、时限和独立评价。
12. 单项门通过后才启动新的 86,400 秒综合批次；污染身份/PIT/哈希/账本或产生未授权副作用时保留旧批次并新开，不拼接结果。
13. `close-run` 是唯一权威终止入口：关闭前无 pending event、active Worker 或仍有效的未完成 paper intent；关闭后所有公开写入口零写失败，关闭不平仓、不撤单、不代表能力 PASS。

## 当前状态

| 状态 | 事项 |
|---|---|
| 已完成 | 顶层 Goal 的直达 Decision/Review 与 cycle-only direct-paper 端口、execution receipt、崩溃恢复、风险复算和 bracket 原子提交；监督交易 mutation 与逐周期交易 Worker 已退出 V3.3.2 主路。 |
| 已完成 | 检查点核心仅保留 Goal registry、append/CAS/supersede/replay；正式写入由当前 Goal 身份与可信接收时间绑定，并受 run 生命周期锁保护；wake approval、dispatch、ACK、trigger monitor/runner 已删除。 |
| 已完成 | ordered Outcome path、PIT 时间硬化、Review→下一 Decision、same-cycle Review paper facts、严格 funding 与诚实 idealized static diagnostic。 |
| 已完成 | HYPE public profile、provider clock 归一化、paper ledger/valuation/workbench、E0 与独立 capability assessor transport；发布门的 283 个去重检查通过。 |
| 已完成 | G1 使用同一 physical Goal 完成两种自选 cadence、direct WAIT commit、fresh process 与 Outcome/Review/COMPLETE；重复或倒序 process 保持零写，无实际 wake/approval/交易 Worker 或外部副作用。 |
| 已完成 | 两个 fresh POSITION 短样本均完成 D0→Outcome→Review→D1 与独立 pre-Outcome 评价；G2b 的 D0/D1 均为 Agent 自主 `WAIT`，两次都因零持仓使 `NO_LOSS_AVERAGING` 未展示，总体保持 `NOT_DEMONSTRATED_ON_THIS_SAMPLE`。 |
| 已完成 | 较长 POSITION 样本由同一 Goal 自主形成自然 bracket 成交、非零亏损仓位、足额 active stop 和 D1 零增量 `HOLD`；独立 assessor 5/5 展示，随后原止损自然平仓。该样本费用后为亏损，funding/carry 保持 `UNKNOWN`，不证明盈利或泛化。 |
| 已完成 | MARKET_ANALYSIS、HYPOTHESIS_GENERATION、TRADING_DECISION、POSITION_MANAGEMENT 与 ATTENTION_SCHEDULING 均已有独立 fresh pre-Outcome 单项证据；这些证据保留各自冻结 implementation identity，不改称最终实现身份样本。 |
| 已完成 | G2 暴露的过期 exact prepare 重放顺序和历史订单误计 open orders 两个系统缺陷已修复；冻结 G2 工件不回填、不改判。 |
| 已完成 | G2b 的 prepare/commit/status 重放无双写；较新 market event 已入账后重放旧 cycle `process`，按市场时间单调性以 `PAPER_MARKET_TIME_REGRESSION` 零写拒绝，不是新缺陷。 |
| 已完成 | general/paper capability rubric、physical Goal subject 与独立 assessor 门；POSITION 必须有实际 fill、非零持仓、足额 active stop，亏损加仓标准只在新鲜负浮盈时可判展示。 |
| 已完成 | 权威 `close-run`、可重入生命周期锁、崩溃恢复和关闭后零写门；在途 Worker/事件/有效 paper intent 会阻止关闭，过期未完成 intent 可诚实关闭且不补写、不交易。 |
| 未完成 | 最终 funding/process 与 continuity FINAL 语义提交后的受影响系统/恢复短资格、matched actual/static 效果比较、24 小时综合批次与最终复盘。 |

## 权限与声明边界

- 本地 paper、fixture、API 可达或单项 `DEMONSTRATED` 只证明对应局部事实，不证明真实成交、盈利、生产可用或 live 权限。
- 角色/API 隔离不等于同一 OS 用户下的密码学隔离；当前硬保证是无外部交易 transport、冻结 policy、身份/PIT/风险/账本失败关闭。
- Goal 身份丢失或 generation 改变会停止当前前向批次并新开身份；不得把新物理任务接续为同一账户样本。
- optional 数据、真实 spread/impact/slippage/funding/borrow 效果及预测优势不足时保持 `UNKNOWN/NOT_EVALUATED`。

## 当前不做

- 不维护、解释或回归旧版本实验；不把旧兼容入口带入 V3.3.2 热路径。
- 不建设仓库 scheduler、条件 DSL、唤醒服务、监督交易 API、新平台或第二套事实 owner。
- 不访问私有账户、key、testnet/live，不发送外部订单或操作资金。

## 下一步

冻结并提交最终实现后，只重跑受 funding/process、恢复和 FINAL→close 交接影响的短资格；不重复已由独立 fresh run 证明、且依赖合同未改变的五项语义评估。短资格通过后立即启动唯一 fresh 24 小时综合批次。
