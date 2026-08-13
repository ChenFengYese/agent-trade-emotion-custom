# 当前需求：V3.3.2 隔离系统开发与 V3.3.1 R4 保护

更新日期：2026-08-13

状态：部分完成 / V3.3.2 基础系统与交易 Agent 直提权限边界已实现，正式 POSITION 和 24 小时连续批次尚未完成 / V3.3.1 R4 独立运行

## 结论

用户已批准：先提交现有基线，再在独立分支与 sibling worktree 中全面开发和验证 V3.3.2，不能切换或修改 R4 所在原 checkout。V3.3.2 candidate.3 理论保持冻结；系统实现只能落在现有四层、系统蓝图和本目录系统计划中。

用户后续独立授权对 `HYPE-USDT-SWAP` 使用合法公开市场数据、创建本地隔离纸面账户并进行前向实验；该授权覆盖冻结理论形成时“暂不启动 paper”的早期实施范围，但不修改冻结理论。交易 Agent 是本地 paper 动作的唯一 owner，可经 Agent 专用端口自主提交，不需要监控 Agent 批准；监控端只调度、查看状态和恢复，不能选择、改写、延迟或提交交易。确定性系统仍执行身份、PIT、时限、风险上限和账本一致性硬门，这不是市场判断或监督许可。仍不授权 testnet/live、私有账户、凭据、外部订单或资金。

## 当前验收标准

1. 原工作区全部可提交内容形成可恢复基线；R4 的代码摘要、理论摘要、run 和原分支不变。
2. V3.3.2 使用独立 branch/worktree、theory identity、runtime contract identity 和运行根。
3. HYPE sealed raw 经强身份、闭合 K 线、PIT、freshness、单位和 typed UNKNOWN 准入同一 `MarketDataPort/InputSnapshot` 主路，无 BTC 回退或第二 raw store。
4. SNDK、SNDKx、Kraken spot 与 OKX derivative 保持分离；未证明的产品关系明确 `NOT_ADMITTED/UNKNOWN`。
5. HYPE/SNDK 逻辑 Agent 的请求、代际、恢复和日志隔离；本地 paper 只接受绑定 physical Agent 的直接提交，监控层没有交易提交/批准入口，不能改写市场、动作、仓位或注意力判断。
6. 纸面账户支持 MARKET、LIMIT、SL、TP、REDUCE、LIMIT_REDUCE、CANCEL；命令、行情游标、成本、成交、仓位、保证金和对账可重放，歧义不得选择有利路径。
7. 六类只读视图分别从 attention/paper 账本与同一主 raw store 重建，不能成为第二写入 owner；显式 MARK 可计算未实现 P&L、净值、有效杠杆和观测点回撤，成本覆盖或风险参数不足时完整净值/清算缓冲保持 `UNKNOWN`。
8. 唯一双资产离线 E2E 贯通 V3.3.2 runtime 数据封存、当前 Agent 代际/决策绑定、HYPE paper、隔离账户和工作台；SNDK 因未准入而拒绝开户及命令；所有外部订单通道不存在。
9. 只运行 changed-path owning tests 与直接消费者；本地 PASS 不冒充预测、收益、实时稳定性或生产可用。
10. V3.3.2 可显式选择 HYPE runtime，并且只有显式开启时才允许公共 HTTP 采集；默认输入与 Outcome 均只回放 sealed raw，不得暗中联网。
11. 五工件完整走过 V3.3.2 九文档 Outcome→Review；paper command 精确绑定唯一 `decision_cycle_id`，不能借用另一 cycle 的相同原文摘要。
12. E0 只读 operational evaluation 只能从验证过的 runtime/run-binding 与 COMPLETE 五工件生成，并离线重放 InputSnapshot 和已观察 Outcome 的精确 raw；它不接受调用者自报身份，也不纳入 paper/attention 效果。无有序路径、事前对照或授权的维度保持 `CENSORED/NOT_EVALUATED/N/A`。
13. 每个单项能力 pilot 使用只含一个 capability 的不可变 experiment policy；24 小时 policy 固定为 86,400 秒。DATA/SYSTEM 只按运行事实验收，市场/假说/交易/仓位/注意力只做 outcome 前、精确原文绑定的分项评价，不输出总分。

## 当前状态

| 状态 | 事项 |
|---|---|
| 已完成 | 基线提交 `421f4ad`，V3.3.2 capability/paper runtime 基础提交 `9137738`；原 checkout 保持 `codex/s0-research-foundation`，开发 worktree 使用 `codex/v3.3.2-system-development`。 |
| 已完成 | V3.3.1 R4 冻结实现摘要与理论 manifest 在分支隔离前后保持不变。 |
| 已实现待验收 | V3.3.2 identity/runtime gate、单项/24 小时 experiment policy、HYPE 离线数据准入、SNDK 产品身份图、耐久 attention、纸面账本、只读估值与工作台。 |
| 已实现待验收 | HYPE 合约乘数由 admitted instrument raw 绑定；纸面 fill 分离 touch/mid/fee/spread/impact，资金费按有效时点仓位与 rate/mark 来源记账；未覆盖的 carry 不是零。 |
| 已实现待验收 | V3.3.2 CLI/runtime 可显式选择 HYPE，并把同一主 raw owner 的公共 HTTP collector 作为 opt-in 输入；默认输入和 Outcome 均不联网。collector 尚未用于前向运行。 |
| 已实现待验收 | V3.3.2 九文档完整 Outcome→Review 回归、paper command 精确 cycle 绑定，以及由 runtime 与 raw 语义重放约束、可信时钟和 create-once package 封存的无评分 E0 operational facts。 |
| 已实现待验收 | Agent packet 注入精确 paper/account/ledger/prior-intent context；交易 intent 与 attention 由同一真实 Agent task 写入 write-once sidecar。五类 outcome 前分项评价由独立 controller assessor task、真实 physical execution ref、精确 findings 边界与完成回执绑定；仓位要求同账户、同 Agent、同 episode 的至少两个新 cycle。 |
| 已实现待验收 | funding scheduler 只有在官方 history 严格覆盖窗口前后边界、窗口内返回的结算点按当时有效仓位逐点入账并使用事前冻结的 closed-15m MARK proxy 时才返回 `COMPLETE`；遗漏入账点、边界不足或状态不明保持 `PARTIAL/UNKNOWN`。 |
| 已实现待验收 | continuity/recovery 以被动、不可变 checkpoint 和故障探针记录 base/Agent attention 槽、owner heads、重复副作用与继续/重开裁决；它不是 runner，当前没有权威 run-close API，终结状态明确为 `UNKNOWN_RUN_CLOSURE_API_UNAVAILABLE`。 |
| 已验证局部 | HYPE 公共 OKX 数据可达；V3.3.2 主路可从 sealed raw 到 `InputSnapshot`，但持续采样、动态 Agent/attention/paper 编排尚未运行。 |
| 未准入 | SNDKUSDT 不是统一产品身份；当前只分离记录 SNDK 正股、Backed SNDKx、Kraken SNDKx/USD 和 OKX SNDK-USDT-SWAP。 |
| 已授权进行中 | 单 HYPE 公共 HTTP 与本地 paper；DATA、SYSTEM、recovery、E0、市场、假说、交易和注意力已有窄单项实证，正式 POSITION 与 24 小时批次尚未完成。 |
| 已实现已验证 | 交易 Agent 通过只接 `decision_cycle_id` 的专用端口直提 local-paper；监控公开表面没有 request/receive/submit/observe/funding mutation。系统重放双 owner 与 create-once execution receipt；owner facts 后崩溃可恢复且不双写。旧 run 不回填。 |
| 未就绪/未评价 | 正式方向/路径命中、动态仓位政策效果、真实 spread/impact/funding/borrow/fill、真实成本后收益/回撤和路径利用率；尚缺有序未来路径与 `STATIC_NO_TRANSITION` 对照。 |

## 证据与权限边界

- 离线 fixture、mock dispatch、paper fill、API 可达与一次公开预检只证明各自局部事实。
- 完全 idle 后自动唤醒、真实 native Agent transport、长期 Goal 稳定性、WebSocket 连续 L2 与真实成交成本仍未证明；本轮只实现可重放的纸面模型、被动 continuity 证据和 `UNKNOWN` 边界。
- 当前 E0 evaluation 只保存经 runtime 与 raw 重放确认的 cycle 客观事实；终点上涨/下跌不是 Agent 方向命中。paper/attention 的 outcome 前语义只做分项能力证据，其效果仍须 ordered path、事前对照与后续前向样本。
- 当前权限结论是正式角色/API 隔离：监控 facade 没有交易 mutation；同一 OS 用户下的 Python 私有方法和文件权限不是密码学隔离，不能据此声称能抵御恶意本机进程。
- SNDK 若未完成 venue/product/basis 准入，不得用股票日线或同名 derivative 冒充目标资产。
- V3.3.1 R4 工件不解释为 V3.3.2 结果；V3.3.2 代码不回填原 checkout。

## 当前不做

- 不停止、接管、修改或解释 R4；不在原 checkout 切分支。
- 不访问私有账户、key、testnet/live，不发送外部订单或操作资金；paper 只能写入本次独立本地运行根。
- 不扩到八个资产、共享资本、完整交易所撮合、复杂 UI 或 70 来源全接入。

## 下一步

以当前交易 Agent 直提 implementation identity 开 fresh POSITION run，完成 D0→D1 与独立 outcome 前评价。随后补齐 ordered path、`STATIC_NO_TRANSITION`、连续推进与权威 run-close；全部必要门通过后再冻结并启动 24 小时综合连续批次。SNDK 保持未准入，不参加本轮。
