# Agent Trade Emotion

> **2026-08-08 当前研究入口：**先读 [当前需求记录](./requirements/2026-07-30-theory-paper-practice.md)、[V3.2 动态进攻理论](./CURRENT_RESEARCH_THEORY_v3_2_DYNAMIC_AGGRESSIVE.md) 和 [V3.2 系统/实验设计](./V3_2_SYSTEM_AND_EXPERIMENT_DESIGN_2026-08-07.md)。V3.2.1 的三档支持、typed 混沌、全局 reentry 防磨损、hot-path 优化及 2026-08-08 治理合同已进入本地主路径；提交前 V3.2 回归 `502/502`、Theory Paper V2 全量回归 `1187/1187` 均通过。当前工作仍处于最终字节复核、显式提交与 exact-commit replay 边界。旧 V1、seen-V1、s3、E0/E0B 不恢复；失败的 V3.1 run 保持只读。V3.2 qualification、authority 和目标实验尚未启动，市场有效性仍未知，paper/live、账户、订单、凭据和资金权限仍为零。`CURRENT_SYSTEM_STATUS.md` 只代表 2026-08-01 的机器与证据快照。

下文保留了 [核心理论](./CORE_TRADING_THEORY.md)、[总计划与动态治理](./PROGRAM_GOVERNANCE.md)、[四层系统架构](./SYSTEM_ARCHITECTURE.md) 与 [系统路线图](./SYSTEM_DESIGN_ROADMAP.md) 的历史实现索引；它们不再覆盖上述当前 V3.2.1 边界，也不能作为继续扩张平台、集群或协议的授权。

2026-08-01 的机械状态快照见 [CURRENT_SYSTEM_STATUS.md](./CURRENT_SYSTEM_STATUS.md)，此前版本化边界见 [WORKSPACE_CHECKPOINT_2026-07-31.md](./WORKSPACE_CHECKPOINT_2026-07-31.md)，机器可验证覆盖层是 [current_system_status.v1.json](./config/current_system_status.v1.json)。历史 challenger、审计、gate 和终态文件保留其当时语义；若文件头与后续决策不同，以覆盖层所绑定的后续精确 gate 解释为准。

当前实现默认 **paper/research only**：不包含交易所私钥、不发起真实交易、也不把模拟结果表述为盈利或实盘证据。

发布结论必须绑定版本化 commit、通过当前机器状态验证和完整测试套件；实时工作区或旧测试数字不能单独作为发布证据。即使全部本地测试通过，也只证明对应契约和机械路径，不能替代市场、预测、盈利或实盘验证。

以下历史诊断与 RSI 说明属于旧 hash-bound 研究域；其终态守卫和权限边界继续有效，但不代表独立的新理论 paper 实践通道。当前历史诊断治理态为 `FEB2025_TERMINAL_WAIT_DATA_NOT_SCORED`，发布依据是版本化的 [Sol A2F1 裁决](./config/sol_decision.s0-009-r1-acquisition-gap-censoring.a2f1.json) 与 [A3E1 terminal guard](./config/s0_009_february_terminal_seen_guard.a3e1.json)；被 Git 忽略的 `.runtime/` 记录只是本机操作证据，不是发布链接。一次受 guard 约束的 February 获取已完成，但 `2025-02-26` 的官方 `bookDepth` 出现 23 分钟内部空档，冻结 60 秒门拒绝 builder；February 因此为 `SEEN` 且独立角色永久消费，未生成 input receipt、fresh report 或评分。当前为 `HOLD_BEFORE_ANY_NEW_ACQUISITION_OR_SCORING`；该旧治理域的 G2、paper、部署和交易仍未授权。January 的 A3 只读事实为 3 个 bookDepth gap、1 个受影响 `FIT` row；这只使旧产物不可原样复用。March 未读未授权。Sol 阶段审查与 P0-RSI-01 静态契约验收已 PASS，历史核心理论 v2.0 的 `RSI-MTF-DRL-PM v0.2` 为 `P0-RSI-01_PASS / E0 / SYNTHETIC_PRIMITIVES_ONLY`，不代表市场有效或 contract 已冻结。[contract](./config/rsi_mtf_drl_pm.research_contract.v0_2.json) 的物理历史字段仍为 `REVIEW_READY / E0 / REJECT_FREEZE`，strategy binding `ABSENT_BY_DESIGN`，digest `38d572453045016bbdc314d184f9be87a608ec8bc36aabaf92d8c0ce742201e5`；后续 [Route B](./config/rsi_mtf_drl_pm.route_b_decision.v0_2_2.json) 状态是 `SOL_ROUTE_B_ADOPTED / AUTHORITY_BUNDLE_CONTRACT_DRAFTING`，原 Direct AST 为 `HISTORICAL_REWORK_NON_AUTHORITY`。两者是历史物理字段与后续路线裁决，不能相互替代。v0.2.2 的旧 Core 绑定通过冻结 archive 在隔离 workspace 复现，不再错误指向当前 v2.1 根文档。

旧证据线的后续状态也已封存：HAR1R4 聚合结果为 `FAILURE`（source contract mismatch、terms D0 denied、无法律结论）；HAR1R5 只授权静态 gate，不授权网络、activation、data、backtest 或 trading。原 active G1 冻结计划已经进入 `TERMINAL_WAIT_DATA_PLAN_UNREACHABLE`；它不能再被描述为“首 slot 尚未开始”或仍在运行，也不能通过回填、降门或工作区覆盖恢复。

## 已实现的 P0 基础

- 不可变 `raw_capture` 与独立 append-only `availability_record`；
- 冻结 Source Registry；每次前瞻 collection 绑定来源 ID、schema 版本、配置摘要和首个原始 payload 哈希；
- 历史上曾冻结 7 天/28 slot 的 G1 前瞻计划、采集代码摘要和资源预算并启用 LaunchAgent；该精确计划现已数学不可达并进入 `TERMINAL_WAIT_DATA_PLAN_UNREACHABLE`，只可保留，不得回填或覆盖；
- 冻结 G1 v1、episode v2、状态分类器 v1；protocol v1 已由 v2 lineage guard 废止，v2 draft/role admission 与 context 证据链已实现，但若要继续旧研究线，必须由新的独立权限建立真实 future plan、G1 PASS report 和 exact bindings；当前不存在可从终态旧计划继承的 G1 权限；
- 冻结账户遥测契约；约束未来 paper/Testnet 的订单确认、逐笔成交、资金费结算、账户快照、费用字段和恢复对账，不含账户连接或下单能力；
- `ACTUAL` / `RECONSTRUCTED` 点时可用性边界；
- Binance 风格 snapshot + diff-depth 重建与 gap fail-closed；
- 原始分段封存/checksum、确定性 replay、质量标记、五因子代理与 episode 状态机；
- receipt-verified compressed cold replay 与非破坏性 retirement plan；实际 hot retirement 永久 fail-closed，同盘 cold sidecar 不是灾备；
- 公共 Binance 数据运输层、REST snapshot 协调、动作级 competing-risk 标签、purged walk-forward 与基线多分类研究；
- 显式拆分 fee、spread、条件滑点、funding、尾部成本的正常/压力 EV 复算；
- 模型 artifact 的来源新鲜度、缺失策略与 fallback 契约；
- 冻结研究协议的 G1、Source Registry、paper Risk Gate Profile、状态分类器摘要、每状态样本下限与一次性最终 holdout 绑定；
- marketable-limit IOC paper fill、显式 reduce-only 退出、敞口/保护数量随退出收敛、冻结的原因级 paper Risk Gate Profile 与只读账户快照对账骨架；
- 本地 paper 已实现 PnL 的 UTC 日损失与 session 回撤 gate；触发后停止新增风险并留下审计原因，未实现 PnL 和账户级真值不被伪造；
- 可选的本地 paper OMS 哈希链审计轨迹：记录意图、拒绝/确认、成交、保护、对账、HALT 与终态，写完后可只读校验；
- 可从封存 `exchangeInfo` 派生 tick、lot 与最小名义规则，并在启用规则的 paper OMS 中记录具体拒绝原因；
- 合成端到端演示与定向测试。

## 快速开始

```bash
python3.12 -m unittest discover -s tests -v
python3.12 -m trade_system demo --data-dir .runtime/demo
python3.12 -m trade_system verify --data-dir .runtime/demo
python3.12 -m trade_system coverage --data-dir .runtime/demo
python3.12 -m trade_system validate-protocol --protocol config/research_protocol.v2.draft.json
python3.12 -m trade_system validate-account-telemetry-contract
```

## 已终止的新理论 V1 纸面实践与 V2 离线后继

V1 曾是一条与旧 E0 治理域隔离的本地实验通道，但已由用户终止且未达到验收标准。`cycle-0025` 只有冻结分析、没有决策；automation-2 保持暂停，不得再运行 `theory-paper-cycle` 或 `theory-paper-submit`。它不包含账户连接、凭据或真实下单能力。

六个分析对象是 `SNDKUSDT`、`MUUSDT`、`BTCUSDT`、`ETHUSDT`、`SOLUSDT`、`HYPEUSDT`。其中 `SNDKUSDT` 与 `MUUSDT` 按股票永续衍生品处理，不冒充 Nasdaq 现货或股票所有权。

V1 历史方法、初始仓位和复盘规则见 [THEORY_PAPER_AGENT_GUIDE.md](./THEORY_PAPER_AGENT_GUIDE.md)，冻结参数见 [theory_paper_experiment.v1.json](./config/theory_paper_experiment.v1.json)。它们是只读历史输入，不是当前运行指令。

```bash
python3.12 -m trade_system.cli theory-paper-status \
  --run-dir .runtime/theory-paper-v1/current
```

历史 Theory Agent V2 曾把路径生成、挑战和选择拆给三个 Agent 角色；该集群路线现已退出主线，仍仅为 `E0_OFFLINE_COUNTERFACTUAL`、`external_execution_authority=NONE_E0`，且显式拒绝 paper/live dispatch。随后失败的 seen-V1/continuous 决策应用、CLI 和专用测试已经退役；九份冻结配置与历史 artifact 只用于核对失败事实，不能在当前代码树中启动策略。当前边界和裁决以 [需求记录](./requirements/2026-07-30-theory-paper-practice.md) 为准。

第一轮只读回放只能精确识别 A 组；B–I 缺少事前 V2 状态与完整候选流，因此终局为 `INCONCLUSIVE_NO_ADVANCE`，第二轮与 101% 初始成本实验未创建。原生 Codex practical 拓扑实验已冻结，权威 run 与历史规则见 [HANDOFF.md](./agent-cluster/experiments/native-codex-e0-20260731/HANDOFF.md)。它不是当前下一步；只有用户重新明确授权 E0 时，才可按其合同创建新的显式运行 ID：

```bash
python3.12 -m trade_system.theory_paper_v2.presentation.cli \
  --offline-run-id <new-explicit-immutable-run-id>
```

每小时历史决策、市场快照、新闻元数据、成交、组合状态和哈希链仍保存在被 Git 忽略的 `.runtime/`。连续数据缺失时，严格流动性韧性 `R` 必须保持 `UNKNOWN`，不能由单次订单簿快照补造。

标签和成本压力必须以新的派生产物作为输入；`NO_FILL` 与删失样本不会被伪造成 `TIMEOUT` 参与训练。action 中若已有 `state_id` 会被保留作审计，但冻结研究以随后由预声明分类器从 label features 派生的 state-bound artifact 为准：

```bash
python3 -m trade_system label-actions --actions actions.ndjson --features artifacts/features.ndjson --output artifacts/labels.ndjson
python3 -m trade_system research-baseline --input artifacts/labels.ndjson --folds 3 --embargo-seconds 60
python3 -m trade_system cost-pressure --input config/cost_pressure.example.json
```

状态分类器自身必须是一个独立、冻结且可摘要校验的 artifact；不能用研究结果回填状态。先从 [state_classifier.frozen.template.json](/Users/wt/Documents/agent-trade-emotion/config/state_classifier.frozen.template.json) 创建版本化规则，核验后再从原 label artifact 派生一个新的、分类器绑定的 artifact：

```bash
python3 -m trade_system validate-state-classifier --classifier config/state_classifier.v1.json
python3 -m trade_system assign-states \
  --input artifacts/labels.ndjson \
  --classifier config/state_classifier.v1.json \
  --output artifacts/labels.with-state.v1.ndjson
```

旧的 [research_protocol.preregistered.v1.json](/Users/wt/Documents/agent-trade-emotion/config/research_protocol.preregistered.v1.json) 与语义含混的 [research_protocol_supersession.v1.json](/Users/wt/Documents/agent-trade-emotion/config/research_protocol_supersession.v1.json) 都保留为历史证据；唯一有效的是 [research_protocol_supersession.v2.json](/Users/wt/Documents/agent-trade-emotion/config/research_protocol_supersession.v2.json)，它以 `superseded_before_g1_pass=true` 无歧义废止 v1。finalizer 必须显式读取 v2 guard，且会拒绝 v1，不能通过省略 guard 绕过。当前 [research_protocol.v2.draft.json](/Users/wt/Documents/agent-trade-emotion/config/research_protocol.v2.draft.json) 仅为 S0 schema draft，已经绑定 episode policy v2，但 development/holdout collection、组件软件摘要和质量契约仍以 `REQUIRED:` 显式保留，因此它不是 `PREREGISTERED_PENDING_G1`、不能 finalise、不能运行研究或授权交易。

v2 的 `H-001` 至 `H-004` 只对应核心理论中的吸收—响应链、R 相对 D 的增量、D×L 状态交互、以及“强平+OI 收缩须由 R 改善确认”四个可证伪机制；成本、压力/集中度与最终 holdout 是独立 gate，不会替换或重定义任何 H-ID。

```bash
python3 -m trade_system validate-protocol --protocol config/research_protocol.v2.draft.json
```

v2 成为真正 preregistration 后，finalizer 仍只能写入 verified PASS G1 report digest、`frozen_at` 与 `FROZEN_RESEARCH_PROTOCOL` 状态，并且必须使用代码固定身份和摘要的 `--supersession-guard`；自造 guard 或伪造 lineage 会拒绝。输出协议仍只允许研究，`live_trading_authorization` 固定为 `DENIED_BY_PROTOCOL`。缺失/未知/不足状态不会被合并或补齐。

当前 v2 仍未 preregister 或冻结。DEVELOPMENT/HOLDOUT role admission 已贯通至 feature/action/label/state/research admission，并绑定 closed-1s/4H context policy、role window、context artifact 与 archive receipt；但真实 future plans、合格 collection、PASS G1 report 和 exact bindings 尚不存在，因此 **不可运行冻结研究、不可打开最终 holdout**。这不是市场验证或交易许可。

冻结基线只接受 final holdout 开始前已结束标签；它会拒绝 holdout、跨界或之后的标签，避免将最终样本外数据误混入调参。仅在 release candidate 的模型、策略、成本和风险版本已冻结，并且受控账本没有其他写入者时，才可用一次性收据打开该协议的 holdout；收据绑定协议摘要、精确 labels 文件摘要和受控 registry。该命令本身不评分、更不授予交易许可：

```bash
python3 -m trade_system open-final-holdout \
  --protocol artifacts/research_protocol.v2.frozen.json \
  --labels artifacts/labels.with-state.v1.ndjson \
  --registry-dir artifacts/holdout-ledger \
  --output artifacts/final-holdout-release.v1.json \
  --confirm-release-candidate \
  --confirm-no-other-writers
python3 -m trade_system verify-final-holdout \
  --input artifacts/final-holdout-release.v1.json \
  --protocol artifacts/research_protocol.v2.frozen.json \
  --labels artifacts/labels.with-state.v1.ndjson \
  --registry-dir artifacts/holdout-ledger
```

对同一精确 labels artifact 的最终基线评分必须提供该 receipt。它只用窗口开始前已结束的行拟合、仅在 release 窗口内评分，并在成功或因覆盖不足而 `INCONCLUSIVE` 后都消耗 receipt；因此不能用同一 holdout 调参后重跑。评分报告与独立 consumption entry 共同才构成一次评估记录：

```bash
python3 -m trade_system evaluate-final-holdout \
  --input artifacts/labels.with-state.v1.ndjson \
  --protocol artifacts/research_protocol.v2.frozen.json \
  --g1-report artifacts/g1.bundle.v1.json \
  --state-classifier config/state_classifier.v1.json \
  --labels-manifest artifacts/state-labels.manifest.v1.json \
  --holdout-release artifacts/final-holdout-release.v1.json \
  --holdout-registry artifacts/holdout-ledger \
  --output artifacts/final-holdout-evaluation.v1.json
```

受控 registry 仅在其自身目录未被绕过的前提下提供一次性约束；它不是分布式信任系统，也不表示任一评分已达到 G2、可盈利或具备交易许可。

`demo` 使用固定合成数据，目的只是验证数据、重放、策略和 paper 状态链路；它不是回测，也不代表任何市场结果。

若需要保留这条合成 paper 链路的本地审计记录，可为 demo 指定一个新文件，然后只读核验其顺序、哈希链和终态。该记录不含账户凭据，也不等同于交易所签名的成交回报：

```bash
python3 -m trade_system demo --data-dir .runtime/demo-audited --paper-audit .runtime/demo-audited/paper-audit.ndjson
python3 -m trade_system audit-paper-run --input .runtime/demo-audited/paper-audit.ndjson
```

正式的 local paper run 还必须先从 [paper_run_contract.frozen.template.json](/Users/wt/Documents/agent-trade-emotion/config/paper_run_contract.frozen.template.json) 复制出一个新版本，填写模型、动作政策、风险 profile、来源注册表、状态分类器和输入证据的实际 SHA-256，再冻结为 `FROZEN_PAPER_RUN_CONTRACT`。运行开始事件的 context 必须与该契约完全相同，完成后的 audit 才能被封存为版本可追溯的 paper manifest：

```bash
python3 -m trade_system validate-paper-run-contract --contract config/paper_run_contract.v1.json
python3 -m trade_system verify-paper-run-evidence \
  --contract config/paper_run_contract.v1.json \
  --model-artifact config/model_artifact.baseline.v1.json \
  --action-policy config/research_action_policy.v1.json \
  --risk-gate-profile config/risk_gate_profile.paper.v1.json \
  --source-registry config/source_registry.v3.json \
  --state-classifier config/state_classifier.v1.json \
  --input-evidence artifacts/state-labels.v1.ndjson \
  --input-evidence-id state-labels.v1
python3 -m trade_system verify-paper-run-binding \
  --audit artifacts/paper-run.ndjson \
  --contract config/paper_run_contract.v1.json
python3 -m trade_system seal-paper-run \
  --audit artifacts/paper-run.ndjson \
  --contract config/paper_run_contract.v1.json \
  --output artifacts/paper-run.manifest.v1.json
```

`verify-paper-run-evidence` 会重新读取并哈希每个 supplied artifact，不能只相信人工写入的 contract 摘要。manifest 仍只绑定本地 audit 与版本证据，不表示测试网/交易所接受订单、账户已对账、保护单生效或达到 G3。

若纸面运行异常终止，绝不能把未封存 audit 当作已完成运行或自动恢复下单。确认进程已停止后，只能写入 fail-closed 恢复交接报告；它列出最后本地状态和待处理 client order ID，随后必须用未来只读账户快照对账。恢复命令会以非零状态退出，明确表示系统仍处于停止/对账状态：

```bash
python3 -m trade_system recover-paper-run --input .runtime/interrupted-paper.ndjson --output .runtime/paper-recovery.json --confirm-process-stopped
python3 -m trade_system verify-paper-recovery --input .runtime/paper-recovery.json --audit .runtime/interrupted-paper.ndjson
```

未来的只读 Private REST/User Stream 适配器必须先把事件写成 `normalized_account_telemetry` JSONL，再交给本地审计器；每行要绑定 `contract_id`、`contract_sha256` 和 `raw_payload_sha256`，不得包含 API key、secret、signature、listen key 或 token。审计器只验证离线 artifact 的契约和字段，绝不建立网络连接。若要比较异常 paper run 的本地预期与该 artifact 中最新 REST recovery snapshot：

```bash
python3 -m trade_system audit-account-telemetry --input artifacts/account-telemetry.ndjson
python3 -m trade_system reconcile-paper-recovery-telemetry \
  --recovery-report .runtime/paper-recovery.json \
  --paper-audit .runtime/interrupted-paper.ndjson \
  --telemetry artifacts/account-telemetry.ndjson \
  --output .runtime/paper-recovery-reconciliation.json
```

即使本地对比为 `MATCHED_MANUAL_CLEAR_REQUIRED`，命令仍以非零状态退出：这不是恢复授权，仍需满足冻结 gate 的恢复条件和人工解除要求。

本地转换器可把已脱敏的 Binance USD-M 私有事件导出转换成上述 artifact；它只接受固定的 `binance-usdm-private.v1` source envelope，并拒绝未知事件或任意凭据字段。输入每行必须是 `sanitized_private_source_event`，包含 `source_schema_version`、`source_kind`、带时区的 `local_receive_time` 与已脱敏 `payload`。当前只识别 `ORDER_TRADE_UPDATE`、`ACCOUNT_UPDATE`、单条 `FUNDING_FEE` income record，以及由 `open_orders`/`positions`/`balances` 组成的 recovery snapshot。转换器只保留必要标准字段和哈希，不会把 source payload 写进输出：

```bash
python3 -m trade_system normalize-account-telemetry \
  --input artifacts/sanitized-private-events.ndjson \
  --output artifacts/account-telemetry.ndjson
python3 -m trade_system audit-account-telemetry --input artifacts/account-telemetry.ndjson
```

`binance-usdm-private.v1` 是本地映射版本，而不是对交易所 wire schema 永久不变的声明。适配器遇到交易所字段或语义变化时必须停止并创建新的 source schema/契约版本；成功转换也只证明本地文件符合当前映射，不能证明连接完整性、账户真值或交易所接受任何订单。

M5 shadow 必须先比较同一 `event_id` 的特征；随后可比较显式的决策 artifact。每条决策均需绑定 `decision_at`、feature/model/policy/risk profile 版本，以及 `trade`、`reason`、`ev_fill`、`ev_submit`，缺失或不一致都会失败，而不是因交易方向恰好相同而放行：

```bash
python3 -m trade_system compare-shadow --offline artifacts/features.offline.ndjson --online artifacts/features.online.ndjson
python3 -m trade_system compare-shadow-decisions --offline artifacts/decisions.offline.ndjson --online artifacts/decisions.online.ndjson
```

上述比较只是本地 artifact 一致性证据，不证明前瞻时长、市场状态覆盖、账户对账或交易所执行。

## OKX 历史 L2 样本审计

下载官方 BTC 历史小样本后，先从 [okx_historical_audit.template.json](/Users/wt/Documents/agent-trade-emotion/config/okx_historical_audit.template.json) 创建版本化计划，并为每个声明日期记录实际文件路径和 schema 路径。审计器只读本地文件，写出不可覆盖报告：

```bash
python3 -m trade_system audit-okx-historical \
  --plan config/okx_historical_audit.v1.json \
  --output .runtime/okx-audit-v1.json
```

报告会显式记录缺失文件、压缩/格式、字节数、SHA-256、抽样时间覆盖和实际 bid/ask 档数；它只能支持 replay/外部机理工程，永远不会获得 Binance G2 或执行成本资格。

## Binance aggTrade 归档与前瞻重叠审计

官方 USD-M `aggTrades` 日归档可作为同一日、同一 aggregate trade ID 的**点对点对照**，但不包含完整 L2、OI 或账户执行真值。先下载官方 ZIP 与同名 `.CHECKSUM` 文件；再从 [binance_aggtrade_overlap.frozen.template.json](/Users/wt/Documents/agent-trade-emotion/config/binance_aggtrade_overlap.frozen.template.json) 创建冻结计划，绑定 exact `SEALED_CURRENT` forward collection、Source Registry、官方 ZIP/`.CHECKSUM` URL、两份本地路径、校验和与官方 CSV 列顺序：

```bash
python3 -m trade_system audit-binance-aggtrade-overlap \
  --plan config/binance_aggtrade_overlap.v1.json \
  --source-registry config/source_registry.v3.json \
  --output .runtime/binance-aggtrade-overlap-v1.json
```

审计器会拒绝未封存/摘要漂移的 collection、registry 不符、archive 与官方 `.CHECKSUM` 不符、CSV schema 不符、日期越界及同 ID 的 price/quantity/maker/time 不一致；只有至少一条 exact aggregate trade ID 一致才报告 `complete=true`。这不是全日漏数率、更不能修复断线或证明官方归档完整，仍不构成 L2 验证、G1/G2/G3、成本证据或交易授权。

## 隔离的 Binance COIN-M 历史机制实验

`run-binance-cm-historical-mechanism` 是一个与 G1/G2 证据链隔离的、只读官方 COIN-M 日归档实验。它要求 `BTCUSD_PERP` 每日 `aggTrades`、`bookDepth`、`metrics` ZIP 及各自官方 `.CHECKSUM`，逐文件验证 checksum、严格 CSV schema、日期与 symbol；任一缺失或不符即失败且不降级为部分结果。报告分别记录 archive SHA-256、CHECKSUM 文件 SHA-256、CHECKSUM 声明的 archive SHA-256、两类官方 URL，以及实验/模型源文件 SHA-256。1m K 线明确不参与特征或结果路径。

冻结 v1 固定使用 2025-01-01..28：01..21 为 development、22..28 为不调参的 locked evaluation。每五分钟的点时 row 只能使用此前成交、此前 1% 深度快照与此前 OI；D 为五分钟净主动成交量相对可见 +/-1% 深度的百分点，阈值固定为 `abs(D)>=1.5`。输出只是 H-001..003 的分方向描述性模型比较、固定 H-004 不可测、以及 10/20bps 反事实成本描述，不能声称正式 H 支持、G1/G2/G3、可成交性或交易授权：

```bash
python3 -m trade_system run-binance-cm-historical-mechanism \
  --plan config/binance_cm_historical_mechanism.v1.json \
  --input-root .runtime/historical-experiments/binance-cm-2025-01 \
  --output .runtime/historical-experiments/binance-cm-2025-01-report.v1.json
```

v1 的结论边界可由冻结 ledger 重验；它会重新绑定计划、报告、输入清单和软件摘要，并固定为 `E0-X / STOP_CURRENT_V1_ACTION`，不裁决 H-001/H-002、不开放 G2 或交易：

```bash
python3 -m trade_system verify-binance-cm-historical-ledger \
  --ledger config/binance_cm_historical_evidence_ledger.v1.json \
  --workspace-root .
```

January v4 development-test 的冻结事实是：1,022 个有效 episode 的状态集中度 0.8620 超过 0.40 上限，故为 `WAIT_DATA_COVERAGE`；candidate 两侧 log loss/Brier 均差于 D-only control，122 个 eligible episode 的 `selected_count=0`。这只是一项 E0-X 负面开发信号，不是 H/G2/市场或盈利结论。

[binance_cm_historical_diagnostic.v2.frozen_before_download.json](./config/binance_cm_historical_diagnostic.v2.frozen_before_download.json) 仅是 2025-02 诊断的事前时序/标签/选择契约。R1 的七项 P0 曾使唯一一次受 guard 获取达到 READY；该历史授权已由 [Sol A2F1](./config/sol_decision.s0-009-r1-acquisition-gap-censoring.a2f1.json) 终结：`2025-02-26` `bookDepth` 的 23 分钟内部空档触发冻结门，February 为 `SEEN`、`WAIT_DATA_NOT_SCORED` 且不得执行 builder 或 score。其他日期、重跑、fit/calibration/tuning/model rescue、G2 或交易声明均为 `SCOPE_BREACH`。

后续历史研究必须先把不重叠日期冻结为 `DEVELOPMENT`、`CALIBRATION`、`HOLDOUT`，在前两者完成建模与校准后只冻结一个 candidate，再一次性打开更晚 holdout。任何被读取的月份永久为 `SEEN`，不得调参后再次作为独立验证集。

## 前瞻公开数据采集

公开行情采集是可选依赖，且只有在明确启动命令后才会连接市场数据；它不使用账户凭据：

```bash
python3 -m pip install --user 'websockets>=12,<16'
python3 -m trade_system validate-source-registry \
  --configured-stream btcusdt@depth@100ms \
  --configured-stream btcusdt@aggTrade \
  --configured-stream btcusdt@markPrice@1s \
  --configured-stream btcusdt@forceOrder \
  --configured-stream openInterest \
  --configured-stream snapshot
python3 -m trade_system collect-public \
  --data-dir .runtime/forward \
  --connection-id forward-001 \
  --duration-seconds 3600 \
  --oi-poll-seconds 5 \
  --live-feature-output derived/live-features.ndjson
```

启动后会先缓冲 depth delta，再获取 REST snapshot 并检查 sequence 连接；同时以独立连接序列轮询公开 OI，并订阅 `forceOrder` 强平流。意外断线后会为对应物理连接创建新 ID；depth 会先失效、重新缓冲并取得新 snapshot，旧连接的 snapshot 不会覆盖新连接状态。连接、解析或 sequence 出错会保留 raw 证据；OI 或 mark-price 尚未观测到时，特征会标记缺失而非静默填零。`forceOrder` 已配置但当前窗口未收到事件时，特征标为 `liquidation_unobserved`，不能解释为强平为零；收到的事件仍标记为交易所截断观察。它不会触发交易。

采集结束后应对已停止写入的目录封存并审计；短时 smoke 只能验证采集链，不是 G1 或研究有效性证据：

```bash
python3 -m trade_system coverage --data-dir .runtime/forward
python3 -m trade_system seal-collection --data-dir .runtime/forward --collection-id forward-001 --confirm-no-other-writers
python3 -m trade_system verify --data-dir .runtime/forward
python3 -m trade_system verify-live-feature-shadow \
  --data-dir .runtime/forward \
  --collection-id forward-001 \
  --live-features .runtime/forward/derived/live-features.ndjson
```

`--live-feature-output` 是可选的 M5 观测器：它只消费已 append 的 `ACTUAL` availability record，并在 collection 通过自身数据健康检查后才把暂存文件原子发布为新的 NDJSON artifact。collection 被中断、数据不合格、写入失败或没有 feature row 时，暂存的 `.partial` 文件会保留但明确排除在 collection manifest 和 shadow 验证之外。`verify-live-feature-shadow` 要求 collection 已合格、全部相关 raw segment 已封存、当前 audit/replay digest 仍与 terminal manifest 完全一致，并同时校验 artifact 路径、SHA-256、行数、feature 版本及逐 event 的 feature、`available_at`、availability kind、episode 与 quality context；它不生成决策、不下单，也不构成 G3。

M5 的 decision artifact 也不能只是任意可比较 JSON。它必须逐行引用 exact feature artifact 中的 `event_id`，以不早于该 `ACTUAL` feature 的 `decision_at` 作出决定，并绑定模型 ID、冻结 action-policy ID 与 frozen risk profile digest。先分别核验 offline/online artifact，再执行逐项比较；任一未来泄漏、未知 feature event 或版本漂移都会失败：

```bash
python3 -m trade_system verify-shadow-decision-artifact \
  --decisions artifacts/decisions.online.v1.ndjson \
  --features artifacts/features.online.v1.ndjson \
  --model-artifact config/model_artifact.baseline.v1.json \
  --action-policy config/research_action_policy.v1.json \
  --risk-gate-profile config/risk_gate_profile.paper.v1.json
python3 -m trade_system verify-shadow-decision-artifact \
  --decisions artifacts/decisions.offline.v1.ndjson \
  --features artifacts/features.offline.v1.ndjson \
  --model-artifact config/model_artifact.baseline.v1.json \
  --action-policy config/research_action_policy.v1.json \
  --risk-gate-profile config/risk_gate_profile.paper.v1.json
python3 -m trade_system compare-shadow-decisions \
  --offline artifacts/decisions.offline.v1.ndjson \
  --online artifacts/decisions.online.v1.ndjson
```

该核验只证明输入版本、点时顺序和 decision row 的本地一致性；它不产生模型预测，不表示策略已经通过 G2，也不能代替账户对账、paper 运行契约或 G3。

每次 `collect-public` 会先验证冻结的 [source_registry.v3.json](/Users/wt/Documents/agent-trade-emotion/config/source_registry.v3.json)，再写入一个不可覆盖的 `manifests/collection/<connection-id>.json`。manifest 保留本次健康状态、连接/重连统计、解析与簿错误、audit/replay digest、已配置流、来源注册表 ID/摘要/schema 版本和每个来源的首个原始 payload 哈希。v3 按 `--metadata-poll-seconds` 周期采集 `exchangeInfo`，保存 BTCUSDT 合约状态与 filters；任一次状态不是 `TRADING`，原始证据仍会保留，但 collection 必须失败。`SIGINT`、`SIGTERM` 或 POSIX `SIGHUP` 的受控中断同样会留下 `UNQUALIFIED` 终态 manifest 并返回退出码 130，防止部分 raw 文件被误认成完成窗口；`SIGKILL` 无法被进程捕获，仍需由外部监督器标记和处置。此前已使用的 [v1](/Users/wt/Documents/agent-trade-emotion/config/source_registry.v1.json) 与 [v2](/Users/wt/Documents/agent-trade-emotion/config/source_registry.v2.json) 保持原样。注册表变更必须创建新版本；旧 collection 不会被追溯改写。只有命令输出 `QUALIFIED_SMOKE` 对应的严格条件全部满足时才返回成功；它仍不是长期数据验收。

对于希望累积日历分散度的**未来**窗口，先从 [forward_capture_plan.frozen.template.json](/Users/wt/Documents/agent-trade-emotion/config/forward_capture_plan.frozen.template.json) 建立版本化计划，填入已冻结的 source registry 摘要、互不重叠的 UTC 时段和能容纳最小时长的 `min_duration_seconds`，将 `status` 改为 `FROZEN_FORWARD_CAPTURE_PLAN`，并在启动前检查：

```bash
python3 -m trade_system validate-capture-plan --plan config/forward_capture_plan.v1.json
python3 -m trade_system collect-public \
  --data-dir .runtime/forward-planned \
  --connection-id forward-utc-01 \
  --duration-seconds 1800 \
  --capture-plan config/forward_capture_plan.v1.json \
  --capture-slot utc-01
```

采集器要求计划的冻结时间不晚于每个 slot 的开始，且只在启动时间、完整最小时长、instrument、来源 registry 与采集 package 源码摘要都匹配已声明 slot 时才创建目录，并把这些绑定写进 collection manifest。`coverage_intent` 仅是采集前的日历或会话安排，不能写成或事后解释为市场状态、事件强度或模型有效性；计划绑定不追溯既有窗口，也不替代 collection 质量、G1 或 M0B 状态覆盖。

若由 cron、launchd 或受监督服务在已冻结 slot 内启动，可使用自动封存的单-slot 入口；它只采集公开数据，不读取账户凭据，也不会等待或自行选择后续时段：

```bash
python3 -m trade_system collect-planned-public \
  --capture-plan config/forward_capture_plan.v1.json \
  --capture-slot utc-01 \
  --data-root .runtime/forward-plans \
  --live-feature-output derived/live-features.ndjson
```

该命令以 `<data-root>/<plan-id>/<slot-id>` 原子保留独立 Evidence Store，默认使用 slot 的冻结最小时长；只有 `QUALIFIED_SMOKE` 且封存后 audit 仍通过时才自动封存。中断、解析、簿或健康失败时，终端报告为 `UNQUALIFIED_NOT_SEALED`，而 collection manifest 保留原始 `UNQUALIFIED` 终态；必须按既有恢复流程人工确认已停止写入后再处理。不可复用同一 plan/slot 目录。

当前正式计划是 [forward_capture_plan.g1.v1.json](/Users/wt/Documents/agent-trade-emotion/config/forward_capture_plan.g1.v1.json)：2026-07-23 至 07-29 共 28 个 61 分钟窗口，轮转 12 个 UTC 起始小时。计划冻结 15 GiB 最低可用空间和 12 GiB 最大计划占用；任一资源门触发时不创建新 slot。自动入口每次只作一次决定，适合 launchd 的周期唤醒：

```bash
python3 -m trade_system supervise-capture-once \
  --capture-plan config/forward_capture_plan.g1.v1.json \
  --data-root "/Users/wt/Library/Application Support/agent-trade-emotion/runtime/g1-forward" \
  --source-registry config/source_registry.v3.json
```

本机 LaunchAgent 已按 [运维说明](/Users/wt/Documents/agent-trade-emotion/ops/README.md) 部署。后台运行包、只读冻结配置、日志与新 evidence 位于 `~/Library/Application Support/agent-trade-emotion`，用于规避 macOS 对 `Documents` 后台访问的隐私限制；源码仍以本仓库为权威，任何采集代码变化都必须重新发布新摘要并显式更新计划/策略。

监督器可用只读状态命令检查 slot，不会创建缺失目录。`PENDING`、`READY`、`MISSED`、`UNQUALIFIED`、`PLAN_BINDING_MISMATCH` 和 `QUALIFIED_SMOKE_NOT_SEALED` 均不是完成状态；只有计划摘要匹配、原始分段已封存且 audit 有效的 `QUALIFIED_SMOKE_SEALED` 才完成：

```bash
python3 -m trade_system capture-plan-status \
  --plan config/forward_capture_plan.g1.v1.json \
  --data-root "/Users/wt/Library/Application Support/agent-trade-emotion/runtime/g1-forward" \
  --require-all-sealed
```

若 collection 分散在不同计划、监督器或 smoke 目录下，先用只读 inventory 盘点当前证据，再决定是否值得冻结 G1 策略；它不会复制、封存、补齐或合并 raw：

```bash
python3 -m trade_system inventory-collections --data-root .runtime
```

只有 `SEALED_CURRENT` 同时表示 collection 是 `QUALIFIED_SMOKE`、相关 raw segment 已封存、当前 audit/replay 摘要仍与 terminal manifest 一致。`QUALIFIED_BUT_NOT_CURRENT`、`UNQUALIFIED` 和任何无 manifest 目录都不能作为 G1 候选。inventory 的 duration 只是描述性相加，不能处理重叠窗口、市场状态覆盖或研究有效性。

在冻结 episode 阈值前，可对同一批 `SEALED_CURRENT` 证据做只读特征描述；命令会先做上述完整性校验，再按 collection 独立重放并输出分位数与质量标记计数：

```bash
python3 -m trade_system describe-sealed-features --data-root .runtime
```

该输出只帮助发现数量级、长尾与缺失/删失比例，不能去重重叠窗口，不能读取 label 或 outcome，不能拟合模型、选择方向压力阈值、通过 G1/G2/G3 或授权交易。正式 `FROZEN_EPISODE_POLICY`、研究 protocol 和 action policy 仍须在查看最终 outcome/holdout 前独立预注册并冻结。

需要在不执行研究、不开连接的前提下查看当前的下一硬门，可汇总封存前瞻集合、G1 policy 与研究 protocol：

```bash
python3 -m trade_system research-readiness --data-root .runtime
```

默认命令读取冻结 G1 v1 和预注册协议，执行**只读** G1 验收并输出 collection、时间并集、UTC 日期/小时桶四类缺口及 collection rejection reason 计数。对旧 evidence root 的历史输出可能仍显示 `COLLECTING/WAIT_DATA`，但这只是该工具对已有文件的盘点，不能覆盖后续 `TERMINAL_WAIT_DATA_PLAN_UNREACHABLE` 决策。该命令不保存 PASS report、不定稿协议、不构建 feature/label，也不产生恢复旧计划、研究或交易许可。历史完整盘点可同时传入 Application Support root：

```bash
python3 -m trade_system research-readiness \
  --data-root .runtime \
  --data-root "/Users/wt/Library/Application Support/agent-trade-emotion/runtime/g1-forward"
```

G1 v1 已在 [g1_data_acceptance.v1.json](/Users/wt/Documents/agent-trade-emotion/config/g1_data_acceptance.v1.json) 冻结：只接受 exact plan/registry，至少 24 个合格 collection、86,400 秒去重时间并集、7 个 UTC 日期和 12 个 UTC 小时桶；每窗另有 depth/trade/mark/OI/exchangeInfo 观测数与 gap、零 parse/book gap、零重连、ACTUAL-only 和 raw 封存门。日历覆盖只能阻止同一短时段重复采样，不能替代 M0B 的市场状态覆盖。`forceOrder` 仅要求配置，空窗口只能表示未观测：

```bash
python3 -m trade_system validate-g1 \
  --data-dir .runtime/forward \
  --policy config/g1_data_acceptance.v1.json \
  --output artifacts/g1.v1.json
```

多个已经独立封存的采集目录不应复制或拼接 raw。可用 bundle 验收按每库审计、每 collection 单独检查，并对合格窗口做时间并集统计；重复目录或同指纹复制 collection 会被拒绝：

```bash
python3 -m trade_system validate-g1-bundle \
  --data-dir .runtime/forward-a \
  --data-dir .runtime/forward-b \
  --policy config/g1_data_acceptance.v1.json \
  --output artifacts/g1.bundle.v1.json
```

`--output` 以不可覆盖方式保存本次 G1 验收报告和内容摘要；证据不足写成 `WAIT_DATA`，只有 `PASS` 才能交给协议 finalizer。M0B 协议同时绑定 G1 policy ID/SHA-256 与 `g1_report_sha256`，并冻结状态分类器 ID/摘要、每状态 100 个有效 episode、总计 600 个、5 folds 与 300 秒 embargo。任一预声明状态样本不足、总有效 episode 不足、出现未分类/未知状态，或 G1 报告不通过/被篡改/摘要不匹配，报告都只记录 `INCONCLUSIVE/WAIT_DATA`，不会训练基线；CLI 也不能覆盖冻结 folds/embargo。

在且仅在取得新的 `PASS` G1 报告后，可由报告中列出的合格 collection 生成研究 feature bundle。命令要求传入的 Evidence Store 根目录与报告中的合格根目录完全一致；每个 collection 使用新的簿和 episode 状态机重放，不会跨断点延续状态，并产生不可覆盖的 feature artifact 与 provenance manifest：

```bash
python3 -m trade_system build-features-g1-bundle \
  --data-dir .runtime/forward-a \
  --data-dir .runtime/forward-b \
  --g1-report artifacts/g1.bundle.v1.json \
  --episode-policy config/episode_policy.v1.json \
  --output artifacts/features.g1.v1.ndjson \
  --manifest artifacts/features.g1.v1.manifest.json \
  --bundle-id features.g1.v1
```

构建器重验每个 collection 的 audit/replay 摘要和分段封存状态，并给 event/episode 加入证据命名空间；报告、目录或 collection 摘要任一不匹配都会拒绝。还必须先从 [episode_policy.frozen.template.json](/Users/wt/Documents/agent-trade-emotion/config/episode_policy.frozen.template.json) 创建冻结 episode policy：它把 trigger feature、方向压力阈值、episode cooldown 和状态机阈值绑定到 feature version。没有该 policy，G1 bundle 不会使用开发期“首个 snapshot 即观察”的兼容逻辑；`build-features` 在未传 `--episode-policy` 时仅保留该兼容路径给合成/开发 artifact，绝不能作为 G1 输入。当前草稿 G1 报告不能运行 bundle 命令。

feature bundle 不会自动把临时阈值变成样本。先从 [research_action_policy.frozen.template.json](/Users/wt/Documents/agent-trade-emotion/config/research_action_policy.frozen.template.json) 创建并冻结研究专用 action-policy，绑定 exact feature-bundle manifest；它只产生反事实市场路径候选动作，明确假设 `COUNTERFACTUAL_FILLED_FOR_MARKET_LABEL_ONLY`，不代表实际成交或下单：

```bash
python3 -m trade_system validate-action-policy --policy config/research_action_policy.v1.json
python3 -m trade_system build-actions-g1-bundle \
  --features artifacts/features.g1.v1.ndjson \
  --feature-manifest artifacts/features.g1.v1.manifest.json \
  --action-policy config/research_action_policy.v1.json \
  --output artifacts/actions.g1.v1.ndjson \
  --manifest artifacts/actions.g1.v1.manifest.json \
  --actions-id actions.g1.v1
```

每条 action 必须带有来自 bundle manifest 的 `evidence_id`；`label-actions-g1-bundle` 校验 action manifest 后，只读取同一 ID 的价格路径，避免相邻或重叠 collection 影响 barrier 顺序。它同样产生新的不可覆盖 label artifact 与 manifest：

```bash
python3 -m trade_system label-actions-g1-bundle \
  --actions artifacts/actions.g1.v1.ndjson \
  --action-manifest artifacts/actions.g1.v1.manifest.json \
  --features artifacts/features.g1.v1.ndjson \
  --feature-manifest artifacts/features.g1.v1.manifest.json \
  --output artifacts/labels.g1.v1.ndjson \
  --manifest artifacts/labels.g1.v1.manifest.json \
  --labels-id labels.g1.v1
```

通用 `label-actions` 保留给开发/合成路径；它不替代上述 G1 provenance 链。未知 `evidence_id`、feature 内容篡改或 bundle manifest 摘要不符都会拒绝。

随后用同一冻结分类器派生 state-bound label artifact；该命令会校验 label manifest、复制 G1 绑定并生成新的不可覆盖 state-label manifest。冻结研究必须显式传入这一 manifest，且其 G1 报告与分类器摘要必须与协议一致：

```bash
python3 -m trade_system assign-states-g1-bundle \
  --input artifacts/labels.g1.v1.ndjson \
  --label-manifest artifacts/labels.g1.v1.manifest.json \
  --classifier config/state_classifier.v1.json \
  --output artifacts/labels.g1.with-state.v1.ndjson \
  --manifest artifacts/labels.g1.with-state.v1.manifest.json \
  --state-labels-id labels.g1.with-state.v1

python3 -m trade_system research-baseline \
  --input artifacts/labels.g1.with-state.v1.ndjson \
  --labels-manifest artifacts/labels.g1.with-state.v1.manifest.json \
  --protocol artifacts/research_protocol.v2.frozen.json \
  --require-frozen-protocol \
  --g1-report artifacts/g1.bundle.v1.json \
  --state-classifier config/state_classifier.v1.json \
  --output artifacts/research-baseline.v1.json
```

若收集进程已异常退出、且确认没有任何进程仍在写入，不能手工把残留 raw 当作完成窗口。先写入不可逆的恢复性不合格 manifest，再封存和审计；该 manifest 永远不能通过 G1：

```bash
python3 -m trade_system recover-interrupted-collection --data-dir .runtime/forward --connection-id <id> --reason "<operator-observed reason>" --confirm-stopped
python3 -m trade_system seal-collection --data-dir .runtime/forward --collection-id <id> --confirm-no-other-writers
python3 -m trade_system verify --data-dir .runtime/forward
```

## 边界

- 旧研究证据仍为 E0 且没有 G1 PASS。历史盘点曾有 16 份 terminal manifest、14 个 `SEALED_CURRENT` collection、3,900 秒描述性时长，冻结 G1 v1 对它们的合格数为 0；这些是旧快照。后续终态证明原计划最多只能达到 14 个合格 slot、51,240 秒和 4 个 UTC 日期，低于全部冻结门，因此当前是 `TERMINAL_WAIT_DATA_PLAN_UNREACHABLE`，不是 `COLLECTING`，也不是理论失败或 G1 PASS。
- `com.agent-trade-emotion.capture-supervisor` LaunchAgent 与 2026-07-23 首窗是历史部署记录；其曾只读公开 REST/WS，不含凭据、账户和订单能力。当前不得使用其存在、旧 `PENDING` 快照或磁盘状态声称计划仍在采集、可以恢复或可能通过。
- outcome-free 的 episode/状态 artifact 与历史 protocol v1 均保留；其中 protocol v1 已废止且不可 finalise。v2 的 collection-role provenance 代码链已经贯通，但协议仍为 DRAFT：真实 future plan、accepted collection、context/action policy、软件摘要和 exact PASS G1 binding 尚不存在，故不能由 finalizer 冻结。存在文件不表示研究样本、G2、paper 或执行有效性已经通过。
- 既有 60 秒 live-shadow smoke 的 1,058 条 raw/availability 与 1,050 条实时 feature 已与确定性回放逐 event 一致；这只是一段本地重放证据。账户 REST/User Stream、testnet 与实盘均未启用。`account_telemetry_contract.v1.json` 只是未来 paper/Testnet 的字段、权限与对账契约，不请求凭据，也不能交易或提款。
- OKX 历史 L2 审计器已具备，但尚未下载并审计官方 BTC 文件；不能把模板或合成测试写成 OKX 覆盖证据。
- `RECONSTRUCTED` 数据只能用于预注册的离线研究，不能被标记为当时实际可用。
- 只有通过路线图中的 G1、G2、G3 与后续人工授权，才可讨论下一阶段。

## 文档变更记录

- 2026-07-23 P0-RSI-01：Sol 理论阶段门 PASS，`RSI-MTF-DRL-PM v0.2` 转为 `THEORY_PASS / E0 / CONTRACT_DRAFTING`；仅授权 outcome-free contract/chronology freeze candidate、canonical serialization/SHA-256、static validator 与纯合成无 outcome fixtures。其独立验收前禁止 strategy primitives、数据读取、回测、calibration/holdout、paper 或交易，活动 G1 package 不可写。
- 2026-07-23 P0-RSI-02：P0-RSI-01 静态 contract 验收与 Sol 阶段审查 PASS；状态同步为 `P0-RSI-01_PASS / E0 / SYNTHETIC_PRIMITIVES_ONLY`。contract 保持 `REVIEW_READY / E0 / REJECT_FREEZE`、strategy binding `ABSENT_BY_DESIGN`；仅授权纯合成 primitives/manifest/tests，活动 G1 package 不可写。
- 2026-07-23 Sol A4：`RSI-MTF-DRL-PM v0.2` 由 `REVIEW_READY` 退回 `DRAFT / E0 / REWORK`；等待 lane clock、gate-neutral control universe 与退出 ACK/rounding 语义的下一次 Sol PASS。未授权实现、历史读取、回测、paper 或交易。
