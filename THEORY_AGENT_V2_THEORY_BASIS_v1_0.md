# Theory Agent V2 理论依据与适用边界 v1.0

**状态**：设计依据，非交易授权  
**适用范围**：Theory Agent V2 的多时间尺度治理、路径与仓位决策、概率授权、状态连续性、Agent 集群和机会成本评价  
**不包含**：具体标的判断、参数定值、实盘权限、收益承诺、对冻结历史实验的后见修改

---

## 1. 结论

当前没有一种经过证明、可在非平稳金融市场中普适最优的交易 Agent 理论。Theory Agent V2 不应把某一种控制方法、风险度量、概率模型或多 Agent 组织方式宣布为最终最优解。

现有设计的主要方向与当前可采用理论一致：

1. 大时间尺度维护战略状态，小时间尺度只在授权范围内优化执行和风险。
2. 每轮保留上一状态并进行增量更新，而不是重新从当前快照开始分析。
3. Agent 负责难以完全形式化的路径提出、反证和解释；确定性内核负责时间边界、算术、风险、权限、状态提交和事件顺序。
4. 多 Agent 的价值来自推理策略和证据覆盖差异，不来自投票、共识或 Agent 数量。
5. 概率、期望值和机会成本只能在事前冻结、可复现且适用范围明确的合同下使用。

但现有设计仍需补齐四类工程合同：

- 战略层与快速执行层之间的控制包络以及后续可行性；
- 概率校准、逻辑一致性、漂移和不确定性的独立授权；
- 聚合状态的并发修订号、快照和事件重放兼容性；
- Agent 推理策略与机会成本比较政策的事前冻结。

这些补充用于防止动态能力被静态规则锁死，也用于防止 Agent 以“动态判断”为名绕过风险和状态边界。

---

## 2. 证据等级与采用原则

本文件使用以下证据等级：

| 等级 | 含义 | 在 V2 中的用途 |
|---|---|---|
| A | 官方规范、官方架构文档或作者维护的一手资料 | 定义工程合同和状态边界 |
| B | 同行评审论文或正式会议论文 | 形成候选方法和验收假说 |
| C | 预印本或尚未形成统一结论的研究 | 只能作为 Challenger，不得直接成为 Core |

采用任何方法必须同时满足：

1. 明确它解决的问题，而不是因其“最新”而采用。
2. 明确模型、数据、平稳性、可观测性和计算假设。
3. 给出适用范围、失效条件、UNKNOWN 路径和降级方式。
4. 先冻结合同，再进行等预算、点时数据边界内的前向或样本外测试。
5. 不用形式化完整性、回放成功或模拟收益代替预测有效性和实盘授权。

---

## 3. 主要来源、可采用内容与限制

### 3.1 多时间尺度控制

**来源**

- Zhang 等，Multi-rate Model Predictive Control，IET Control Theory & Applications，2018：  
  <https://doi.org/10.1049/iet-cta.2018.5220>
- Unified Multi-Rate Control: From Low-Level Actuation to High-Level Planning：  
  <https://arxiv.org/abs/2012.06558>
- Multi-Rate Planning and Control for Robust and Safe Autonomous Systems：  
  <https://arxiv.org/abs/2204.00152>

**可采用内容**

- 慢速层维护目标、约束和参考状态，快速层只能在给定包络内调整。
- 两层之间不能只规定“谁有权决定什么”，还必须明确快速动作的幅度、有效期、紧急降级和终端安全动作。
- 当前动作应保留下一复核窗口中的安全可行路径，避免一次操作把系统推入无合法后续动作的状态。

**明确限制**

- 控制理论中的递归可行性和稳定性证明依赖较明确的状态转移模型和约束。
- 金融市场不满足可控物理系统的强假设。V2 中的“递归可行性”只能表示：在注册的压力场景和风险合同下仍存在安全后续动作，不能表示市场稳定、策略盈利或路径预测正确。

### 3.2 多周期路径与风险约束决策

**来源**

- Boyd 等，Multi-Period Trading via Convex Optimization：  
  <https://stanford.edu/~boyd/papers/cvx_portfolio.html>
- Rockafellar 与 Uryasev 的 CVaR 研究入口：  
  <https://uryasev.ams.stonybrook.edu/publications/>
- Distributionally Robust Optimization with Wasserstein Distance：  
  <https://optimization-online.org/2015/05/4899/>
- Recursively Feasible Stochastic Model Predictive Control：  
  <https://arxiv.org/abs/2410.11107>

**可采用内容**

- 同时规划多步，但每轮只授权执行第一步；新增数据后滚动重算。
- 候选动作必须同时评价预期收益、风险、交易成本、持有成本和未来可行行动集合。
- CVaR、压力损失和分布鲁棒优化可以作为确定性风险插件，由版本化策略选择，而不是交给自然语言 Agent 临时定义。

**明确限制**

- 优化器不解决预测问题。预测、场景和成本模型错误会直接污染输出。
- CVaR 或分布鲁棒优化不存在对所有市场和阶段都最优的普适参数。
- 过宽的模糊集合可能产生过度保守，过窄则产生虚假确定性。

### 3.3 贝叶斯、集成与不确定性

**来源**

- Yao 等，Using Stacking to Average Bayesian Predictive Distributions：  
  <https://arxiv.org/abs/1704.02030>
- Lakshminarayanan 等，Simple and Scalable Predictive Uncertainty Estimation using Deep Ensembles：  
  <https://papers.nips.cc/paper_files/paper/2017/hash/9ef2ed4b7fd2c810847ffa5fa85bce38-Abstract.html>
- Kumar 等，Calibrated Ensembles under Distribution Shift：  
  <https://proceedings.mlr.press/v180/kumar22a.html>
- Adams 与 MacKay，Bayesian Online Changepoint Detection：  
  <https://arxiv.org/abs/0710.3742>
- Online Change Detection for Non-Stationary Predictions，JMLR 2026：  
  <https://jmlr.org/beta/papers/v27/23-0274.html>

**可采用内容**

- 只有同时注册先验、证据模型或似然、更新规则和可检验预测分布时，才允许称为“贝叶斯更新”。
- 多个数值模型若通过样本外验证，可使用适当评分规则下的预测分布 stacking；不能以 Agent 投票代替。
- 不确定性必须分解为路径随机性、模型不确定性、数据缺失和状态漂移。
- 漂移或变化点信号应撤销旧的概率使用授权并触发复核，而不是直接触发交易动作。

**明确限制**

- Agent 的自然语言置信度不是贝叶斯后验。
- 集成分歧不能完整代表认知不确定性；同源数据和相似模型可能共同犯错。
- 多 Agent 不能降低市场固有随机性，也不能凭数量补齐缺失数据。

### 3.4 概率校准与逻辑一致性

**来源**

- Consistency Checks for Language Model Forecasters，ICLR 2025：  
  <https://proceedings.iclr.cc/paper_files/paper/2025/hash/5107a33432b9a5cffafd0a53ef6c6a18-Abstract-Conference.html>
- Widmann 等，Calibration Tests in Multi-Class Classification，JMLR：  
  <https://www.jmlr.org/papers/v23/22-0658.html>
- Kuleshov 等，Calibrated and Sharp Uncertainties in Deep Learning：  
  <https://proceedings.mlr.press/v162/kuleshov22a.html>
- Adaptive Conformal Predictions for Time Series：  
  <https://proceedings.mlr.press/v162/zaffran22a.html>

**可采用内容**

- 校准和逻辑一致性必须分成两道门。
- 使用路径概率前，应检查互斥、穷尽、`OTHER`、总和、嵌套单调性、条件恒等式和跨时间窗口一致性。
- 校准授权必须限定事件定义、市场、预测期限、市场状态、样本窗口、评分、到期时间和允许用途。
- 校准还应同时报告 sharpness，避免用没有区分能力的宽泛概率获得表面校准。

**明确限制**

- ECE 等单一指标不足以证明概率可用于资本配置。
- 时间序列通常不满足标准 conformal prediction 的交换性假设。
- Conformal 区间或集合不能直接解释为各市场路径的概率。

### 3.5 事件溯源与状态连续性

**来源**

- Microsoft Azure Event Sourcing Pattern：  
  <https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing>
- Kurrent/EventStore Expected Revision 与幂等追加：  
  <https://docs.kurrent.io/clients/grpc/appending-events.html>
- CloudEvents Specification：  
  <https://github.com/cloudevents/spec/blob/main/cloudevents/spec.md>

**可采用内容**

- 每个聚合必须具有独立、单调递增的修订号，并使用预期修订号进行乐观并发控制。
- 事件不可原地改写；旧版本通过不可变 upcaster 链读取。
- 快照只能是重放优化，必须能由原始事件重建并验证状态摘要。
- 每个投影消费者必须保存 cursor 和 lag；落后投影不能成为新命令的权威状态。

**明确限制**

- 全局事件序列或哈希链不能单独阻止同一聚合的并发分叉。
- CloudEvents 提供互操作信封，不保证授权、真实性、完整性和业务顺序，不能替代 V2 的证据、权限和摘要字段。

### 3.6 LLM 多 Agent 编排

**来源**

- Smit 等，Should We Be Going MAD?，ICML 2024：  
  <https://proceedings.mlr.press/v235/smit24a.html>
- Diversified Multi-Agent Debate，ICLR 2025：  
  <https://proceedings.iclr.cc/paper_files/paper/2025/hash/3de667dab3b3d812583abc0a786139a0-Abstract-Conference.html>
- Kim 等，Correlated Errors in Large Language Models，ICML 2025：  
  <https://proceedings.mlr.press/v267/kim25e.html>
- Zhang 等，Who Is at Fault? Failure Attribution in Multi-Agent Systems，ICML 2025：  
  <https://proceedings.mlr.press/v267/zhang25cq.html>
- OpenAI Agents SDK Orchestration：  
  <https://openai.github.io/openai-agents-python/multi_agent/>

**可采用内容**

- 保留代码控制的一次性 DAG、类型化输入输出和确定性约束内核。
- 角色差异应由推理策略、可见输入、证据义务和禁止事项定义，而不是只写人格提示。
- Challenger 可增加一个“先盲审、后看提案”的等预算实验臂，用于降低对 Proposer 的锚定。
- 集群是否优于单 Agent 必须在相同模型、工具、数据、token、时间、风险和评分预算下验证。

**明确限制**

- 多 Agent 辩论没有稳定优于单 Agent、自一致性或普通集成的普遍证据。
- Agent 之间的同意、投票和语言相似度不是市场证据。
- 自动询问 Agent“谁犯了错”不能作为事故归因；正式归因必须来自状态、事件、权限和 receipt 差异。

### 3.7 机会成本与顺序决策

**来源**

- Dynamic Regret for Non-Stationary Online Learning，JMLR：  
  <https://www.jmlr.org/papers/v22/20-763.html>
- Jiang 与 Li，Doubly Robust Off-policy Value Evaluation，ICML：  
  <https://proceedings.mlr.press/v48/jiang16.html>
- Multi-Period Trading via Convex Optimization：  
  <https://stanford.edu/~boyd/papers/cvx_portfolio.html>

**可采用内容**

- 空仓和不动作是显式候选动作，应与事前注册、当时可执行且风险约束相同的比较政策评价。
- 比较政策必须限制换仓次数或路径复杂度，不能使用每个时点都选择最优动作的后见全知路径。
- 机会成本分为可观察账本比较、模型条件反事实和具有识别假设的离线政策评价三个等级。

**明确限制**

- 错失收益不是实际亏损。
- 没有支持重叠、成交模型或市场冲击识别时，不能宣称因果政策效果。
- 机会成本不能覆盖硬风险规则，也不能记入现金盈亏。

---

## 4. 建议新增的 11 个顶层对象

以下对象是跨模块权威合同。对象内的嵌套记录不单独计算为顶层对象。

### 4.1 `CrossTimescaleControlEnvelope.v1`

**目的**：把战略状态编译为快速执行层可使用的控制包络。

**最小字段**

- `envelope_id`
- `strategic_episode_id`
- `strategic_state_ref`
- `strategic_state_revision`
- `strategic_timeframe`
- `available_at_cutoff`
- `evidence_refs`
- `lease`
  - `valid_from`
  - `valid_until`
  - `next_strategic_review_at`
  - `permitted_fast_actions`
  - `max_position_delta`
  - `max_risk_delta`
  - `max_action_rate`
  - `risk_reduction_permissions`
  - `forbidden_strategic_mutations`
  - `emergency_override_policy_ref`
- `promotion_requirements`
- `terminal_safe_action`
- `authority_ref`

`StrategicReferenceLease` 的语义全部嵌入 `lease`，不建立独立顶层 schema。

**硬规则**

- 租约过期、战略修订号不一致或战略状态不可验证时，只允许执行登记的安全降级动作。
- 小周期证据不能直接改写战略假说；只能生成 promotion 请求或风险动作。

### 4.2 `RecursiveFeasibilityReceipt.v1`

**目的**：证明候选动作执行后，在注册场景下仍存在至少一个合规后续动作。

**最小字段**

- `candidate_action_ref`
- `starting_state_ref`
- `planning_horizon`
- `next_review_at`
- `stress_scenario_set_ref`
- `reachable_state_summaries`
- `safe_continuation_actions`
- `terminal_safe_action`
- `hard_constraint_results`
- `solver_or_evaluator_version`
- `status: PASS | FAIL | UNKNOWN`
- `failure_reasons`

**硬规则**

- `UNKNOWN` 不得被解释为通过。
- 该 receipt 证明的是合同可行性，不证明市场路径或收益。

### 4.3 `RecedingHorizonPlan.v1`

**目的**：表达“规划多步、只提交第一步”的路径—仓位联合计划。

**最小字段**

- `plan_id`
- `strategic_episode_id`
- `current_authorized_action`
- `conditional_continuation_branches`
- `branch_trigger_predicates`
- `remaining_risk_budget_by_branch`
- `planned_review_points`
- `terminal_fallback`
- `cost_model_ref`
- `path_payoff_matrix_ref`
- `recursive_feasibility_receipt_ref`

**硬规则**

- 只有 `current_authorized_action` 可进入当前 Unit of Work。
- 后续分支都是非授权计划，触发后必须使用当时可得数据重新审批。

### 4.4 `CalibrationRegistry.v1`

**目的**：保存可复用、可到期、按适用范围划分的概率校准记录。

**最小字段**

- `calibration_record_id`
- `model_or_forecaster_ref`
- `event_definition_ref`
- `label_resolver_ref`
- `instrument_or_universe_scope`
- `forecast_horizon`
- `regime_or_cohort`
- `training_and_evaluation_cutoffs`
- `sample_size`
- `effective_sample_size`
- `brier_score`
- `log_score`
- `reliability_diagnostics_ref`
- `sharpness_diagnostics_ref`
- `drift_status`
- `valid_from`
- `expires_at`

### 4.5 `ProbabilityUseAuthorization.v1`

**目的**：把校准证据转化为有限用途的数值概率权限。

**最小字段**

- `authorization_id`
- `calibration_record_ref`
- `coherence_receipt_ref`
- `authorized_event_scope`
- `authorized_horizon`
- `authorized_regime`
- `allowed_uses`
  - `DISPLAY_ONLY`
  - `PATH_RANKING`
  - `EXPECTED_VALUE`
  - `POSITION_SIZING`
- `maximum_risk_authority`
- `valid_until`
- `revocation_predicates`
- `fallback_mode: ORDINAL | UNKNOWN`

**硬规则**

- 不存在有效授权时，概率只能作为未经校准的研究输出，不得进入 EV 或仓位计算。

### 4.6 `ForecastCoherenceReceipt.v1`

**目的**：在概率进入决策函数前验证逻辑一致性。

**最小字段**

- `forecast_set_ref`
- `mutual_exclusivity_check`
- `exhaustiveness_check`
- `other_path_present`
- `probability_sum_check`
- `nested_event_monotonicity_check`
- `conditional_identity_check`
- `cross_horizon_consistency_check`
- `status: PASS | FAIL | UNKNOWN`
- `violations`

### 4.7 `UncertaintyDecompositionReceipt.v1`

**目的**：防止把一种不确定性错误解释为另一种。

**最小字段**

- `analysis_ref`
- `aleatoric_or_path_uncertainty`
- `epistemic_or_model_uncertainty`
- `data_missingness_uncertainty`
- `point_in_time_uncertainty`
- `regime_shift_uncertainty`
- `shared_source_correlation`
- `agent_disagreement_summary`
- `decision_implications`
- `non_reducible_unknowns`

**硬规则**

- Agent 一致不能把 `data_missingness`、`point_in_time` 或市场路径不确定性降为零。

### 4.8 `RegimeShiftMonitorReceipt.v1`

**目的**：记录市场状态变化对模型和校准权限的影响。

**最小字段**

- `monitor_id`
- `model_or_metric_ref`
- `observation_window`
- `available_at_cutoff`
- `change_statistics`
- `threshold_policy_ref`
- `detected_status: NO_SHIFT | SUSPECTED | CONFIRMED | UNKNOWN`
- `affected_authorizations`
- `required_reviews`
- `revocation_events`

**硬规则**

- 漂移信号可以撤销模型/概率权限并触发复核，但不能直接使市场假说失效或生成交易动作。

### 4.9 `AggregateHeadReceipt.v1`

**目的**：提供聚合级并发和状态连续性权威。

**最小字段**

- `aggregate_id`
- `aggregate_type`
- `aggregate_revision`
- `state_digest`
- `last_event_id`
- `last_event_digest`
- `reducer_version`
- `schema_version`
- `committed_at`

**硬规则**

- 每条聚合命令必须提交预期 `aggregate_revision` 和 `state_digest`。
- `(aggregate_id, aggregate_revision)` 必须唯一。

### 4.10 `EventReplayCompatibilityManifest.v1`

**目的**：冻结旧事件、快照、upcaster 和投影之间的可重放关系。

**最小字段**

- `manifest_id`
- `event_schema_versions`
- `reducer_versions`
- `upcaster_chain`
- `snapshot_manifest`
  - `aggregate_id`
  - `covered_revision`
  - `state_digest`
  - `snapshot_schema_version`
- `projection_cursor_set`
  - `consumer_id`
  - `last_processed_event`
  - `lag_status`
- `full_replay_expected_digest`
- `compatibility_test_refs`

**硬规则**

- 快照不是权威；全量事件重放必须得到登记摘要。
- upcaster 只能解释旧事件，不能改写历史事件。
- 落后投影不能作为新命令的状态头。

### 4.11 `ReasoningStrategyContract.v1`

**目的**：使 Agent 集群的差异来自可检验的推理职责，而非人格或投票。

**最小字段**

- `role_id`
- `reasoning_strategy`
- `visible_input_refs`
- `hidden_or_blinded_inputs`
- `required_evidence_outputs`
- `required_falsifiers`
- `prohibited_claims`
- `output_schema_ref`
- `tool_and_source_policy_ref`
- `token_and_latency_budget`
- `failure_and_timeout_behavior`
- `evaluation_rubric_ref`

**硬规则**

- Agent 输出全部是不可信提案，必须经过 schema、来源、点时边界和确定性约束验证。
- Agent 同意、投票和自报置信度不能成为证据权重。

---

## 5. 对现有对象的必要扩展

以下内容不计入新增 11 个顶层对象，因为相应对象已经存在。

### 5.1 扩展 `OpportunityCostReceipt`

至少增加：

- `comparator_policy_id`
- `comparator_policy_version`
- `comparator_frozen_at`
- `same_risk_and_authority_constraints`
- `comparison_horizon`
- `path_complexity_or_switch_count`
- `fill_slippage_and_fee_model_ref`
- `support_overlap_status`
- `counterfactual_tier`
  - `OBSERVABLE_ACCOUNTING`
  - `MODEL_CONDITIONAL`
  - `CAUSAL_OPE`
- `uncertainty_interval`
- `not_realized_loss: true`

比较政策必须事前冻结、在当时数据和权限下可执行。后见全知政策只能作为诊断上界，不能进入正式绩效或事故裁决。

### 5.2 扩展 `PathPayoffMatrix`

至少增加：

- 与 `RecedingHorizonPlan` 的对应关系；
- 每条路径的中间状态和继续动作；
- 总账户风险和边际风险；
- 成交、滑点、费用与离线风险；
- 未校准概率时的 break-even、稳健支配或 regret 分析；
- `OTHER` 和 UNKNOWN 路径。

### 5.3 扩展 `UnitOfWorkBatch`

除全局事件链头外，必须接收：

- 每个被修改聚合的预期修订号；
- 每个被修改聚合的预期状态摘要；
- 新 `AggregateHeadReceipt`；
- 幂等命令 ID。

### 5.4 扩展 Agent 集群评价

在现有等预算单 Agent 与集群比较之外，加入：

- 盲 Challenger 与看见提案后 Challenger 的等预算对照；
- 正确提案被错误共识污染；
- 共享来源导致的相关幻觉；
- 弱但有说服力的 Agent 污染；
- 角色越权；
- 超时和部分完成；
- typed receipt 能否准确定位失败环节。

---

## 6. 对冻结设计的直接影响

1. 保留现有代码控制 DAG，不改为自由对话、投票或多数共识系统。
2. 将时间尺度权限从静态表扩展为带有效期、动作幅度和安全降级的控制包络。
3. 所有建仓、减仓和加仓候选都增加下一复核点的递归可行性检查。
4. 将单步静态 RR 扩展为滚动多步计划，但每轮仍只授权第一步。
5. 把“校准概率”从文本声明改为按事件、期限、市场状态和到期时间授权。
6. 市场漂移先撤销模型和概率权限，不直接编译成观点失效或平仓。
7. 为每个战略、假说、仓位和风险聚合增加独立修订号，防止并发状态分叉。
8. 使 Agent 的差异来自推理策略和盲化输入，而不是人格提示和意见数量。
9. 机会成本只能和事前可执行的比较政策计算，并与真实盈亏永久分账。
10. CVaR、DRO、Bayesian、stacking 和 change-point 等方法均作为有前提的版本化插件或 Challenger，不升级为普适 Core。

---

## 7. 建议的最小验收

在这些合同进入 V2 后，至少验证：

1. 任一仓位动作后，下一战略复核点仍存在一个满足硬风险的安全动作；否则候选失败。
2. 校准过期、适用市场状态变化或漂移触发后，数值概率、EV 和仓位授权自动撤销。
3. 聚合并发更新能够被预期修订号拒绝，且全事件重放与快照恢复得到相同状态摘要。
4. 单 Agent、现有集群和盲 Challenger 集群在完全相同的数据、工具、token、时间和风险预算下比较。
5. 机会成本比较政策在评价窗口开始前已经冻结，并且不使用后见最优动作。
6. 所有 UNKNOWN 都保持 UNKNOWN，不因 Agent 共识、优化器成功或默认安全偏好被静默转换为通过。

---

## 8. 最终边界

本文件能够支持的是：

- 把当前研究中较成熟的控制、概率、状态和多 Agent 原则编译为 V2 合同；
- 降低短周期越权、状态失忆、概率滥用、并发分叉、共识误判和后见机会成本污染；
- 为后续等预算、样本外和前向实验提供可证伪对象。

本文件不能证明：

- 超跌反弹或其他市场假说具有稳定预测能力；
- Agent 集群一定优于单 Agent；
- 任一风险度量或优化器在所有市场状态下最优；
- 回测、paper cycle 或合约完整性等于可盈利、可实盘或生产就绪；
- Theory Agent V2 已获得真实资金交易权限。

因此，正确的理论定位是：

> V2 使用持久战略状态、受约束的动态 Agent 和确定性风险内核组成可检验系统；不同动态方法以版本化 Challenger 进入，并通过点时数据边界、等预算和样本外证据竞争，而不存在预先宣称的普适最优理论。
