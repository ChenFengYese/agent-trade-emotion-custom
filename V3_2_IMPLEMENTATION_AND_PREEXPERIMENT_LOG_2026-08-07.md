# V3.2 实施、故障修复与实验前日志

状态：`V3_2_1_LOCAL_IMPLEMENTATION_CLOSED / FINAL_REGRESSION_AND_EXACT_COMMIT_PENDING / NO_V32_AUTHORITY / NO_QUALIFICATION / NO_EXPERIMENT / NO_OUTCOME`

日期：2026-08-07（2026-08-08 授权修订）

需求入口：`requirements/2026-07-30-theory-paper-practice.md`

理论入口：`CURRENT_RESEARCH_THEORY_v3_2_DYNAMIC_AGGRESSIVE.md`

系统入口：`V3_2_SYSTEM_AND_EXPERIMENT_DESIGN_2026-08-07.md`

权限边界：`PUBLIC_NON_ACCOUNT_ONLY / LOCAL / NONE_LOCAL_SIMULATION / executable=false`。本文的动作、风险、仓位和退出均为不可执行研究计划，不是订单、持仓、成交或收益。

---

## 1. 结论

2026-08-07 的 27 组件基线只保留为历史快照。2026-08-08 授权修订已经把可逆上下文压缩、UNKNOWN 双轨、人工公开证据、环境能力、对应 typed boundary 后审计、只读监督、恢复白名单、工作树冻结、三档支持、typed 混沌、全局 reentry 防磨损和 actual-capability 持久化完整性接入本地四层主路径；formal acceptance 当前为 28 组件。提交前 V3.2 与全 Theory Paper V2 回归均已完成；该结论仍须由显式提交和 exact-commit post-commit replay确认，不能提前写成 authority 或实验完成。

旧 V3.1 run `v31-prospective-btcusdt-20260806t183742z` 继续永久 `FAILED_CLOSED`，不重试、不补造、不推进 Cycle 2；旧 Q0–Q8 和 74 个冻结 runtime 路径保持原字节可重放。新修订不得修改这些冻结字节。

这不等于 V3.2 已获准运行。当前没有 V3.2 authority、fresh qualification、target run 或正式 outcome；没有账户、paper/live、订单、凭据、资金、fill、position 或 PnL 能力。市场预测增量、概率校准、成本后收益、真实执行可靠性及跨 regime 泛化继续为 `UNKNOWN_NOT_EVALUATED`。

## 2. 已知问题、根因与最终处理

| 问题 | 根因 | V3.2 最终处理 | 证据边界 |
|---|---|---|---|
| WAIT 过度支配 | 把一般不确定性、数据失败和损失未知混成同一阻断 | typed UNKNOWN；事实/权限/最大损失未知才硬阻断；可行 probe 存在时 WAIT 必须证明机会成本优势 | 只证明动作合同，不证明 probe 有 alpha |
| 磁区被当作机构护盘 | K 线、成交量和公开盘口不能识别挂单所有者或隐藏流动性 | `ReflexiveLiquidityZone` 固定 rejection、break/absorption、false-break/stop-run、no-effect 四路径；机构身份保持 UNKNOWN | 历史形态是反身性候选，不是机构承接事实 |
| 外在路径变成万能故事 | “主力收割”等叙事可无差别修改全部假说 | typed `ExternalPathModifier`；必须与 zone、hypothesis 和 dependency group 双向闭包；只可降风险/失效，不可增加方向支持 | 假突破、流动性真空、跨场错位可建模，不能证明真实动机 |
| 相对权重分母陷阱 | `w/sum(w)`、连续质量分数或客观“质量档”可直接制造风险 | raw reference envelope 固定为 `1`；只由最高主观支持档与 residual 不确定性形成总 cap，同向/对立 cluster 均取最高档而不相加，再以 `HIGH=2/LOW=1/EXTREME=0` 切分既有预算；coverage 只诊断，regime/liquidity/cost/geometry 是 typed 硬门，path modifier 仅作非膨胀 cap | Agent 无任意数字或客观质量旋钮；source-admission 不在 dynamic state 时明确 UNKNOWN；单一 LOW 最多取得一半 envelope，候选数量不能扩大总预算 |
| 同源故事重复加权 | 改写语言即可把同一证据当独立胜率 | semantic fingerprint、dependency closure、cluster max 去重及全局对象上限 | 未校准支持权重不是市场概率，不进入 Brier/ECE/EV |
| 长期无动作导致模型休眠 | 单一计数可被普通市场变化或换 ID 重置；强制交易又制造财务风险 | 两只耐久时钟：`risk-plan inactivity` 只由正风险 probe/reentry 重置；`model-adaptation inactivity` 只由新鲜 PIT 绑定的实质变化重置；8 cycles 或 7200 秒触发独立复核 | 不用真实风险购买训练样本；现金机会成本须先冻结基准 |
| 重入上限与 HIGH 升档仍可被首轮/跨轮注入 | 任意累计 envelope、任意 cooldown、cluster/动作改名，或同源证据升为 HIGH 可绕过防磨损 | 当前 pilot 固定每 instrument 单一 churn breaker：envelope=`1`、window=`24h`、max attempts=`2`；同方向 `REENTER/OPEN_PROBE/REVERSE` 共享累计，cluster/regime/ID 不清零；预算耗尽 cooldown 精确等于原窗口终点，终点前禁止 RESET，终点后仍需三重 reset 门。初始 HIGH/LOW→HIGH 需双 fresh mechanism-distinct evidence 和方向性反证；watchdog 固定 `8/7200s` | 这些是不可执行 research-plan 约束，不是统计独立、fill/position/PnL 证据；未来 executor 另计真实成交 |
| 假说换名/改时间戳续命 | 生命周期按可变 ID 或文案判断 | stable semantic fingerprint、revision、predecessor、absolute expiry；到期状态为 `EXPIRED`，旧计划失去行动权；续期必须新增证据并重检 regime/zone | `STALE` 只作复核原因；固定降权 50% 仅是未来比较臂 |
| 假突破止损后永久踏空 | exit 与父 thesis 被错误合并 | exit 后若父 thesis 未失效且 false-break 条件成立，生成新的 `ReentryObligation`，重新计算证据、成本、zone 和风险；禁止回写旧 tranche 或报复性加仓 | 当前无真实持仓或成交 |
| stop 被当作保证成交 | 触发价、委托 ACK、attached protection、排队和成交状态混同 | 明确 `stop trigger != fill`；仅支持原子 attached protection 的 venue 模式可开仓并独立确认，不支持则默认禁开；fill→保护确认间隙进入 `UNPROTECTED_EXPOSURE`，冻结新增并走预授权 reduce-only close/reconciliation | 交易所级故障不能由本地理论消除；仍不保证成交；当前 runtime 只有 future hazard |
| Agent 使用陈旧/空市场上下文 | 旧 V3.1 十二轴投影可能全 UNKNOWN，完整图又约 5.08 MB | 完整 bundle/图/PIT 原件→typed members→可逆编码→强制 roots/闭包 shards→exact delivery→双重 replay | 本地正式链已接线；真实 Codex 容量仍待 qualification |
| 大对象拖垮新窗口 | 没有资源预算，可能复制多 MB 图或依赖聊天摘要 | 2026-08-07 的 256 KiB/512 KiB/768 KiB/1 MiB 等上限仅为历史快照；最终由 Environment profile、实验合同和真实 Codex 资格冻结，并在拒绝前执行可逆传输压缩 | 无 top-k、无 lossy summary、无聊天补齐；完整强制 roots 仍超限才 `CONTEXT_CAPACITY_UNRESOLVED` |
| 压缩仍可任意删证据 | 原件存在不证明调用方给出的 members/required IDs 完整 | schema-specific source→member coverage、StageRequiredRootPolicy、closure/count/digest 重算、exact shard delivery receipt | 已在本地正式链失败关闭遗漏/任意 roots；真实容量待资格 |
| UNKNOWN 主观附件可伪造依据 | 摘要只验格式、未解析 PIT/mechanism registry，assessment chronology 未锁 | ObjectiveUnknown 与 SubjectiveAssessment 隔离；引用唯一解析、available-at、typed opposing hypothesis、expiry、零 coverage/事实/硬门贡献 | 伪引用与倒置时间已进入失败关闭回归 |
| 人工公开数据回填历史 | 官方发布时间、人工接收时间与旧 PIT 容易混淆 | DataGapEscalation + `MANUAL_PUBLIC_EVIDENCE` 新 revision；实际 receive time 作为 available-at，只进未来 cycle | Domain/Application/admission/store/acceptance 本地接线完成；人工数据仍未产生 |
| 审计或监督污染 sealed run | narrative 参与它所描述的 typed boundary 会循环；监督端若有 market/formal-write 能力会越权 | 各自 typed boundary 后确定性 narrative/index，acceptance narrative 仅在 acceptance 后；独立 read-only projection/alert store；controller 只匹配冻结 recovery action ID | production composition 与 capability-denial 本地合同已接线；实际监督需 target run |
| 环境与 Git 边界未冻结 | dirty/untracked runtime 与 HEAD、测试、authority 可指向不同字节 | EnvironmentCapabilityProfile + WorkspaceFreezeReceipt；exact commit/tree/clean qualification worktree/post-commit replay | 当前工作树尚未提交，authority 门关闭 |
| PIT freshness 可洗白 | 只校验引用存在，不校验首次可得性与前序 cutoff | 每周期强制 `verified_pit_evidence_availability_registry`；Cycle 2+ 同时重放当前和前一 registry；新增证据须晚于前序 state/PIT cutoff 且不晚于当前 as-of | availability 与证据语义/物理摘要绑定 |
| authority projection 自授权 | Application 最小投影可用自摘要冒充完整 governing authority | 同时绑定 `active_authority_projection_digest` 与独立 `governing_authority_digest + physical binding` | 旧 V3.1 loader PASS 不生成 V3.2 authority |
| baseline 可在 outcome 后重建 | 决策周期只封存 selected plan，没有事前封存对照 | outcome 前必须构造并接受六臂 `shadow_decision_bundle`；每臂含 frozen policy 和 derivation receipt，结果字段必须不存在 | V3.1/no-RSI 无同 PIT 可复算输入时保持 `UNKNOWN_NOT_COMPUTED` |
| terminal mark 被冒充完整路径 | 当前 adapter 只有绝对终点 mark | 当前只评价终点方向一致性与 coverage；MFE/MAE、路径、机会捕获、fill、position、PnL、概率和 EV 均 UNKNOWN/禁止 | 只有未来事前冻结并完整采集 horizon 内路径后才可增加路径指标 |
| 接纳与 Store 恢复旁路 | Store 曾允许无完整 acceptance；跨 owner locator 又被误当内容身份 | 28 个正式组件完整重放；Store 两侧 locator 各自合法并实际读回，同一对象必须 schema/semantic/physical identity 相同；缺件、漂移或不可重建全部 fail closed | 不允许 `acceptance=None` 降级接受 |
| research/monitor 多 owner | analysis 与 outcome 可并行或一轮推进两边界 | 单 `TickSupervisor`、write-once permit、CAS checkpoint；一次 wake 只允许一个 `ANALYSIS_TICK` 或 `OUTCOME_TICK` | 无第二 automation、无同轮重试 |
| 四层反向依赖 | Domain/Application 曾直接依赖外层实现 | 公开证据、source store、outcome、shadow decision/evaluation 全部经 Application port 注入 | V3.2 Domain→Application/Infrastructure/Presentation=0，Application→Infrastructure=0 |

### 2.1 2026-08-08 客观质量、HIGH 门、regime 与全局 churn 修订

- 风险算术删除 coverage、regime-liquidity、geometry 的 0/50/100 客观缩放。有效 envelope 只取最高主观支持上限与 residual 不确定性的最小值，再受 typed hard gate 和 path modifier 非膨胀 cap 约束。
- `risk_availability_assessment` 由 sealed dynamic state 确定性重建：hypothesis evidence-chain coverage 仅为诊断；source-admission coverage 不在该 state/compiler 链中时固定为 `UNKNOWN_NOT_IN_DYNAMIC_STATE`。Agent 传入同名质量对象会被 schema 拒绝，verifier 重建全文。
- 初始 `HIGH` 与 `LOW→HIGH` 先在 domain 校验双引用和显式反证，再由 continuity 使用 current-PIT first-availability 与完整 graph dependency closure 校验两条 fresh、`mechanism-distinct evidence`。真实 OKX closure 的 `605/605` 记录共同含有 `VENUE:OKX`；若要求完整 closure 全不相交，会令 `HIGH` 结构性不可达。修复没有删除 provenance closure，而是只在此配对门忽略共同 `VENUE/PROJECTION`，其余物质依赖仍须不相交，并强制不同 `REQUEST` 与不同方向性 `OBSERVABLE_FAMILY`。
- `TICKER/MARK/CANDLES` 已统一映射为 `PRICE_ACTION`：candle+candle、ticker+candle 或 mark+candle 不能伪装双机制；`PRICE_ACTION` 只有与 `TRADE_FLOW/POSITIONING/FUNDING_CROWDING/ORDERBOOK_LIQUIDITY` 等实质观测机制不同的证据配对才可能过门。`PROVIDER_METADATA/CONTRACT_SPEC` 不得充当方向支持或反证。该约束不声称统计独立、因果识别或预测有效。
- 非方向状态进入方向状态需要同样的双机制差异 fresh refs，或连续两根确认闭合且同向的 15m bar 机械证据；进入非方向状态可使用一条 fresh hard evidence。`TRANSITION` 本身仍是零方向风险状态。
- 重入预算以每 instrument 单一全局 churn breaker 管理；同方向 `REENTER/OPEN_PROBE/REVERSE`、跨 cluster/regime/hypothesis ID 都不能另开预算。预算耗尽 cooldown 精确等于原 24h 窗口终点，窗口内禁止 RESET，到期后仍须三重 reset 门。
- 验收必须覆盖：Agent 伪造客观 quality/source coverage 被拒绝；单一/同源/同 `PRICE_ACTION` family 证据不能创建或升级 HIGH；共享 `VENUE/PROJECTION` 但 REQUEST 与方向观测 family 不同的合格证据可以通过；metadata/spec 支持或反证被拒绝；反证缺失被拒绝；非方向→方向的单证据被拒绝而双机制差异/两根闭合 bar 通过；TRANSITION 风险为零；冷却端点过短/过长均拒绝；跨 cluster/regime/ID 和动作别名不能绕过全局 churn。所有检查只证明本地不可执行合同，不证明统计独立、预测、收益或执行可靠性；未来 execution capsule 仍只是未授权设计，不能写成已实现实盘逃生。

## 3. 2026-08-07 信息、数据、图、关联与假说历史快照

本节数字来自 2026-08-07 的本地工作树和既有样本，只用于说明修订前基线；2026-08-08 新实现、最终 commit 和 fresh qualification 尚未完成，不能把这些数字当作当前授权能力。

### 3.1 十二轴来源与图投影

当前公开 OKX collector 对十二轴的诚实覆盖为：原生直接轴 `4`、代理轴 `1`、已物化派生轴 `0`、UNKNOWN 轴 `7`。框架已为全部十二轴保留 `DIRECT / PROXY / DERIVED / UNKNOWN`、来源、observed/available 时间、质量、缺失、claim ceiling、dependency group 和图投影；没有把 OI level 冒充 leverage change，也没有把单次 order-book snapshot 冒充 liquidity resilience。

真实公开集成样本的本地重放曾得到：PIT availability `606/606`、证据闭包记录 `605`、图依赖成员 `139`。这些数字证明当前样本的绑定完整性，不代表十二轴原生覆盖完整或市场语义正确。

### 3.2 关联预注册

候选全集在观察结果前冻结为 `144` 条；window、lag、最低样本、缺失、效应量、不确定区间和多重检验规则均进入版本化合同。相关性只用于描述和假说发现，不能直接升级为因果、校准概率或动作信号。

### 3.3 假说与概率云

系统原生区分现状、归因、预测和行为四类假说；方向候选保持 LONG/SHORT 竞争及 OTHER/UNKNOWN，但不伪造最低正权重或强制开仓。2026-08-07 的 `subjective_plausibility_weight=0..100` 已在 2026-08-08 第二次修订中判定为伪精确风险输入并废止；这里只保留为历史快照，不得进入最终 runtime、兼容层或实验材料。

## 4. Agent、shadow 与正式周期链

下列链条由 2026-08-07 基线演进而来。2026-08-08 修订已在 source replay 后加入 proposal/selection 可逆 compaction、强制 roots、UNKNOWN/DataGap/manual/environment/recovery registries；每类 audit narrative 晚于其对应 typed boundary，acceptance 后另有 acceptance audit completion。当前本地 formal acceptance 为 28 组件；final regression、commit 和 qualification 前仍不能生成 authority。

正式 analysis path 固定为：

```text
Supervisor permit
→ raw/public source admission
→ full bundle + graph + PIT availability replay
→ bounded current-market Agent view
→ proposal delivery/consumption (single attempt)
→ deterministic compile and sealed action evaluation
→ post-seal selection delivery/consumption (single attempt)
→ dynamic state/action continuity
→ commit envelope
→ six-arm shadow_decision_bundle
→ 28-component acceptance
→ outcome schedules
→ Supervisor completion
```

六臂为：

1. `V32_SELECTED_PLAN`
2. `V31_CONSERVATIVE_WAIT_BIASED_REFERENCE`
3. `WAIT_ONLY`
4. `SIMPLE_15M_TREND`
5. `NO_RSI_REFERENCE`
6. `ALWAYS_LONG_PUBLIC_MARK_REFERENCE`

当前 terminal-only shadow outcome 使用 semantic/physical exact binding、write-once/CAS、崩溃恢复和幂等重放；coverage 缺失保持 UNKNOWN。它不生成账户、撮合、收益或执行结论。

## 5. 2026-08-07 已执行验证历史快照

以下结果使用项目 Python `/opt/homebrew/bin/python3.12`，只绑定 2026-08-07 当时的物理工作树：

- V3.2 全范围：`306/306 PASS`；
- Theory Paper V2 全范围（含 V3.1/V3.1.1/V3.2）：`991/991 PASS`；
- 旧 V3.1 active authorization chain 只读重放：authority digest=`e11ece4ce46aba8902fbe93373ed24941eab659e6177be1f07f53eac1d7a32fc`、Q0–Q8 全部验证、`74` 个 implementation binding 未漂移；
- JSON 读取检查：`317` 份通过；
- `compileall`、V3.2 零白名单四层 AST 检查及 `git diff --check`：通过；
- 自动化状态：`automation-2/3/4`、`btc-agent`、`flap-live`、`g1`、`v1-3/v1-4`、`v3-1-btc` 全部为 `PAUSED`；没有创建第二个监测任务。

这些数字早于 2026-08-08 新增合同和当前未提交改动，不能作为当前 `HEAD`、最终 commit、可逆 compaction、UNKNOWN 双轨、manual evidence、environment、audit 或 read-only supervisor 的 PASS。最终数字必须由主线程在新增 P0 修复、production composition、formal acceptance、authority/full-loader 接线完成后，从 exact commit 的 clean qualification worktree 重新运行并更新；更新前当前回归状态为 `PENDING_FINAL_REVISION_REGRESSION`。

2026-08-07 全量回归曾捕获并关闭两个当时的最后缺口：旧 semantic compiler 测试夹具引用了不同 hypothesis/cluster 谱系；Store recovery 错误要求跨 owner locator 字符串相同。前者改为同一状态下本身合法但材料不同的反例；后者仅取消 locator 文本等同，保留两侧独立物理重放和内容身份完全一致。该历史结论不表示 2026-08-08 新增 P0 已关闭。

## 6. 仍为 UNKNOWN 或不在当前权限内

- 2026-08-08 revision 的 source→member 无损覆盖、强制 roots、exact shard delivery、UNKNOWN registry 解析、DataGap/manual admission、Environment profile、typed-boundary 后 audit、read-only supervision 与 WorkspaceFreezeReceipt 已形成本地 production/acceptance/authority-builder 闭环；尚未由 fresh qualification 证明当前环境实际可用；
- compaction/UNKNOWN 的已复现 P0 已被失败关闭：原件少投影、任意 required IDs、独立 UNKNOWN shard 遗漏、不存在 PIT 摘要及倒置 chronology 均不能通过；
- 十二轴原生来源仍是 `4 direct / 1 proxy / 0 materialized derived / 7 unknown`，不能宣称“十二轴数据完备”；
- fresh 公开来源、当前 Codex 耐久交付和 fixed outcome monitor 尚未针对最终 V3.2 摘要进行资格采集；
- 市场预测增量、校准、成本后收益、尾部表现及跨 regime 泛化均为 `UNKNOWN_NOT_EVALUATED`；
- API/网络/交易所执行可靠性只完成 hazard 建模，没有真实订单资格或证据；
- portfolio/reentry 仅为跨周期条件计划和 shadow 标签，不是账户真值、成交或资金曲线；
- 16-cycle/48-schedule 只允许称为流程与短窗判别 pilot，不能证明盈利或生产就绪。

## 7. 2026-08-07 清理历史与当前保留边界

2026-08-07 曾只清理 `trade_system/theory_paper_v2` 与 `tests` 内由当轮测试生成、可自动重建的缓存：`30` 个 `__pycache__`、`471` 个 `.pyc`，约 `12 MB`，当时复核余量为 `0`。该数字不是当前工作树保证。永久保留：旧失败 run、qualification/authority 证据、用户副本文档、旧 74 路径、全部版本化 V3.1/V3.1.1/V3.2 实现及现有未提交改动。当前修订不得执行 `git clean`、删除历史实验或改写冻结 automation/run。

## 8. 实验启动门

用户已在 2026-08-08 批准 V3.2 唯一 `BTC-USDT-SWAP / public-data-only / local / non-executable` 实验范围，并授权本轮修订；这不等于尚未存在的最终 commit 已经通过资格。已知 P0 的本地实现已闭合，剩余 prequalification 顺序为：

1. 完成当前字节的 V3.2 全量回归、全 Theory Paper V2、旧 Q0–Q8/74 路径、格式/编译/分层及新增对抗测试；
2. 盘点 branch/HEAD/status/untracked/sensitive/history，按明确清单 staging，禁止 `git add .`，创建 exact commit；
3. 从 exact commit 重放同一验收并生成 WorkspaceFreezeReceipt；
4. 将最终 theory/contract/commit packet 的 exact SHA 与用户批准证据绑定；若最终语义超出已批准修订范围，必须重新请求批准。

批准记录的标准陈述为：

`我批准，并授权 V3.2 唯一 BTC-USDT-SWAP 公开数据、local、non-executable 前瞻实验`

只有上述四项完成后，才允许依次创建 V3.2 qualification authority、fresh source/current-Codex/fixed-monitor 资格证据、qualification retirement、target authority/genesis 和唯一 16-cycle/48-schedule pilot。任一资格失败均保留原始证据并 fail closed，不得用旧 V3.1 结果替代。当前状态为 `LOCAL_IMPLEMENTATION_CLOSED / FINAL_REGRESSION_AND_EXACT_COMMIT_PENDING / AUTHORITY_FORBIDDEN`。

## 9. 2026-08-08 新增对象归属与当前接线状态

| 类别 | 新增对象 | 当前状态 |
|---|---|---|
| experiment contract + authority/runtime manifest | `ContextCompactionPolicy`、`StageRequiredRootPolicy`、`UnknownSubjectivePolicy`、`DataGapManualEvidencePolicy`、`EnvironmentCapabilityProfile`、`ReadOnlySupervisorPolicy`、`AutoRecoveryWhitelist`、`WorkspaceFreezeReceipt`、`CycleAuditGenerationPolicy` | **本地接线完成，待 exact-commit post-commit replay 与 qualification** |
| formal cycle acceptance closure | proposal/selection compaction manifest、shard set、required-root plan、replay receipt；ObjectiveUnknown/SubjectiveAssessment/DataGap/ManualAdmission registries；EnvironmentConformanceReceipt；RecoveryTraceRegistry | **28 组件本地接线完成，待最终全量回归与资格** |
| sealed-boundary 派生链 | qualification/analysis/acceptance/outcome/recovery `CycleAuditNarrative`、章节 index；acceptance 专属 `AuditCompletionReceipt` | **production owner 已接线；真实边界记录待 qualification/target 生成** |
| 独立非授权观察链 | `ReadOnlySupervisorProjection / SupervisorAlert` | **只读 projection 与独立 append-only alert store 已接线；无 formal-write/market/Agent capability** |
| 人工可读派生视图 | DataGap 操作说明、Environment 说明报告 | **确定性派生合同已接线；当前无人工证据实例，不能替代 typed 原件或资格证据** |

### 9.1 same-run 自动恢复白名单

正式合同只能列入以下八类：已有 exact intent/bytes 的 write-once/CAS 尾提交；已有 raw+batch intent 且无语义失败时用同一 parser 补尾；完整 Agent delivery/consumption 后完成固定 compiler/commit tail；accepted state 后从 sealed commit 补 exact schedule；child store 提交后补 Supervisor completion；唯一 predecessor/successor 的 current pointer/index 重建；对应 typed boundary 后用固定生成器重建该边界的 audit narrative/index（acceptance narrative 只能在 acceptance 后）；Agent 前按冻结 manifest 重建摘要和字节完全相同的 compaction artifact。

网络重试/换源、人工补数、改变 parser/环境/压缩算法/required roots、第二次 Agent、改变 theory/risk/evaluation/clock、修补 accepted/outcome 语义或读取未到期 outcome 均不是 recovery。监督 Agent 只能报告，不能直接执行恢复、调用市场、读取未来结果或写 formal store。

### 9.2 可逆压缩与 UNKNOWN/manual 的完成判据

- 原件到 typed members 必须由 schema-specific extractor 完整投影并可 round-trip；required roots 从合同机械生成，包含全部 UNKNOWN/冲突/反证/falsifier/hazard/对立候选及完整 closure，无任意 top-k；
- `ObjectiveUnknown` 永远保持 null/UNKNOWN；有依据主观 assessment 的引用必须在 PIT/mechanism registry 解析、时间合法、绑定相反假说和 expiry，并对客观值、coverage 和硬风险门贡献为零；
- `MANUAL_PUBLIC_EVIDENCE.available_at` 使用实际系统接收时间，只能形成未来 cycle 新 revision，永不回填旧 cycle/outcome/failure；
- `EnvironmentCapabilityProfile` 只允许 adapter/port 本地化，缺 REQUIRED 能力资格失败，不得降低理论、评价、数据时点、候选、样本或权限。

## 10. 2026-08-08 第二次问题审查与修复记录

### 10.1 判定

1. **0–100 主观权重：P0 成立且已关闭。** 精确公式不能补偿输入不可重复性；最终 schema 只允许 `EXTREME_UNCERTAINTY/LOW/HIGH`，旧字段和兼容别名均须拒绝。对 Agent 与审计界面只暴露 `off/probe/normal` 离散语义；内部固定上限不是主观分数、概率或可输入仓位。
2. **运行时过度计算：P0 成立并已完成局部结构修复。** 历史三组链路 `26` 项耗时 `504.151s`；后续长测超过 `5m` 仍未完成，拆分观察为 `setUpClass≈216s`、receipt reconstruction body≈`32s`，该测试体触发 `canonical_bytes=59,018`、`normalize=28,822,997`。根因定位为同一不可变对象被 lifecycle/acceptance 级联重复 canonicalize/normalize，不是完整验证、closure 或 physical replay 应被删除。现以 request/receipt-scoped full-canonical-content memo 消除同一作用域内重复工作，并保留篡改失效和最终完整重放；新计时见 10.5。15 分钟端到端正式资格仍未完成。
3. **成对假说遗漏混沌：部分成立。** 旧 Domain 已有 RANGE/VOLATILITY/NEUTRAL/OTHER/UNKNOWN，但缺少 typed `CHOPPY/VOLATILITY_WITHOUT_DIRECTION` 及“当前方向风险为零”的动作硬约束，现纳入 P0。
4. **reentry 高频磨损：P0 成立。** 旧 `ReentryObligation` 只有新 tranche/新预算要求，局部 failure-cluster ledger 仍可被 cluster/regime/动作改名绕过。最终须持久化每 instrument 单一全局 `ReentryBudgetState`，使同方向风险恢复共享两次/累计上限，并防 ID、文字、expiry、action alias 和窗口内 reset 洗白。
5. **物理失败后的老仓位逃生：未来执行 P0，当前 pilot 不接线。** 当前权限没有账户、仓位或订单，也没有经测量的延迟上限；hazard 固定 `future_latency_bound_ms=null / UNKNOWN_NOT_QUALIFIED`。未来独立 `EmergencyExecutionCapsule` 仅允许 venue 原子 attached protection 与入场同请求并独立确认；不支持则默认禁开，不能假设零持仓 pre-ACK reduce-only。fill→保护确认间隙进入 `UNPROTECTED_EXPOSURE`，冻结新风险并走预授权 reduce-only close/reconciliation；market fallback 仅可由另行授权开启。venue 全不可用时保留未解决暴露、告警并人工升级，不能承诺保证成交价或清仓。

### 10.2 明确拒绝的捷径

- 不删除依赖身份与语义去重，只删除每阶段重复求闭包；否则同证据多故事会再次放大风险。
- 不把“上下挂单哪边先破做哪边”变成当前真实双向订单；本轮只能保存 conditional zero-current-risk 计划。
- 不把 `ReentryObligation` 变成自动重开，也不把连续两次止损简单按日历午夜无条件重置；reset 还需独立新证据和 regime 转换。
- 不在不可执行实验中加入真实“核按钮”，不把发送请求、ACK 或 stop touched 当作平仓。

### 10.3 实验前新增验收门

- 旧 0–100 字段在 theory/domain/compiler/action/runtime/material/tests 中检索为零，历史说明文档除外；
- 稳定证据只允许相邻档位迁移，档位变化引用当前 PIT update refs；
- CHOPPY/方向无关波动下所有当前 directional candidates 为 blocked/conditional 且 reference risk 为零；
- 同 instrument 第三次同方向风险恢复、以 `OPEN_PROBE/REVERSE` 伪装 reentry、跨 cluster/regime/ID 清零、原窗口内 reset、累计风险超限全部失败关闭；
- 缓存命中不跳过物理身份检查，文件变化、进程重启和版本漂移触发全量重放；
- 冻结环境端到端周期计时满足 15 分钟边界并保留 outcome 宽限，未达标则 NO-GO；
- 最终提交、clean-worktree 回归和新 qualification 完成前，不采集 fresh 正式来源、不创建 target genesis、不启动实验。

### 10.4 Current Codex 实际资格时限与缓存未知项

- current Codex 资格的 `120s` 是服务目标（SLO），不是成功判定的伪造硬上限；两条 actual-capability seal/run 路径均已加入总耗时 `>660s` 的确定性 fail-closed 门，实际资格 receipt 必须记录测得耗时。
- 进程内相同封存材料的缓存可减少同一进程重复重放，但 fresh process、跨唤醒是否仍有收益尚未验证，继续标记 `UNKNOWN_NOT_QUALIFIED`。不得把本进程缓存命中外推为下一唤醒的性能证据；fresh qualification 必须实测并记录。

### 10.5 2026-08-08 重复验证性能修复与复测

- **实现**：receipt reconstruction 的 memo 只在单个 request/receipt replay scope 内存在。key 与 verifier 使用同一份递归精确快照，只接受内建 `dict/list/str/bool/int/None`；custom `Mapping` 直接绕过缓存。owner 同时绑定当前 thread 对象和 asyncio task 对象，异步子任务、兄弟任务或其他线程不能继承可复用结果；scope 退出先清空结果再 reset，绝不跨调用、线程、task 或进程。失败不缓存，也不接受 Agent 提供的 digest 作为缓存真值。context compaction 的 growing shard candidate 改为精确增量 size 计算，但最终 shard 仍完整 build、self-digest 并按实际 UTF-8 bytes 复核。
- **对抗边界**：覆盖 key A/verify B 的 TOCTOU、custom Mapping 读值翻转、async child 继承、兄弟 owner、同 digest 内容篡改、重签 binding 篡改、失败后再次验证、scope 退出、Unicode/escaping、limit 与 limit-1；3000 个随机 shard 与完整 canonical build 精确一致。加速没有取消 schema、semantic、physical 或 actual-byte 检查。
- **聚焦结果**：affected core 五模块在严格 owner/snapshot 修正后 `73/73 PASS / 154.221s`；原慢测 `1/1 PASS / 44.255s`；独立 TOCTOU/custom-Mapping/thread-task/shard 复核 `4/4 PASS / 42.327s`。此前分模块计时 `cycle_acceptance 15/15 / 74.407s`、`agent_lifecycle 21/21 / 26.333s`、`semantic_compiler 19/19 / 51.299s`、`context_compaction 10/10 / 0.638s` 仅作定位证据；最终全量数字以本日志后续 exact-worktree/exact-commit 回归为准。
- **局限**：这些是当前本机、当前进程的 deterministic regression/benchmark，不是 fresh process、跨唤醒或 production end-to-end 资格；未覆盖真实 Codex delivery、公开网络抖动、最早 outcome 宽限、市场预测、收益或实盘执行。相关能力继续 `UNKNOWN_NOT_QUALIFIED/UNKNOWN_NOT_EVALUATED`。

### 10.6 actual-capability 分层与持久化完整性修复

- 首次全量回归发现 Application 直接依赖 Infrastructure。已拆分为 Application-owned capability/evidence-store Protocol、Domain 纯 attempt-progress verifier 与 Infrastructure 固定 store/replay 实现；公开 production composition 仍只接收 run IDs 或 Agent payload，不允许注入 registry、adapter、路径或时钟。
- 第一轮独立复核发现：adapter 返回的短缺 binding 可在 progress 之后、checkpoint 构造之前逃逸，未耐久进入失败终态。修复为 exact 五字段 binding、resume token/time 成对、`COMPLETE` 清空 resume，并把 post-progress checkpoint build/append 纳入同一永久失败关闭边界。
- 第二轮独立复核发现：字段完整但路径不存在、schema/digest field/physical identity 不成立的 binding 仍可凭匹配 semantic digest 推进 capability。最终修复要求 controller 在 `ATTEMPT_COMPLETED` 前调用固定 EvidenceStore 的 `load_binding(..., verifier=verify_evidence_root)` 物理重开，核对规范路径、schema、digest field、语义摘要、物理 SHA-256、canonical bytes、完整 durable root 与 adapter root 精确相等，并要求路径等于当前 capability 的固定 `root_ref`。
- 任一异常只追加一次永久 `FAILED_CLOSED`；后续 wake 返回 terminal，不再次调用 adapter，也不推进下一 capability。独立复核确认 application 22 个 V3.2 根、48 个递归可达本地模块没有 Infrastructure/Presentation 反向依赖；完整形状无效 binding 场景中 adapter 调用精确为 1，下一 capability 保持 `READY`。最新 controller/layer/production-closure 聚焦回归 `15/15 PASS / 6.665s`，独立复核 `5/5 PASS / 2.894s`。
- 同次全量回归还暴露一个只属于测试夹具的 chronology 错误：夹具曾以三条任意排序证据宣称 `HIGH`。修复将其降为 `LOW`，没有放宽 production 的 mechanism-distinct evidence 门；formal chronology 与 state/graph 聚焦复核 `39/39 PASS`。

### 10.7 当前字节全量回归

- 项目 Python：`/opt/homebrew/bin/python3.12`；命令范围为全部 `test_theory_paper_v2_v32_*.py`。
- 初轮结果：`502/502 PASS / 982.034s`，real=`982.43s`、user=`961.49s`、sys=`17.36s`。
- 完成全 Theory Paper V2 检查并归一最终文档后，提交候选在写入本条结果前再次得到 `502/502 PASS / 975.434s`，real=`975.80s`、user=`956.52s`、sys=`16.69s`。本条只追加测试收据文字，不改变运行逻辑；exact commit 仍须 post-commit 全量重放。
- 该轮覆盖 chronology 与 layer-dependency 修复、两类无效 capability binding、三档支持、typed regime、全局 reentry、缓存对抗、qualification/controller/materializer、28 组件 acceptance、outcome/supervisor/audit/recovery 和 production-root closure。
- 全 Theory Paper V2 同一提交前工作树结果：`1187/1187 PASS / 1258.374s`，real=`1258.85s`、user=`1226.99s`、sys=`28.15s`。
- 旧 V3.1 完整 loader 的 Q0–Q8/74 路径只读重放 `1/1 PASS`；compileall、严格 JSON、Markdown 围栏、分层、生产闭包、敏感模式与变更格式检查均通过。本文最后的措辞归一后仍须重跑最终字节检查。
- 这些结果只证明提交前本地合同未在对应套件中失败。exact commit 与 post-commit replay 仍须随后完成；fresh source、当前 Codex、固定 monitor 和 15 分钟端到端能力仍未资格化。
