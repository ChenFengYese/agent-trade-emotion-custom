# 工作区地图

更新日期：2026-08-13

当前状态：V3.3.2 candidate.3 理论保持冻结；身份隔离的系统工程位于 `codex/v3.3.2-system-development`。公开 HYPE 数据、Agent-owned attention/交易 intent、纸面账本、独立 assessor、E0 package、funding 与 continuity 已有分项实现和窄实证；local-paper 已改为交易 Agent 专用直提入口，监控公开表面不含交易 mutation。正式 POSITION 与 24 小时批次尚未完成；V3.3.1 R4 仍在原 checkout 独立运行。

## 60 秒启动

1. 确认 [`AGENTS.md`](./AGENTS.md) 已加载；已自动注入时不要重复打开。
2. 并发时先按 [`coordination/README.md`](./coordination/README.md) 创建自己的工作文件并检查路径占用；单 Agent 工作时跳过。
3. 读 [`requirements/CURRENT.md`](./requirements/CURRENT.md)：整合后的当前需求、状态和验收标准。
4. 按任务类型选择一个入口：[`theory/CURRENT.md`](./theory/CURRENT.md)、[`design/CURRENT_BLUEPRINT.md`](./design/CURRENT_BLUEPRINT.md) 或 [`reviews/ERRORS.md`](./reviews/ERRORS.md)。
5. 只打开入口精确指向的源码、测试或历史证据；答案充分后立即停止扩读。

禁止默认扫描全仓文档、全部测试、旧 handoff、config、artifacts 或 archive。

## 当前权威

| 主题 | 唯一入口 | 内容边界 |
|---|---|---|
| 工作规则 | `AGENTS.md` | 效率、安全、文档、测试和数据规则 |
| 当前需求 | `requirements/CURRENT.md` | 当前交付、范围、状态和最新变更 |
| 并发协作 | `coordination/README.md`、每个 Agent 的独占工作文件 | 仅保存实时范围、路径所有权和待合并结果，不作项目权威 |
| 当前理论 | `theory/CURRENT.md` | 市场知识、假说、交易/仓位/注意力语义的短入口 |
| 当前方案 | `design/CURRENT_BLUEPRINT.md` | 系统架构、Goal/唤醒、多资产、数据、纸面账户/订单、日志、UI、测试和迁移 |
| COLD 运行入口 | `trade_system/theory_paper_v2/presentation/market_cycle.py` | `market-cycle` 的 create/next/status/agent-request/deliver；公开数据、reference-only |
| V3.3.2 交易 Agent paper 入口 | `trade_system/theory_paper_v2/presentation/paper_agent.py` | 只由绑定的 trading Agent 提交已封存 sidecar；只接 cycle，不接方向、数量、价格、账户、时间或批准参数；无外部订单 |
| V3.3.2 系统计划 | `trade_system/theory_paper_v2/v3.3.2/DEVELOPMENT_PLAN.md` | 已实现阶段、数据准入、paper/capability/continuity 门、迁移、回滚与后续实验顺序 |
| V3.3.2 只读工作台 | `trade_system/theory_paper_v2/presentation/market_workbench.py` | 从 attention/paper 账本及同一主 raw store 重建六类 JSON 视图、MARK 估值与纸面成本归因；无写权限 |
| 错误复盘 | `reviews/ERRORS.md` | 已知问题、根因、纠正和状态 |
| 历史导航 | `archive/INDEX.md`、`requirements/history/INDEX.md` | 按类别查旧版本，不作当前权威 |

## 一级目录职责

| 目录 | 唯一职责 | 文件类别与默认规则 |
|---|---|---|
| `.runtime/` | 旧本机运行状态 | 不提交；`.runtime/v32` 只读保留，未经精确备份和批准不得删除 |
| `agent-cluster/` | 冻结 Agent 集群实验 | contracts、templates、skill sources、handoff、experiments；仅按实验入口读取 |
| `archive/` | 分类历史库 | authority、旧配置说明、设计、复盘、日志、实验、报告和用户保留文件；只读 |
| `artifacts/` | 仍被引用的生成结果 | 冻结报告和实验包；不作为当前状态，解除引用后归档 |
| `audits/` | 路径绑定审计证据 | 日期化审计；保持原字节，只按精确引用读取 |
| `config/` | 配置和冻结身份 | schema、manifest、prompt 和摘要绑定；旧字符串由 archive path map 解释 |
| `coordination/` | 并发写入隔离 | `README.md` 是固定规则；每个 Agent 的工作文件单写、临时、不提交，合并后删除 |
| `design/` | 当前实施设计 | 只保留 `CURRENT_BLUEPRINT.md` 作为现行方案 |
| `har1/`、`har1r2/`、`har1r3/`、`har1r4/`、`har1r5/` | 历史 HAR 研究链 | 版本化旧代码/证据；严格重放使用原提交，默认不读 |
| `ops/` | 运维入口 | 本地运行辅助；不得自行扩大到外部自动化 |
| `requirements/` | 当前与历史需求 | `CURRENT.md` 唯一有效；`history/` 存历史正文和短索引 |
| `reviews/` | 当前错误复盘 | `ERRORS.md` 唯一入口，不新增分散复盘长文 |
| `tests/` | 影响验证 | `targets.json` 记录 owner、精确方法、预算和升级边界；`README.md` 给出单点用法；慢 E2E 只人工运行 |
| `theory/` | 当前与历史理论 | `CURRENT.md` 短入口、`versions/` 按版本导航、`legacy/` 压缩摘要；`current/`/`history/` 暂存仍被 runtime/冻结消费者绑定的原字节 |
| `tools/` | 小型工程工具 | 日常只用 `run_focused_tests.py` 做路径映射和精确测试；`run_theory_tests.py legacy-wide` 是隔离历史诊断，不得自动调用 |
| `trade_system/` | 当前实现 | `market_cycle/` 是 V3.3 COLD 新路径；旧 V3.2/V3.1 仅作未退出兼容边界 |

## 当前树

```text
/
├── AGENTS.md
├── README.md
├── WORKSPACE.md
├── coordination/{README.md, <work-id>--<agent-id>.md}
├── requirements/
│   ├── CURRENT.md
│   └── history/{INDEX.md, historical requirements}
├── theory/
│   ├── CURRENT.md
│   ├── versions/
│   │   ├── INDEX.md
│   │   ├── v3.3.2/{MANIFEST.json, README.md, 00..05, 08..09 modules}
│   │   ├── v3.3.1/{MANIFEST.json, README.md, 01..07 modules}
│   │   ├── v3.3.0/{MANIFEST.json, README.md, 01..07 modules}
│   │   ├── v3.2.6/README.md
│   │   ├── v3.1.1/README.md
│   │   └── v2.1/README.md
│   ├── legacy/SUMMARY_BEFORE_V3_1_1.md
│   ├── current/V3_2_DYNAMIC_AGGRESSIVE.md
│   └── history/{referenced legacy bytes}
├── design/CURRENT_BLUEPRINT.md
├── reviews/ERRORS.md
├── archive/
│   ├── INDEX.md
│   ├── legacy-path-map.tsv
│   ├── authority/
│   ├── config-history/
│   ├── docs/{design,reviews,logs,status}/
│   ├── experiments/
│   ├── reports/
│   └── user-preserved/
├── trade_system/
├── tests/
├── config/
├── artifacts/
├── audits/
└── agent-cluster/
```

根目录 Markdown 只剩 `AGENTS.md`、`README.md` 和 `WORKSPACE.md`；工程元数据为 `.gitignore`、`pyproject.toml`、`setup.py`。不存在长期兼容正文或历史大文件。

## Market-cycle 现有实现与 V3.3.2 系统边界

共享 `market_cycle` 仍是唯一核心。V3.3.1 默认 composition 与 R4 保持不变；V3.3.2 通过显式 theory/runtime identity 接入同一五工件、Repository 和 raw store，并新增 experiment policy、资产 data-slice、Agent sidecar、attention、paper ledger、分项评价、funding coverage、被动 continuity/recovery 与只读投影。用户已独立授权 HYPE 公开数据和本地 paper，但 V3.3.2 尚未完成首次真实 Agent 前向闭环，24 小时批次也未启动。

目标主链保持五工件，但决策 owner 正在切换为 Agent：

```text
capture PIT InputSnapshot
→ Agent 可读原文决策
→ HypothesisRecord + BehaviorPlan 原样封存
→ 到期 Outcome
→ Agent Review 封存
```

- 默认新运行根为 `~/.local/state/agent-trade-emotion/market-cycle`；每个 cycle 的 `request.json`、state head/history/intents、五工件、raw attempts/bundles 和 Agent sidecar 共同构成恢复边界。
- `CycleService` 拥有逻辑 `RunState` 与合法转换；`Repository` 是唯一物理 writer。旧 store 不双写、不迁移进新 run。
- V3.3.2 HYPE 路由为同一 `FileRawCaptureStore` → 强语义 profile → `MarketDataPort/InputSnapshot`；默认只 replay sealed raw，只有显式 CLI/runtime flag 才调用公共 HTTP collector。输入与 Outcome 共用这条授权门；外置 `v3.3.2/external_data_interface` 只作来源合同迁移/诊断，不是第二主路。
- Attention repository 与 paper ledger 分别拥有运行请求事实和模拟账户事实；同一 Agent task 通过 write-once sidecar 声明 attention 与 paper intent，并由 Agent 专用 paper port 直接提交。该端口只从 controller task、冻结 policy、trusted clock 和账本头派生权限，监控端没有方向/数量/价格/账户/截止时间或 approve/submit 参数。系统只执行身份、PIT、时限、风险和 CAS 硬门，并以 create-once execution receipt 重放两位 owner。funding 只有官方 history 前后边界、逐点账本和冻结的 closed-15m MARK proxy 全部成立才完整；SNDK 未准入时账户与命令失败关闭。
- outcome 前评价分成市场/假说/交易/仓位/注意力五类语义能力；DATA/SYSTEM/recovery/E0 只使用可重放运行事实。continuity 只记录 base/Agent attention 槽与 owner heads，不驱动 Agent，也不能权威关闭 run。
- `infrastructure/market_cycle/operational_evaluation.py` 是 E0 唯一评价计算入口；`operational_evaluation_store.py` 只以可信时钟 create-once 封存其可重建 package。它们验证 runtime/run-binding、读取 COMPLETE 五工件并离线重放 InputSnapshot 与已观察 Outcome 的 raw；`application/domain market_cycle/evaluation.py` 只承载纯 facts 投影，不解析 Agent 原文、不接收 paper/attention 效果，也不成为新事实 owner。
- `infrastructure/market_cycle/capability_assessor_mailbox.py` 只承载 controller 物化 assessor task 的精确 request/findings 边界；general/paper capability stores 必须由权威 spawn/completion receipt 重建 assessor 身份与 findings，不接受调用方代填。
- 旧 `COLD` 实现可读但暂停写入；其严格 proposal schema 和确定性 planner 不再是目标合同。`DELTA`、`EVENT_FAST`、`manual_intake.py` 与 checkout 外理论发现仍未实现。
- 新路由只允许系统处理身份/PIT/未来隔离、迟到、不可读/空白、覆盖损坏和未授权副作用；格式或市场语义缺口封存为质量证据，不终止 cycle。
- 精确测试入口除既有 market-cycle targets 外，覆盖 `v332-data-contracts`、`v332-hype-data`、`v332-sndk-identity`、`v332-attention`、`v332-paper-ledger`、`v332-paper-valuation`、`v332-capability-evaluation`、`v332-funding-scheduler`、`v332-continuity`、`v332-operational-evaluation` 与唯一离线 E2E；不得因此运行全量 Theory。

## 历史与冻结材料

- 分类历史按主题目录保存，版本或日期保留在文件名中。
- 旧路径到新位置的映射见 `archive/legacy-path-map.tsv`。
- 冻结 config、artifact、handoff 和 receipt 不为整理目录而改字节；严格历史重放使用清理前提交 `0de6bf87ae3d065205d337ad8996881b159f91f6`。
- `CORE_TRADING_THEORY.md` 与 v2.1 字节完全相同；无版本重复件已删除，唯一正文位于 `archive/authority/CORE_TRADING_THEORY_v2_1.md`，Git 可恢复旧路径。
- 用户副本已原字节移入 `archive/user-preserved/`，移动前后 SHA-256 不变。
- 旧 V3.2/V3.1 代码和 `.runtime/v32` 仍未删除；其退出只以 `requirements/CURRENT.md` 的精确恢复、外部调用方确认和用户批准边界为准。

## 后续写入规则

- 并发 Agent 的实时任务、进度、路径所有权和共享修改建议只写各自 `coordination/` 工作文件；integrator 在同步点重新读取并一次合入对应唯一 owner。
- 新需求只更新 `requirements/CURRENT.md`；被替代内容进入 `requirements/history/` 并在索引留一行。
- 理论入口只更新 `theory/CURRENT.md`；新版本写入唯一 `theory/versions/vX.Y.Z/`，旧版本通过索引和 legacy 摘要导航。被 runtime、代码、测试或冻结工件绑定的原字节保持旧路径，消费者迁移完成前不得为整洁而移动。
- 架构、数据、测试和迁移只更新 `design/CURRENT_BLUEPRINT.md`。
- 错误只更新 `reviews/ERRORS.md`，相同根因复用同一 ID。
- 运行结果写结构化 cycle 工件；一次测试、一次失败、一次讨论或一个日期不得单独新建 Markdown。
- 历史正文不追加“最新状态”；当前文件不复制历史过程。

测试效率与 COLD 单点入口已完成；后续按 `requirements/CURRENT.md` 先完成整合和实验门控。测试 PASS 不能替代市场实验，也不得自动扩大到全量、账户或交易动作。
