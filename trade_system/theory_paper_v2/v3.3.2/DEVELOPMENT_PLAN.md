# V3.3.2 最小系统开发计划

版本：`v3.3.2-system-foundation-review-candidate.3`

负责人：`V3.3.2 integrator / root`

日期：`2026-08-13`

状态：`SYSTEM_BASELINE_IMPLEMENTED_PENDING_COMMIT / HYPE_PUBLIC_AND_LOCAL_PAPER_AUTHORIZED / REAL_AGENT_PILOTS_NOT_RUN / CONTINUITY_24H_NOT_STARTED / NO_TESTNET_LIVE_AUTHORITY`

## 1. 结论与边界

V3.3.2 的最短可靠开发路线不是继续扩建本目录现有的外置采集原型，而是把其中可复用的来源合同和 adapter 接入现有四层 `market_cycle` 主路，再在同一主路增加独立资产数据、交易 Agent 注意力、纸面账户/订单/成交和只读工作台。`CycleService`、Repository、raw store、CLI 中心和事件基础设施均不得复制第二套。

本文既是开发顺序，也是当前实施状态 owner。V3.3.2 已在独立 branch/worktree 接入同一 `market_cycle` 主路；用户后续独立授权 HYPE 公开数据与本地 paper，覆盖冻结理论形成时“暂不启动 paper”的早期实施范围但不修改理论正文。系统基础提交为 `9137738`，正式评价证据门已实现待最终回归与提交；真实 Agent transport/能力 pilots 和 24 小时批次尚未启动；testnet/live、私有账户/凭据、外部订单与资金仍不授权。

当前并发边界：V3.3.1 R4 仍由 Primary 在原 checkout 管理；原 checkout、分支、run 与冻结摘要不变。所有 V3.3.2 源码、文档和测试只写 sibling worktree，使用独立 identity 和运行根，不停止、读取或接管 R4。

文档 owner 分工固定为：

- 市场知识、假说、动态交易、动态仓位与评价语义：[`theory/versions/v3.3.2/`](../../../theory/versions/v3.3.2/)；
- 系统架构与 owner 边界：[`design/CURRENT_BLUEPRINT.md`](../../../design/CURRENT_BLUEPRINT.md)；
- 本文：V3.3.2 的最小开发顺序、合同落地、数据源准入、测试门、迁移与回滚；
- V3.3.1 与 R4：保持独立身份和只读边界。

## 2. 最终交付与非目标

### 2.1 三阶段完成后应具备

1. HYPE 与 SNDK/SNDKx 使用经过来源发现、产品身份校验和 PIT 准入的数据 profile；
2. 每个资产由独立逻辑交易 Agent 负责，市场解释、动作、仓位和注意力均不串线；
3. 一个监控 Goal 只登记、派发、观察状态、恢复和汇总，不判断市场，也不批准、延迟或提交交易；
4. 每个已准入资产可建立隔离纸面子账户并对账现金、保证金、仓位、订单、成交、费用和 P&L；未准入资产不得先造账户；
5. 支持 `MARKET`、`LIMIT`、`STOP_LOSS`、`TAKE_PROFIT`、`REDUCE`、`LIMIT_REDUCE`、`CANCEL`；
6. raw、数据切片、Agent 原文、注意力请求、纸面命令、订单、成交、账户版本、Outcome 和 Review 可沿时间线重建；
7. 只读工作台清楚展示当前值、时钟、来源、覆盖、`UNKNOWN`、Agent 状态、仓位和交易历史；
8. 市场、动作、仓位、执行、注意力和 runtime 分开评价，不能用总收益覆盖根因。

### 2.2 明确不做

- 不把确定性系统做成市场信号 selector、唤醒判断者或组合经理；
- 不建设通用 Agent 平台、动态插件 SDK、消息总线、第二套 Repository 或第二套 raw store；
- 不一次接完已登记的 70 个来源；
- 不在首版建设共享资本竞争、复杂组合优化或八个资产并发；
- 不用 K 线触价冒充真实 fill，不用 paper fill 冒充真实成交；
- 不使用私有账户、付费行情、API key、钱包签名、testnet 或 live；
- 不因一个来源失败而批量换域名、代理或绕过地区、许可、403 和付费边界；
- 不以本地 PASS、接口可达或一次纸面收益声称预测优势、盈利能力或生产可用。

## 3. 当前实际能力与差距

| 范围 | 当前已存在 | 尚未实现 |
|---|---|---|
| V3.3.1 主路 | 五工件、`MarketDataPort`、`InputSnapshot`、raw store、Repository/CAS、时钟与 Agent 原文封存 | 原 checkout/R4 保持 V3.3.1；开发分支以显式 identity 参数化，不回填旧 run |
| V3.3.2 外置数据原型 | 来源合同和诊断 CLI；WS provider-code、raw-only completeness 与过度 sequence claim 已纠正 | 仍非 primary runtime；持续 L2 sequence/checksum/gap 未实现 |
| 数据覆盖 | HYPE sealed raw 已通过强身份、closed-bar、PIT、freshness、单位与 typed UNKNOWN 准入共享 `InputSnapshot`；显式 opt-in 公共 HTTP collector 写同一 raw owner | collector 尚未前向运行，连续流和历史完整性未证明；SNDK 只有严格分离的产品图，没有 admitted 行情 profile |
| Experiment | 单项 pilot 强制 singleton capability；24 小时 policy 强制 86,400 秒；权限、风险、缺失、继续/重开规则与 run identity 均绑定 policy digest | 尚未以真实 Agent/run 产生 pilot 或连续批次证据 |
| Agent/runtime | 耐久 registry/dispatch/ACK/generation+1、精确 paper context、同一 physical task 的 intent/attention write-once sidecar 与双资产隔离已实现 | 真实 native Agent transport、完全 idle 后再激活和长期 Goal 稳定性未证明 |
| 交易/账户 | 七类 command 与 commandless WAIT/HOLD/WATCH intent、跨 cycle prior intent/decision、保守 fill、行情游标、账户版本、仓位/保证金、估值、成本归因、重放和六类只读视图已实现 | 仅 HYPE 系统链闭合，SNDK fail closed；未运行前向 paper；真实 fill、spread/impact/funding/borrow、清算和政策效果仍未评价 |
| 评价 | 市场/假说/交易/仓位/注意力有 outcome 前、精确原文/事实 head 绑定的分项合同；DATA/SYSTEM/recovery/E0 只按可重放运行事实验收，不输出总分 | 尚无真实 Agent 样本；无 ordered path 与 `STATIC_NO_TRANSITION`，预测、路径、动作/仓位效果、泛化和盈利均未评价 |
| Funding | scheduler 只有官方 history 前后边界、history 返回的窗口内结算点、有效仓位逐点账本与冻结 closed-15m MARK proxy 齐全时返回 `COMPLETE` | 真实 funding/borrow 成本效果未评价；任何边界、入账点或状态缺失仍为 `PARTIAL/UNKNOWN` |
| Continuity/recovery | 被动 hash-chain checkpoint 记录 base/Agent attention 槽、owner heads、故障探针、重复副作用和继续/重开裁决 | 不是 runner；不能自行等待/唤醒/关闭 run，权威 run close 为 `UNKNOWN`，24 小时未启动 |

已确认问题及当前处理：

1. HYPE profile 使用精确 `HYPE-USDT-SWAP`，任何其他资产 fail closed，不再隐式 BTC 回退；
2. WSS 与 HTTP provider code 分开，101 + data fixture 不再被误杀；
3. 外置 transport/store/CLI 保持迁移与诊断边界，primary route 只使用现有 raw store/Repository；
4. SNDK 正股、SNDKx、Kraken spot 与 OKX derivative 已建立分离身份图，未证关系保持 `IDENTITY_NOT_ESTABLISHED`；
5. shared runtime 支持 V3.3.1/V3.3.2 精确 identity，V3.3.1 默认行为与原 checkout 不变；
6. `confirm=0`、future、late、stale、单位或 instrument 错配均不能进入 HYPE slice；
7. WSS claim 已降为有限 raw frames；sequence/checksum/gap 不阻塞 HTTP operational smoke，但在评价连续盘口/path/impact 前仍是阻塞；
8. raw-only crash window 明确为 `INCOMPLETE/invalid`；
9. 正式 replay 已进入 HYPE `MarketDataPort`；外置 CLI 仍不承担 primary replay。
10. V3.3.2 runtime/CLI 只有显式 flag 才采集公共 HTTP；默认输入和 Outcome 都只 replay sealed raw；九文档 Outcome→Review 已完整回归；
11. 实验政策、Agent-owned paper/attention sidecar、五类分项评价、严格 funding scheduler 与被动 continuity/recovery 已接入同一主路，但尚无真实 Agent 前向实证。

### 3.1 本轮隔离可行性证据

早期本机可行性工件的约定路径是 `runtime/feasibility/manifest.json`；该目录被 `.gitignore` 排除且当前 worktree 不存在，因此不作为现行入口或提交证据。下表只保留已记录的探针边界，新的 pilot 必须写入独立 run 的结构化事实。

| 对象 | 实际结果 | 当前判定 |
|---|---|---|
| 离线原型 | raw→observation→SHA audit 与诊断回归可运行 | `DIAGNOSTIC_ONLY`，不等于主系统或连续数据 |
| HYPE OKX SWAP | public HTTP 代表性族已实际可达；sealed core fixture 已经强语义准入 | `OFFLINE_PROFILE_ADMITTED / LIVE_REACHABILITY_OBSERVED`，不等于连续覆盖 |
| HYPE WSS | 一次有限 order-book stream 连接失败，失败 raw 与 observation 已封存 | `SOURCE_UNAVAILABLE_AT_PROBE`，不阻塞 HTTP 竖切 |
| OKX SNDK SWAP | 同样 9/9 HTTP raw；发现 `SNDK-USDT-SWAP` 为 live、linear、USDT settled、`ctVal=1 SNDK` | venue derivative 可达，但与 SNDKx/正股关系尚未闭合 |
| Backed SNDKx | API 唯一确认 `SNDKx / CH1500008748 → SNDK / US80004C2008` | 产品身份可取，响应缺业务 as-of，必须用 receipt/HTTP Date |
| Bybit SNDKUSDT Spot | `retCode=0` 但 instrument list 为空 | 捕获时点 `NOT_ADMITTED_CURRENT_TRADING_INSTRUMENT` |
| Kraken SNDKx | 发现 online `SNDKx/USD`、`aclass_base=tokenized_asset`、international venue | instrument identity 可取；不是 SNDKUSDT，行情尚未预检 |
| 主系统 | V3.3.2 runtime 经 HYPE profile 生成 `InputSnapshot`，并有 attention、paper ledger 与 workbench | `OFFLINE_FOUNDATION_IMPLEMENTED`，市场和效果未评价 |

### 3.2 相对 V3.3.1 的数据变化

| 项目 | V3.3.1 当前实现 | V3.3.2 计划 |
|---|---|---|
| 资产与 venue | 单一 OKX profile，运行绑定 BTC/OKX | HYPE 与 SNDK/SNDKx 独立强身份 profile，多 venue 只作分离传感器或备源 |
| 可选 REST | 20 档订单簿、100 笔近期成交、OI、10 条 funding history | 在保留 baseline 的前提下，增加产品发现、成交/K线、BBO/L2、mark/index、OI/funding、跨场所差异、产品/公司事件及显式覆盖 |
| 尚未取得 | order-book stream、liquidation stream、taker volume、long-short ratio 被列为 deferred `UNKNOWN` | 每项经独立来源准入；无覆盖仍为 `UNKNOWN`，不因来源数量增加而填零 |
| 身份语义 | `instrument_id + venue` 为主 | venue、market type、base/quote/settle、underlying、tokenized product、session、multiplier 全绑定 |
| 时间与连续性 | 一次 cycle snapshot | raw/PIT slice、data cursor、WS session/sequence/gap、共享宏观版本与资产增量 |
| 来源范围 | 单一 OKX 公开数据 | HYPE 使用 OKX 主源、Bybit 备源、Hyperliquid 原生传感器；SNDK 使用 Backed/xStocks、动态发现的 venue pair、SEC/IR |

该变化不是把所有来源堆进一次输入。系统 baseline 仍只把产品身份、来源时间、核心价格和 Outcome 价格视为不可缺；其他增强数据逐项降级，不让可选来源失败阻断核心链。

## 4. 唯一目标架构与模块 owner

```mermaid
flowchart TB
    P["Presentation\nCLI / JSON / local read-only workbench"]
    A["Application\nasset profile · Agent session · attention · paper use cases · evaluation"]
    D["Domain\ninstrument · data slice · attention · order/fill/account contracts"]
    I["Infrastructure\nofficial source adapters · raw store · repositories · clock · Agent dispatch"]

    P --> A
    A --> D
    A --> I
    I --> A

    SRC["Official public sources"] --> I
    I --> RAW["One raw/PIT store"]
    I --> LEDGER["Append-only attention + paper ledger"]
    A --> TEXT["Sealed Agent original text"]
    RAW --> P
    LEDGER --> P
    TEXT --> P
```

### 4.1 计划模块

模块名表示职责，不要求一次创建所有文件。实施时必须留在现有四层目录，不在 `v3.3.2/` 下复制核心 runtime。

| 层 | 计划模块 | 唯一职责 / 数据 owner | 输入 | 输出 | 独立替身 |
|---|---|---|---|---|---|
| Presentation | V3.3.2 workbench | 参数与只读投影，不写业务事实 | query、cursor | JSON/CLI/本地页 | fake application facade |
| Application | AssetDataProfileService | 对一个资产 profile 组织采集、准入和切片 | profile、cutoff | `AssetDataSlice` | fake catalog/transport |
| Application | TradingAgentSession | 给单资产 Agent 组装连续上下文并封存原文 | wake packet、data delta | decision refs | scripted Agent port |
| Application | AttentionService | 请求登记、审批、到期派发、恢复；不判断市场 | Agent attention request | receipt/dispatch | fake clock/dispatcher |
| Application | PaperTradingService | 处理纸面命令、订单观察、成交和对账 | paper command、market slice | ledger/account version | fake quotes/repository |
| Application | CapabilityEvaluation | 从事实 owner 重建绑定任务；controller 物化独立 assessor physical task，精确 findings 边界与完成回执后封存分项 finding；不替 Agent 评分 | sealed decision/sidecar/heads | pre-outcome assessment | fixed bound evidence |
| Infrastructure + Application | E0 EvaluationService | 由 runtime gate 验证 run-binding/COMPLETE 工件，重放输入与 Outcome raw，再生成十四维无评分 facts | verified runtime、sealed artifacts/raw | content-addressed non-authoritative measures | fixed fixtures |
| Domain | InstrumentIdentity | 产品、venue、underlying、quote/settle 和 session 身份 | provider metadata | immutable identity | pure fixture |
| Domain | Data contracts | raw ref、source health、slice、cursor、shared context | normalized facts | immutable value objects | pure fixtures |
| Domain | Attention contracts | logical Agent、request、receipt、dispatch、resume state | Agent original intent | durable state | pure state machine |
| Domain | Experiment/capability contracts | singleton/24h policy、五类分项 criteria、continuity/recovery 记录 | owner-bound facts | immutable policies/findings | pure fixtures |
| Domain | Paper contracts | subaccount、intent、command、order、fill、position、cost、reconcile | Agent intent + market fact | state transition | pure state machine |
| Infrastructure | Source adapters | 官方来源的白名单请求、严格解析和 claim ceiling | source contract | raw capture + bounded facts | recorded bytes |
| Infrastructure | Raw/PIT adapter | 复用唯一 `FileRawCaptureStore`，先 raw 后语义 | response bytes | verified raw ref | temp store |
| Infrastructure | Attention repository | request/dispatch/CAS/恢复 | attention transition | append-only facts | temp repository |
| Infrastructure | Paper ledger | command/order/fill/account CAS 与重放 | paper transition | append-only facts | temp repository |
| Infrastructure | Agent sidecars | paper intent/attention write-once request、原文与 trusted receipt | exact physical task | sealed Agent-owned intent | temp mailbox |
| Infrastructure | Funding scheduler | 严格 history 边界、逐点仓位与 frozen MARK proxy 后推进 coverage | admitted funding slice | PARTIAL/UNKNOWN/COMPLETE | recorded slices |
| Infrastructure | Continuity checkpoint | 被动记录 base/attention 槽、owner heads 与 recovery probe；不驱动 runner | external runner observation | hash-chain evidence | temp repository |
| Infrastructure | Clock/Agent dispatch | 到达 Agent 自选时间、调用/恢复物理 task | due request | dispatch/ACK | fake clock/dispatcher |

### 4.2 不可侵犯的 owner 规则

- 交易 Agent：市场认知、竞争假说、动作、目标仓位、执行意图、注意力时间、local-paper 直提和 Review；
- 监控 Agent：登记、并发资源、到期派发、状态观察、恢复和汇总；不拥有交易 approve/submit；
- 确定性系统：数据、PIT、时钟、耐久状态、纸面订单机械观察、账务、对账和展示；
- UI：只读投影；
- 任何索引、解析或系统评分都不能改写 Agent 原文或替 Agent 选方向、仓位、时间。

逻辑状态变化通过直接应用合同和 append-only journal 表达，不新增通用事件总线。

## 5. 最小合同集

`ExperimentPolicyV1` 在 run 创建时一次冻结：单项 pilot 只能有一个 capability，`CONTINUITY_24H` 只能是 86,400 秒；instrument、数据 profile、权限、纸面账户/风险、采样、缺失、继续与重开条件进入同一 policy digest。系统不得在 outcome 或问题出现后改写。

### 5.1 数据与身份

`InstrumentIdentityV1`：

```text
instrument_key
venue / market_type / venue_symbol
base_asset / quote_asset / settle_asset
underlying_identity / product_identity
contract_semantics / quantity_basis
session_semantics / status
discovered_at / effective_at / source_ref
```

`SourceContractV1`：

```text
source_id / provider / dataset / transport
access_mode / official_endpoint / terms_ref
instrument_scope / cadence / history_window
event_time_semantics / publish_time_semantics
claim_ceiling / required_parameters
rate_limit_policy / retry_policy
```

`CaptureRefV1`：

```text
capture_id / source_id / request_binding
request_started_at / response_received_at / captured_at
raw_path / raw_size_bytes / raw_sha256
parser_version / source_health / failure_reason
```

`AssetDataSliceV1`：

```text
asset_profile_id / instrument_identity_ref
cutoff / slice_start / slice_end / data_cursor
core_price_and_time / observations / shared_context_ref
source_health / coverage / staleness / typed_unknowns
raw_refs / sealed_at
```

每个 observation 必须携带 `venue`、`market_type`、`population`、`window`、单位和 claim ceiling。`trade_count`、`order_count`、地址数和自然人成交人数永远是不同字段。

### 5.2 Agent 连续性与注意力

`AgentRegistryV1`：

```text
logical_agent_id / symbol_scope / generation
physical_task_ref / status / revision
last_decision_ref / last_attention_ref / last_ack_at
```

`AttentionRequestV1`：

```text
request_id / logical_agent_id / generation / symbol
mode = CONTINUE_NOW | WAKE_AFTER | RELEASE | OTHER
issued_at / continue_until OR earliest_wake_at
latest_useful_at / reason_summary / requested_focus
hypothesis_or_episode_ref / account_and_order_ref
data_cursor / supersedes
```

`WakeReceiptV1`：

```text
request_id
decision = APPROVED | DEFERRED | REJECTED | EXPIRED
decided_at / scheduled_wake_at / runtime_reason / dispatch_ref
```

`WakePacketV1` 至少包含请求与 receipt、同一逻辑身份、最近 Agent 原文、cursor 后市场增量、纸面账户/仓位/订单、缺席期间成交/保护事件、共享宏观版本和 typed `UNKNOWN`。

当前 `PaperDecisionContext` 还必须绑定 snapshot/request/context heads、精确 ledger prefix、账户/订单/成交/估值/成本、prior intents 与最近 prior decision 状态。Agent 通过 write-once attention sidecar 提交 mode/focus/reason/window；trusted receipt 只证明身份、时点与绑定，不生成注意力语义。

约束：一个逻辑 Agent 同时最多一个有效未来请求；替换必须显式 `supersedes`；派发前先落盘；旧请求不得重复或过期后执行；物理 task 丢失时使用 `generation+1` 和 ResumeCapsule，不从聊天记忆猜测。

### 5.3 纸面交易与账户

`PaperExecutionIntentV1` 先于任何命令绑定 `physical_task_id`、cycle/Agent/account/version、episode/transition/tranche/role、目标 delta、风险与成本边界。WAIT/HOLD/WATCH 等无命令意图也作为 `INTENT_RECORDED` 耐久事实；系统不能为测试强迫成交。

`PaperCommandV1`：

```text
command_id / logical_agent_id / agent_decision_ref
subaccount_id / expected_account_version
instrument_key / command_type / side / quantity
price_or_trigger / time_in_force / expiry
reduce_only / role_or_tranche_ref / submitted_at
```

`OrderTruthV1`：

```text
paper_order_id / command_id / state
NEW | OPEN | PARTIALLY_FILLED | FILLED | CANCELED | REJECTED | EXPIRED | UNRESOLVED
ordered_qty / filled_qty / remaining_qty
trigger_state / created_at / updated_at / market_refs
```

`FillEventV1`：

```text
fill_id / paper_order_id / event_at / observed_at
side / quantity / price
fee / spread_component / impact_component
cost_model_id / cost_model_digest / execution_status
market_ref / confidence_state
```

`CarryAccrualV1` 独立于 fill：

```text
kind / status / amount / rate / reference_price / position_quantity
effective_at / available_at / rate_source_sha256 / price_source_sha256
coverage_status / coverage_start_at / coverage_end_at
```

`PaperAccountVersionV1`：

```text
subaccount_id / revision / cash / reserved_cash / margin
positions / open_orders / realized_pnl / fee/funding/borrow totals
funding/borrow coverage status and windows / instrument_spec
last_ledger_event / last_fact_at / last_market_cursor
```

`PaperValuationProjectionV1` 是只读派生视图，拥有显式 MARK 下的
`unrealized_pnl / equity / gross_exposure / effective_leverage / observed_drawdown / liquidation_buffer`；它不写回账户账本。

所有命令按 `command_id + expected_account_version` 幂等处理。余额、仓位、订单和成交只有 paper ledger 拥有；Agent 拥有目标敞口，二者必须通过 reconcile 明确比较，不能互相冒充。

## 6. 数据来源与准入设计

### 6.1 数据族优先级

| 级别 | 数据族 | 首阶段处理 |
|---|---|---|
| Core | 产品身份、来源时间、核心价格、Outcome 价格口径 | 缺失则该资产不能产生新的 paper action |
| A0 | 闭合 K 线、volume/notional/trade count | 实际可得时准入；缺失使分析降级但不阻断 baseline |
| A1 | 逐笔、BBO/L2、spread、order-flow proxy、OI、funding、mark/index | 实际可得时准入；独立缺失为 `UNKNOWN` |
| B | 多空比、taker ratio、liquidation、cross-venue basis、历史深度 | 不阻断 core；必须保留统计总体与覆盖上限 |
| Event | 宏观、公司公告、SEC、产品公告、事件日历、新闻发现 | 保存首次可见时间和原始版本；宏观只存一份共享引用 |
| Proxy | social/search/on-chain/holder/filing proxy | 只作为有限代理，不转写成人群真值或机构意图 |
| Unobservable | 唯一成交人数、自然人/机构身份、完整人群分布、主体真实意图、全市场完整清算 | `UNOBSERVABLE/UNKNOWN`，可保留为 Agent 假说但不是事实 |

来源状态统一为：

```text
REGISTERED_UNVERIFIED
→ FIXTURE_VERIFIED
→ LIVE_PREFLIGHT_OBSERVED
→ PROFILE_ADMITTED

or FAILED / AUTH_REQUIRED / UNOBSERVABLE / NOT_APPLICABLE
```

“官方文档存在”“请求可构造”“HTTP 成功”“取得 raw”“进入资产 profile”是五个不同状态。只有 `PROFILE_ADMITTED` 的 observation 可进入 Agent 当轮输入。

### 6.2 HYPE profile

HYPE 使用强产品身份，不接受裸 `HYPEUSDT` 作为权威 ID：

| 角色 | 内部键 | 来源与用途 |
|---|---|---|
| 主现货 | `OKX:SPOT:HYPE-USDT` | HYPE/USDT 现货价格、K 线、成交和 L2 |
| 主永续 | `OKX:SWAP:HYPE-USDT-SWAP` | USDT 结算永续、mark/index、OI、funding、成交和 L2 |
| 独立备源 | `BYBIT:SPOT:HYPEUSDT` / `BYBIT:LINEAR:HYPEUSDT` | 同产品独立核对；Bybit linear 可补充公开清算代理 |
| 原生传感器 | `HL:SPOT:@107` | Hyperliquid 原生 HYPE/USDC；不是 HYPEUSDT failover |
| 原生传感器 | `HL:PERP:HYPE` | Hyperliquid HYPE-USD 永续；独立 venue/product |

实施时先从 provider instrument/meta endpoint 动态发现当前状态、tick、lot、quote/settle、funding interval 和可交易状态，再允许行情进入 profile。上市公告只证明历史，不替代当前发现。

本轮已实际发现 OKX `HYPE-USDT` Spot 与 `HYPE-USDT-SWAP` 均为 live；SWAP 元数据显示 `ctVal=0.1 HYPE`、`ctMult=1`、最小/步长 `1 contract`、价格步长 `0.001 USDT`，持久 raw 竖切覆盖 9 个代表性 HTTP 数据族。纸面合约乘数只能由 admitted instrument raw 推导，不能由调用方手填。当前 catalog 只接受 `*-USDT-SWAP`，不能构造 Spot，且没有 ticker/current-funding source；这三项应按消费者需要补充，不因端点存在而全部默认进入 Agent 输入。

两份目标资产 15m raw 的最新一行均为 `confirm=0`。因此“请求 history-candles 成功”不等于“已取得闭合 K 线”，准入必须先按 cutoff 过滤 `confirm=1`，再独立标记未闭合 bar。OI 的 contract、coin 与 USD 字段也必须保留单位，不能直接相加或混称仓位人数。

Phase 1 主闭环只要求 OKX 的官方公开数据：产品元数据、服务器时间、闭合 1m/15m K 线、成交、公共 L2、mark、index、OI 和 funding。Bybit 与 Hyperliquid 分开存储，可计算差异但不得合并成交量、盘口、OI 或清算量称为单一市场事实。

需明确保留：OKX 历史深度对 HYPE 的真实起止与缺口率、多空统计对 HYPE 的实际覆盖、公开清算完整度、真实成交人数和开平仓属性均尚未验证。

官方合同入口：

- [OKX API](https://www.okx.com/docs-v5/en/)；
- [Bybit instruments](https://bybit-exchange.github.io/docs/v5/market/instrument)、[order book](https://bybit-exchange.github.io/docs/v5/market/orderbook)、[all liquidation](https://bybit-exchange.github.io/docs/v5/websocket/public/all-liquidation)；
- [Hyperliquid info endpoint](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint)、[WebSocket subscriptions](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions)。

### 6.3 SNDK/SNDKx profile

SNDK 必须拆成四层：

| 层 | 规范身份 | owner |
|---|---|---|
| Underlying | Sandisk common stock；`SNDK`；ISIN `US80004C2008`；CIK `0002023554` | SEC / Sandisk IR |
| Tokenized product | Sandisk Corporation xStock；`SNDKx`；ISIN `CH1500008748` | Backed/xStocks |
| Venue spot instrument | provider instrument API 返回的精确 spot pair | 本轮发现 Kraken `SNDKx/USD` |
| Venue derivative | OKX `SNDK-USDT-SWAP` | 本轮发现为 live linear USDT-settled swap；与 SNDKx 的法律/指数关系仍未闭合 |
| Other derivative | 任意其他永续、期货或同名产品 | 独立 instrument，不与 spot 合并 |

`SNDKUSDT` 只是用户友好 alias。它现在至少可能指 OKX 的 `SNDK-USDT-SWAP`，也可能被误解为并不存在于本轮 Bybit 发现结果中的 SNDKx/USDT Spot。未绑定 venue + market type 时必须返回 `AMBIGUOUS_ALIAS`，禁止按命名习惯硬编码 `SNDKXUSDT` 或把网页价格当交易所产品。

推荐来源顺序：

1. [Backed SNDKx 产品页](https://assets.backed.fi/products/sandisk-corporation-xstock)和 [xStocks public API](https://docs.xstocks.fi/developers/quickstart)：本轮 raw 已确认 `SNDKx / CH1500008748 → SNDK / US80004C2008`；后续再准入部署、停牌、multiplier 和公司行动；
2. OKX `SNDK-USDT-SWAP`：本轮 9 类 HTTP raw 均可取，适合作为独立衍生品 profile；在指数/underlying 合同闭合前不得标为 SNDKx Spot；
3. Kraken `SNDKx/USD`：本轮 instrument discovery 为 online、tokenized_asset、international venue；它是候选 SNDKx Spot 主流，但行情端点尚未预检，也不是 USDT quote；
4. Bybit `SNDKUSDT` Spot：本轮 `retCode=0`、instrument list 为空；后续只允许低频重新发现，不得在身份前置失败后制造 ticker/K线/成交的伪空序列；
5. [SEC EDGAR Sandisk](https://www.sec.gov/edgar/browse/?CIK=0002023554)和 [Sandisk IR](https://investor.sandisk.com/)：filings、财报、公司公告和事件；本轮 SEC Company Facts 连接受阻仍为 `UNKNOWN_TRANSPORT_BLOCKED`；
6. 正股实时 BBO、逐笔、完整成交量和订单簿在无许可/账户条件下保持 `UNKNOWN`，不得用网页历史、昨收或 issuer cached quote 冒充实时行情。

Phase 1 应把 `OKX:SNDK-USDT-SWAP`、`KRAKEN:SNDKx/USD` 与 underlying `SNDK` 建成相互引用但绝不合并的三个身份节点。前者可提供杠杆与微观结构数据，后者可提供 tokenized spot 价格，正股提供基本面/公司事件；任何跨节点 basis 仍需同时通过时间、单位、quote currency 与 multiplier 门。

数量必须声明 `raw_token`、`scaled_xstock` 或 `underlying_share_equivalent`。multiplier 必须带生效时间和来源；不同链的 multiplier 实现不同，禁止重复或遗漏换算。

只有以下三条腿同时新鲜、单位和事件时间可比较时才计算 basis：

```text
token_mid_usd = token_mid_quote × quote_to_usd_mid
basis_bps = 10,000 × (normalized_token_price_usd / underlying_reference_usd - 1)
```

缺少 USDT/USD 或正股实时 reference 时只能记 `gap_to_last_underlying_reference` 与 `reference_quality=PRIOR_CLOSE|ISSUER_CACHED|STALE`，不得称为实时 basis、套利空间或可执行价差。

SNDKx spot 的 funding、OI 和永续多空账户比为 `NOT_APPLICABLE`；只有未来独立发现衍生品时才建立新 instrument。成交人数、散户/机构人数和受益所有人分布为 `UNOBSERVABLE`。

### 6.4 raw、PIT 与流式连续性

所有 source message 至少保留：

```text
source_id / venue / market_type / instrument_id
endpoint_or_topic / request_or_subscription_params
source_event_at / source_publish_at
available_at / captured_at
connection_session_id / sequence / snapshot_or_delta
raw_path / raw_size_bytes / raw_sha256
parser_version / unit / timezone
parse_status / gap_status / source_health
```

规则：

- raw 先于语义；解析失败仍封存原始响应和失败状态；
- 闭合 K 线与未闭合 K 线分开；
- snapshot/delta 有序重建，sequence gap 后废弃本地 book 并重新 snapshot；
- 断线、重连、最后/首个 sequence 和补洞结果进入日志；
- `NO_EVENT_OBSERVED` 不等于零，尤其适用于清算和新闻；
- 前向本地切片是当前动态实验的权威历史；未验证的 provider 历史覆盖不得补写成完整；
- 一个主源加一个事前认可备源；两者失败后停止，不批量换路线。

Phase 1 离线闭环与 E0 HTTP operational smoke 不依赖 WebSocket。只有 ordered-path/impact gate 要评价分钟内路径或盘口连续性时，对应目标资产流才必须先通过有限流式准入。当前主机曾出现 WSS 连接失败，因此失败应保持 `SOURCE_UNAVAILABLE`，不能扩大为绕过工程。

## 7. 纸面撮合、成本和账务规则

纸面系统是可审计的行为接口，不模拟完整交易生态。

### 7.1 最小成交模型

| 命令 | Phase 2 规则 |
|---|---|
| MARKET | 使用命令接受后第一份新鲜、同 instrument 的可执行 BBO；买用 ask、卖用 bid，再应用冻结费用/impact 版本。无合格 BBO 则 `UNRESOLVED_NO_QUOTE` |
| LIMIT | 只有后续反向 BBO 明确穿越 limit，或可证明的成交路径满足预注册规则才 fill；仅 OHLC 触及为 `TOUCH_ONLY/UNRESOLVED_PATH` |
| STOP_LOSS / TAKE_PROFIT | 达到触发条件后生成冻结的 market/limit 子行为；触发不等于保证成交价 |
| REDUCE / LIMIT_REDUCE | 强制 `reduce_only`，不得反向开仓；数量超过当前仓位则拒绝或截到明确规则上限 |
| CANCEL | 只取消未终态剩余量；与 fill 竞争时按事件时间和 ledger CAS 解析 |

首版不猜 queue position。可见流动性不足以支持数量时，剩余量保持 open 或 `UNRESOLVED_LIQUIDITY`，不得假设全部成交。同一粗粒度 bar 同时触及 entry/stop/target 时采用事前冻结的保守规则或 `UNRESOLVED_PATH`，不得选择有利顺序。

### 7.2 成本与产品语义

成本分开记录：

```text
fee
spread
impact proxy
slippage/gap
funding
borrow
roll/corporate-action adjustment
unfilled opportunity cost
```

- fee schedule 与 impact proxy 带 `model_version`、digest 与有效期；订单冻结所用版本，重放不得换模。raw-observed funding 以 rate/MARK 来源 SHA、有效时点和覆盖窗口绑定，不虚构额外模型版本；
- MARKET 买单以 admitted ask、卖单以 admitted bid 为 touch，再叠加方向不利的 impact proxy；spread 与 impact 已进入成交价，只做相对 mid 的归因，绝不再次扣现金；
- fee 按纸面成交名义金额独立扣一次；tick/lot/minimum 约束尚未执行的成交只标 `PAPER_MODELED_ARITHMETIC`，不能称 venue 可成交；
- HYPE 永续 funding scheduler 必须用官方 history 严格证明查询结果跨过目标窗口前后边界，枚举 history 返回的窗口内结算点，按每点有效纸面仓位入账，并绑定事前冻结的 closed-15m MARK proxy、rate/MARK raw SHA 与覆盖窗口；全部成立才可标 `COMPLETE`。单点、截断、边界不足、遗漏入账点或缺状态均为 `PARTIAL/UNKNOWN`，完整成本后净值保持 `UNKNOWN`，不得写零或 `NOT_APPLICABLE`；
- LINEAR_PERP 的 borrow 与全额 CASH_SPOT 的 funding/borrow 当前为 `NOT_APPLICABLE`；若以后支持保证金现货，必须先新增独立资产负债合同；
- 未校准 impact、模型 fee 和 paper fill 均不得称为真实 impact、真实费率或真实成交；
- SNDKx spot 的 funding 为 N/A，borrow/short availability 无账户时为 `UNKNOWN`；
- reference touch、paper fill 和 actual fill 始终三分；
- 账户每次转换后从 append-only ledger 重放现金、占用、平均成本、已实现 P&L 与 fee/funding/borrow；估值投影再以显式 MARK 计算未实现 P&L、净值、总敞口和有效杠杆；
- 回撤只由初始净值、耐久账户版本和已观测 MARK 点计算，标为“观测点最大回撤下界”；缺同步权益曲线时组合回撤为 `UNKNOWN`；
- 清算缓冲只有带独立参数集 ID 的显式维护保证金率、档位扣减和清算费预留齐备时才输出模型值；产品乘数仍必须 raw-bound，风险参数只标 `MODELED_EXPLICIT_PARAMETERS`；否则 `UNKNOWN`，且绝不冒充交易所强平价；
- 工作台同时输出 `equity_before_unknown_costs` 与覆盖完整时的 `complete_equity`；真实执行成本效果继续为 `NOT_EVALUATED`。

## 8. Agent 连续运行与注意力 runtime

交易 Agent 自己选择：

- `CONTINUE_NOW`：近端仍值得连续观察；每轮必须绑定新 cursor 或声明无新事实，并有 `continue_until`；
- `WAKE_AFTER`：登记最早时间和最晚有效时间；
- `RELEASE`：释放高强度观察，但必须给有限复核窗；
- `OTHER`：说明特殊安排。

1–5 分钟和 5–10 分钟只作为 Agent 的大致表达，不写成系统市场阈值。系统不判断“是否接近形态”，只负责到达 Agent 已选时间。

派发状态：

```text
PREPARED
→ WAITING
→ DISPATCHED
→ ACKNOWLEDGED
→ COMPLETED

or DEFERRED / EXPIRED / NEEDS_EXTERNAL_REACTIVATION
```

Goal 是持续目标容器，不是已证明的精确定时器。continuity checkpoint 只在外部 runner 到达 base slot 或 Agent attention window 时记录 scheduled/observed、terminal attempt、owner heads 与继续/重开裁决；recovery probe 只比较故障前后 heads 和禁止重复副作用。二者都不是 runner，不能自行等待、派发或唤醒。若 Goal/应用不再 active，只保留耐久请求并报告 `NEEDS_EXTERNAL_REACTIVATION`；当前没有权威 run-close API，finalization 明示 `UNKNOWN_RUN_CLOSURE_API_UNAVAILABLE`。

运行评价必须区分：Agent 选时/提交错误、系统硬门拒绝、系统派发延迟、物理 Agent 恢复失败和数据延迟；不再存在“监控审批交易”这一合法阶段。

## 9. 结果驱动的调整政策

前向纸面样本暴露不足时，一次只修改一个 owner，使用新合同/策略版本，不回填旧决策：

| 观察 | 首要调整 owner | 优先检查 | 不应同时改动 |
|---|---|---|---|
| instrument、时间或数据错 | source/admission | 身份、PIT、staleness、gap、单位 | 市场理论和仓位政策 |
| Agent 按时请求但恢复迟到 | attention/runtime | ledger、earliest due、dispatch、ACK、资源 | Agent 市场时间判断 |
| 恢复及时但 Agent 过早/过晚 | Agent attention policy | event clock、复核窗、退出条件 | deterministic scheduler |
| 路径正确但动作差 | Agent action policy | 合法动作比较、WAIT机会成本、激活条件 | 状态识别标签 |
| 动作正确但风险过大/过小 | position policy | tranche、预算、delta、保护、reentry | fill 模型 |
| 限价未成交或纸面收益过优 | paper execution model | BBO、穿越、流动性、fee/spread/impact | 市场方向理论 |
| 状态/方向反复错误 | market cognition/hypothesis | 状态、证据关系、竞争假说、证伪 | runtime 与账务 |
| P&L 对不上 | paper ledger/reconcile | command→order→fill→account 重放 | Agent 原文和评价标准 |

修订优先级固定为：先真实性/PIT与账务，再 runtime/attention 传递，再 fill/成本，随后动作与仓位，最后才修订市场理论。否则无法判断收益变化来自能力还是基础设施误差。

十四个评价维度分别保留：state、direction、path、level、timing、mechanism/actor、action、position、transition、reference execution、actual execution、risk、opportunity/churn、attention。当前 actual execution 始终 `NOT_APPLICABLE_NOT_AUTHORIZED`。

## 10. 三阶段最小开发

### 前置门：已通过的工作区隔离

用户已批准从计划进入本地实现，当前门状态为：

1. 原 checkout 先形成基线提交 `421f4ad324fa8d23ca474f34e547f73ad3c83f1d`；
2. R4 的实现摘要与 V3.3.1 理论摘要在提交前后保持不变；
3. V3.3.2 只在 sibling worktree 与 `codex/v3.3.2-system-development` 分支修改；
4. V3.3.2 使用新的 theory/runtime contract identity 和临时运行根；
5. 原 checkout 不切分支、不载入新模块、不写入 V3.3.2 工件。

因此 Phase 1/2 的离线实现已获准；用户随后独立授权单 HYPE 公开采集与本地 paper。该后续授权不回写冻结理论，也不扩大到 testnet/live、私有凭据、外部订单或资金。

### Phase 1：目标资产数据准入竖切（HYPE 离线竖切已实现）

当前结果：同一主 `FileRawCaptureStore/MarketDataPort` 已能把预先封存的 HYPE raw 生成合法 `AssetDataSlice/InputSnapshot`；显式 opt-in composition 可在缺 raw 时使用现有公共 HTTP transport 采集一次并随即从同一 store replay。默认输入与 Outcome 都不联网。SNDK/SNDKx 只完成严格身份分离，未准入行情 profile；持续 cadence/scheduler 尚未实现或运行。

实施顺序：

1. 冻结 `InstrumentIdentityV1`、`SourceContractV1`、`CaptureRefV1`、`AssetDataSliceV1`、`SharedContextRefV1`；
2. 从本轮 sealed HYPE raw 建立严格 parser/admission：显式 instrument、`confirm=1`、cutoff、event/receipt time、freshness、contract/coin/USD 单位与 typed `UNKNOWN`；
3. 给现有 raw sink 建立统一 `SourceAdapter`，完成 HYPE/OKX HTTP → `MarketDataPort/InputSnapshot` 单一竖切；
4. 增加从 sealed raw 到规范 observation 的正式 replay use case，并要求 raw-only crash window 显式为 `INCOMPLETE`；
5. 加入 HYPE 可选增强；缺失、过期和 provider 空窗不得变零；
6. 由本轮 raw 建立 `SNDK underlying → SNDKx product → Kraken SNDKx/USD spot` 与独立 `OKX SNDK-USDT-SWAP` 的身份图；
7. 查明 OKX derivative 的官方指数/underlying 合同；无法绑定则返回 `NOT_ADMITTED_IDENTITY_UNBOUND`，不得因行情可取而跳过；
8. 把共享宏观事实作为一个 versioned ref 接入两个 asset slice；
9. 修复 OKX WSS `provider_code` 契约缺陷，但持续 WSS 与 sequence state machine 不阻塞离线 HTTP 闭环；
10. 在 focused-test catalog 登记新的局部 target。

Mocks/fixtures：`FakeCatalog`、`FakeTransport`、`FixedClock`、`TempRawSink`、HYPE 正常/增强缺失、SNDK 身份/basis 不明、provider 错误与 stream gap。

最小测试：

- instrument/market/quote/settle 错配失败；
- future、late、stale 与 `confirm=0` K 线不冒充当前或 closed bar；
- raw SHA、大小、`available_at` 和 observation 绑定；
- provider error、重复 JSON key、sequence gap；
- 缺失增强保持 `UNKNOWN` 而非零；
- asset profile 不得隐式回退 BTC；
- HTTP provider code 与 WSS channel/event error 分开，成功 WSS 不再被 `provider_code` 误杀；
- raw-only capture 的完整性与完成性分开，正式 replay 两次输出相同；
- SNDK multiplier raw/scaled 往返一致；
- alias 未绑定 venue/market type 时返回 `AMBIGUOUS_ALIAS/NOT_ADMITTED`；
- V3.3.1/R4 零写入。

验收：同一组 raw fixture 两次解析产生相同规范结果；HYPE core profile admitted；SNDK 要么完成严格准入，要么提供精确的单一阻塞状态。没有目标资产 profile 不得进入下一阶段的公开前向运行。

回滚：关闭 V3.3.2 data-profile composition，移除新 adapter 接线；V3.3.1 route 原样可用。raw 证据保留，不双写、不改写。

### Phase 2：Agent-owned attention、paper 与能力证据基础（已实现待提交）

当前结果：在原有隔离账户、七类命令、保守成交、估值和账本之上，已补齐 create-once experiment policy、精确 paper context、同一 physical Agent task 的 paper intent/attention sidecar、commandless WAIT/HOLD/WATCH、跨 cycle prior decision/intent、五类 outcome 前分项评价、严格 funding scheduler 与被动 continuity/recovery 证据。SNDK 因 profile 未准入而拒绝开户及命令；所有外部订单通道仍不存在。deterministic fixtures 只证明合同与重放，真实 Agent transport 尚未实证。

实施顺序：

1. 冻结 `AgentRegistryV1`、Attention 三合同、`PaperCommandV1`、`OrderTruthV1`、`FillEventV1`、`PaperAccountVersionV1`；
2. 实现 append-only attention repository 与 dispatch CAS；
3. 实现按 admitted instrument 建立的隔离 paper subaccount 与 ledger；
4. 实现七种命令、机械 TP/SL、版本冲突和重放；
5. 将同一 bar、无报价、流动性不足等情况映射为明确 unresolved；
6. 用 scripted Agent 验证 monitor 不修改原文、仓位或时间；
7. 建立最小 CLI/JSON 只读投影；
8. 冻结 singleton/24h experiment policy 与 HYPE paper 风险边界；
9. 接入精确 paper context、Agent-owned intent/attention sidecar 与 commandless intent；
10. 建立市场/假说/交易/仓位/注意力的 outcome 前分项评价；
11. 实现严格 funding scheduler 与被动 continuity/recovery 证据；
12. 基础提交 `9137738` 后，先提交可信 assessor 与 E0 create-once 证据门，再用真实 native Agent transport 运行单项 pilots。

Mocks：`FakeClock`、`FakeDispatcher`、`ScriptedAgentPort`、`FakeQuoteSlice`、临时 Repository、固定 fee/funding model。

最小测试：

- request exactly-once、supersede、expire、ACK 和 generation+1 恢复；
- HYPE/SNDK 上下文不串线；HYPE 账户/订单/cursor 可重放，SNDK 未准入时开户失败关闭；
- command 幂等、account version conflict 和余额不足；
- order 全状态、cancel/fill 竞争、reduce-only；
- same-bar conflict、stale/no quote、partial/unresolved；
- funding/fee/spread/impact 记账、平均成本、MARK 估值、观测点回撤和清算缓冲 UNKNOWN 门；
- 成交价已经包含 spread/impact，现金不得二次扣除；funding 缺严格 history 前后边界、任一点账本或 frozen closed-15m proxy 时不得伪造完整成本后净值；
- singleton policy、同一 physical task sidecar、上一 cycle intent/decision 与至少两个新 cycle 的仓位连续性绑定；
- pre-outcome assessment 只能引用精确 UTF-8 span 与 owner heads，不能输出预测/泛化/盈利结论；
- continuity/recovery hash-chain、Agent attention slot、禁止重复 Agent/command 与污染后重开；
- 崩溃点重启重放后 ledger/account 一致；
- monitor 改写 Agent 字段必须失败；
- UI projection 不能写任何 owner 数据。

验收：离线合同和 owner 重放通过后，仍必须由真实 native Agent 在独立 run 中完成 transport/data/system/recovery/E0 与五类 singleton pilots；fixture 不能替代这一门。未准入 SNDK 不产生账户事实；所有外部订单通道不存在或失败关闭。

回滚：关闭 attention/paper composition；保留 append-only 工件用于诊断；五工件与 raw core 不回滚。

### Phase 3：真实 Agent 单项门、对照与 24 小时连续批次

HYPE 公开数据与本地 paper 已获独立授权，但必须按门推进；SNDK profile 未准入前不参加。每个 capability pilot 使用独立 singleton policy/run，不把系统事实和 Agent 语义混为一个结论。

执行门：

1. 提交可恢复系统基线；
2. 用真实 native Agent transport 分别完成 DATA_ADMISSION、SYSTEM_EXECUTION、RECOVERY_REPLAY 与 E0 Outcome→Review 运行事实；DATA/SYSTEM 不做语义评分；
3. 分别运行 MARKET_ANALYSIS、HYPOTHESIS_GENERATION、TRADING_DECISION、POSITION_MANAGEMENT 与 ATTENTION_SCHEDULING 的 outcome 前评价；仓位至少两个新 cycle，且绑定同账户、同 Agent、同 episode 与上一 intent；
4. 问题只在所属 owner 修复并重测，不能修改冻结 theory/criteria 适配结果；
5. 补齐 ordered future path 与事前 `STATIC_NO_TRANSITION`；无法区分的区间保持 `CENSORED`，缺结构化 entry/size/stop/expiry 的 decision 为 `NOT_EVALUATED`；
6. 全部门通过后冻结新的 86,400 秒 policy/run/account/clock，才启动 24 小时综合批次。

24 小时批次按绝对 base slot 与 Agent 自选 attention window 记录 terminal attempt、owner heads 和 paper facts。身份/PIT/未来泄漏、事实链破坏、未授权副作用、重复 Agent/command、错过 attention window 或无法消除的 dispatch 歧义会关闭旧批次并重开；旧 raw/Agent 原文/ledger 保留，但不得与新批次拼接。可选数据缺失、合法 WAIT 或可重放的同 transition 恢复则保留事实后继续。

本阶段仍不能声明真实成交、真实 spread/impact/funding/borrow 效果、预测优势、泛化、盈利、最优路径或生产可用。continuity checkpoint 只提供证据，不承担 runner；权威 run close 不可用时 finalization 保持 `UNKNOWN`。

回滚：停止新采集、monitor 和 paper command intake；保留 raw、Agent 原文、sidecar、评价、continuity 与 ledger；不改写或删除被污染的旧批次。

## 11. 高效率执行顺序与并发

关键路径：

```text
提交稳定基线
→ 真实 Agent transport + DATA/SYSTEM/recovery/E0
→ 五类 singleton 语义能力 pilots
→ ordered path + STATIC_NO_TRANSITION
→ 冻结并启动 24 小时 HYPE 综合批次
```

只有合同冻结后才并行：

- 互不共享 run 的 singleton pilots 可并行；
- 同一真实 Agent task、账户或 continuity run 不得并行写入；
- ordered path/comparator 必须等语义 pilots 暴露实际 decision 形态后再补，不反向改写样本。

每个阶段只实现该阶段消费者所需的数据族和命令。完整70来源、复杂 UI、共享资本、更多资产和精细 impact 模型均需由前向证据证明必要后再立项。

## 12. 测试与证据门

实施时在 `tests/targets.json` 增加简单显式映射，建议局部 target：

| target | owning 范围 | 预算 |
|---|---|---|
| `v332-data-contracts` | identity/source/slice 纯合同 | `<2 min` |
| `v332-hype-data` | HYPE adapter + direct consumer | `<2 min` |
| `v332-sndkx-data` | SNDK identity/multiplier/venue adapter | `<2 min` |
| `v332-attention` | request/dispatch/recovery | `<2 min` |
| `v332-paper-ledger` | order/fill/account/reconcile | `<5 min` |
| `v332-capability-evaluation` | market/hypothesis/trading/position/attention pre-outcome binding | `<2 min` |
| `v332-funding-scheduler` | history boundary、逐点账本与 coverage replay | `<2 min` |
| `v332-continuity` | base/attention slots、owner heads、recovery probe | `<2 min` |
| `v332-operational-evaluation` | runtime/run-binding/policy/artifact/input+Outcome raw facts | `<2 min` |
| `v332-offline-e2e` | 唯一双 Agent 离线闭环 | `<10 min` |

规则：

- 改哪个模块，只运行 owning tests 与直接消费者；
- HTTP/WSS 真实 preflight 与离线测试分开，不能作为代码回归反复调用；
- 同一 source 只走一条主路线和一个预先认可备选；
- mock PASS 只证明状态机和接口，不证明真实来源可用；
- live preflight 只证明该时点取得 raw，不证明历史完整、预测有效或持续稳定；
- paper E2E 只证明行为记录与账务闭环，不证明盈利；
- 当前本文与 README 变更只做结构、链接、`git diff --check` 和变更范围检查，不运行业务 suite。

## 13. 迁移、兼容与退出

现有 `v3.3.2/external_data_interface` 的定位改为“来源合同迁移源 + 诊断 CLI”，不是未来 primary runtime。

迁移规则：

1. 复用 `SourceDefinition`、access/readiness、claim ceiling、白名单 builder 和严格 normalizer；
2. 新 adapter 改接现有 `FileRawCaptureStore` 与 `MarketDataPort`；
3. 历史 capture 如需使用，只经单向只读 import adapter 做完整性和 PIT 准入；
4. 新 capture 不再双写外置 store 和主 store；
5. primary route 覆盖 HYPE/SNDK profile 后，外置 CLI 只保留必要诊断或在另行批准后归档；
6. 不删除用户既有 raw、测试或历史工件，不做无批准的破坏性清理。

V3.3.1 兼容策略：新合同使用 V3.3.2 identity 和 composition flag；旧 R4 不导入新模块，不读取新 store，不改变旧结果。完成迁移后也不把 V3.3.2 规则回填到 V3.3.1。

## 14. 已知未知与停止线

| 项目 | 当前状态 | 停止/处理 |
|---|---|---|
| R4 与 V3.3.2 路径隔离 | `ISOLATED_WORKTREE_CONFIRMED` | 原 checkout 保持不变；新开发只在 sibling worktree |
| HYPE 目标源当前 raw | `OFFLINE_PROFILE_ADMITTED / LIVE_PREFLIGHT_OBSERVED / PUBLIC_COLLECTION_AUTHORIZED_NOT_RUN` | sealed raw 已通过 closed-bar、单位、freshness 与强身份准入；显式 opt-in 采集已授权但尚未用于本轮 pilot，持续 cadence 未证明 |
| 当前主机 WSS 稳定性 | `FAILED_IN_CURRENT_BOUNDED_CHECK` | Phase 1 不依赖；修复本地误判后才允许再做一次有限资格检查 |
| SNDK venue 产品 | `MULTIPLE_PRODUCTS_DISCOVERED` | OKX SNDK swap 与 Kraken SNDKx/USD 分离建模；Bybit SNDKUSDT Spot 当前未发现 |
| SNDK 正股免费实时 BBO/逐笔/L2 | `UNAVAILABLE_UNDER_CURRENT_SCOPE` | 保持 UNKNOWN，不以网页/昨收替代 |
| SNDKx 实时 tracking basis | `UNKNOWN` | Kraken行情、正股实时 reference、quote换算、multiplier 与时间未闭合不计算 |
| 纸面 spread/impact/fee/carry 归因 | `IMPLEMENTED_REPLAYABLE` | spread/impact 已进入纸面成交价；fee/carry 各扣一次；覆盖不足保持 UNKNOWN |
| funding coverage | `STRICT_SCHEDULER_IMPLEMENTED_NOT_FORWARD_EVALUATED` | 只有 history 前后边界、history 返回的窗口内结算点、有效仓位逐点账本与 frozen closed-15m proxy 全部成立才 COMPLETE |
| 真实 spread/impact/fill/funding/borrow/account fee 效果 | `UNKNOWN/NOT_EVALUATED` | 尚无前向或账户成交样本；paper 模型不冒充真实 |
| 未实现 P&L、净值、有效杠杆与回撤 | `IMPLEMENTED_FOR_EXPLICIT_MARK` | 缺 MARK、成本覆盖或同步权益曲线时相应结果为 UNKNOWN |
| 清算缓冲 | `MODELED_WHEN_PARAMETERS_EXPLICIT` | 缺维护保证金率/扣减/清算费预留时 UNKNOWN；不输出交易所强平价 |
| 主 `MarketDataPort/InputSnapshot` 接线 | `IMPLEMENTED_FOR_PRESEALED_AND_EXPLICIT_OPT_IN_HYPE` | 默认不会联网；持续采样/下一轮调度未实现；外置原型不作为主路 |
| 完全 idle 后自动唤醒 | `NOT_PROVEN` | 耐久记录并显示 external reactivation |
| 真实 native Agent transport 与五类能力 | `IMPLEMENTED_CONTRACTS_NOT_RUN` | 先分别做 DATA/SYSTEM/recovery/E0 事实门，再做五类 singleton pre-outcome pilots |
| continuity/recovery | `PASSIVE_EVIDENCE_IMPLEMENTED_24H_NOT_STARTED` | 不是 runner；错过 attention 或事实链污染则重开，run close API 缺失保持 UNKNOWN |
| Agent 能否稳定找到最优路径 | `NOT_EVALUATED` | 只能由后续前瞻多维样本检验 |
| 仓位政策是否改善收益/回撤 | `NOT_EVALUATED` | 先补 ordered path 与 `STATIC_NO_TRANSITION`，再按 decision point、一次一项政策比较 |
| E0 operational evaluation | `IMPLEMENTED_RUNTIME_BOUND_NO_SCORE` | 仅经 runtime 与 raw 重放确认的 cycle/终点事实；paper/attention、path/comparator 与效果保持 NOT_EVALUATED |

出现下列任一情况即停止扩展：

- R4/Primary 路径冲突；
- 两条合法数据路线均失败；
- instrument、PIT、raw 或账户版本无法确认；
- 为继续工作需要账户、key、付费许可、地区绕过或外部订单；
- 需要复制第二套 core 才能前进；
- 两种合理局部实现连续失败且下一步会扩大为新平台。

## 15. 用户审查后的唯一推荐动作

当前唯一推荐动作是先提交可恢复系统基线，再按冻结顺序运行真实 Agent transport/data/system/recovery/E0；通过后分别运行五类语义能力 pilots，随后补 ordered path 与 `STATIC_NO_TRANSITION`，最后才冻结并启动 24 小时综合批次。发现问题只修所属 owner 并复测；污染连续性则保留旧批次后重开。

这些步骤只产生系统事实、绑定样本的能力证据和本地 paper 记录，不证明预测、泛化、盈利、真实成本或最优路径。SNDK 在产品/basis 未闭合前不参加；testnet/live、私有账户、凭据、外部订单和资金继续不授权。
