# 当前理论入口

当前审查候选：`3.4.0-low-frequency-strategic-agent-candidate.2`

状态：`FROZEN_THEORY_REVIEW_CANDIDATE / FORECAST_RUNTIME_IMPLEMENTED / NON_EXECUTABLE / MARKET_NOT_EVALUATED`

边界：`PUBLIC_OR_LEGALLY_ADMITTED_DATA / FIXED_4H_SCHEDULE / NO_ACTIVE_EXPERIMENT / NO_ACCOUNT_OR_ORDER_AUTHORITY`

## 核心变化

V3.4.0 不修改冻结 V3.3.2 字节，而是在其市场认知、竞争假说、动态仓位、PIT 与安全边界上增加低频定时战略层。r3/E-025 证明“写着 4H/1H/15m”并不能阻止 continuous-goal 退化为局部阈值和短周期管理，因此时间权限现在是系统 invariant，而不是 Agent 自律要求。

当前原则：

- `4H` 是最低 LLM 市场决策周期；`1D+` 管 regime，高于/等于 4H 才能改变战略 thesis；1H/15m/5m/tick 只提高内部路径分辨率。
- LLM 只在外部 UTC `00/04/08/12/16/20` committee slot 工作；完成后停止，不能自行缩短下一次 wake。
- intra-window 不允许 LLM 新建 LONG/SHORT/反转/临时退出 thesis。本地执行器未来只能执行上次 committee 已预授权的条件化 tranche/HARVEST/EXIT；safety 只能 emergency de-risk。
- 每个 active/待开 CORE 显式维护 15m、1H、4H、1D zone、trend phase、participant/event/sentiment/data conflicts、future-space、realized/unrealized PnL、WAIT/HOLD/ADD/REDUCE/HARVEST/EXIT、tranche/runner 与等待下一 4H committee 的压力风险。
- `DECISION_SEALED` 与 `STRATEGIC_SEMANTICS_READY` 分离；系统保存合法原文但不替 Agent 补全观点。
- Durable Strategic State 只向下一轮携带一个 previous-state summary + current delta；默认 context ceiling `64 KiB`，不重复灌完整历史或整套理论。
- 验证顺序固定 `FORECAST_ONLY → FROZEN_PLAN → DYNAMIC_MANAGEMENT`；当前只有 Stage A 不可执行 harness 获得实现身份。

## 当前实现状态

- V3.3.2 r3/E-025 保持 3/12、0 胜 3 负、`MEASUREMENT_INSUFFICIENT`，永久不补样、不与 V3.4 混算。
- `strategic_control.py` 已提供 V3.4 exposure 语义与 Decimal payoff/PnL/risk 复算；不决定方向。
- `scheduled_strategy.py` + `forecast_qualification.py` + `strategic_state_repository.py` 已实现固定 4H FORECAST_ONLY、Durable Strategic State、低 token context、theory/asset/reference/slot integrity 和精确 4H/12H/24H outcome evaluation。
- `v34-forecast` 是当前唯一 V3.4 harness 入口，`execution_authority = NONE`；旧 V3.3.2 market-cycle/paper runtime 不获得 V3.4 身份。
- Post-V3.4 多模型管理 Agent 由 `design/POST_V34_MULTI_MODEL_AGENT_MANAGEMENT.md` 规划，当前版本禁止 runtime import、Agent-to-Agent 对话和模型路由。

## 文档路由

V3.4.0 增量入口：[versions/v3.4.0/README.md](./versions/v3.4.0/README.md)

V3.4.0 manifest：[versions/v3.4.0/MANIFEST.json](./versions/v3.4.0/MANIFEST.json)

```text
manifest_size_bytes = 4328
theory_manifest_digest = 1e7c3512c0cbd7de07d0b4c648bb65a9e668c27917297ee2ddc1c6b62a7bfe56
digest_scope = exact MANIFEST.json raw bytes
```

| 问题 | owner |
|---|---|
| 修订、r3 边界、不可混样 | `v3.4.0/00_REVISION_SCOPE.md` |
| 多周期证据、趋势、人群/消息/情绪/冲突/未来路径 | `v3.4.0/01_STRATEGIC_MARKET_COGNITION.md` |
| PnL、WAIT/HOLD/ADD/REDUCE/HARVEST/EXIT、阶梯保护与风险 | `v3.4.0/02_MULTI_TIMEFRAME_POSITION_CONTROL.md` |
| exposure admission、4H scheduler、Durable State、intra-window 权限 | `v3.4.0/03_EXPOSURE_ADMISSION_AND_AGENT_CONTROL.md` |
| Forecast → Frozen Plan → Dynamic Management | `v3.4.0/04_VALIDATION_PROGRAM.md` |
| 定时认知、低 token context、FORECAST_ONLY harness | `v3.4.0/05_SCHEDULED_COGNITION_AND_TOKEN_EFFICIENCY.md` |
| 未修改的完整 V3.3.2 市场认知/PIT/案例 | 冻结 `v3.3.2/` 对应 owner |

V3.3.2 candidate.3 保持原字节与原 manifest digest `a6487a1b…0efdd24`。旧 run 不恢复、不回填、不用 V3.4 语义重写其历史结果。
