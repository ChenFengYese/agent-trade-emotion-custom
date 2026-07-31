# Path Risk & Staged Position Governance Challenger v0.1

Status: `E0_REVIEW_DRAFT`

Runtime authority: `NONE`

Paper authority: `NONE`

Live authority: `NONE`

ADD authority: `NONE_COUNTERFACTUAL_ONLY`

Primary authority retained: `CORE_TRADING_THEORY_v2_1.md`

Parent candidate:
`STRATEGIC_EPISODE_POSITION_GOVERNANCE_CHALLENGER_v0_1.md`

---

## 1. Finding

The current V2 candidate protects strategic continuity, separates core and
tactical lots, preserves reentry obligations, and maintains episode risk.

It does not yet solve this failure:

```text
high-level plan to add gradually
→ no frozen tranche triggers or reserved risk
→ each add becomes a new full market decision
→ more data and P&L increase cognitive load
→ only the initial entry and at most one adjustment occur
→ later qualified participation is missed or chased too late
```

This is not fixed by telling a human or model to be braver. It requires a
pre-registered path-payoff matrix, risk-budget allocation, tranche state
machine, current-price incremental evaluation, and attention-availability
contract.

This candidate defines those objects for E0 offline counterfactual testing.
It does not grant ADD permission.

---

## 2. Required separations

The system must keep separate:

1. strategic direction and premise validity;
2. possible market paths;
3. payoff under each path;
4. calibrated probability, ordinal confidence, or UNKNOWN probability;
5. account risk budget;
6. nominal position size;
7. current lot risk;
8. reserved but unused tranche budget;
9. new-tranche incremental risk/reward;
10. human attention availability;
11. actual venue execution authority.

The following are not interchangeable:

- a 3:1 reward/risk ratio;
- a 25% binary break-even probability;
- a claimed 40% success probability;
- positive expected value;
- a large nominal position;
- a large account-level worst-case loss;
- low-cost existing exposure;
- a safe new add at the current price.

---

## 3. Object model

```text
Account
├── AccountRiskBudgetEnvelope [1 active revision]
│   └── EpisodeRiskAllocationReceipt [0..n]
└── StrategicEpisode
    ├── CompetingHypothesisSet
    ├── PathPayoffMatrix [1..n revisions]
    ├── EpisodeRiskBudgetEnvelope [1 active revision]
    ├── PositionPathPlan [1 active revision]
    │   └── TranchePlan [1..N, bounded and pre-registered]
    │       ├── IncrementalActionEvaluation [0..n]
    │       └── TrancheTransitionReceipt [0..n]
    ├── AdjustmentQuotaContract [1 active revision]
    │   └── PlanAmendmentReceipt [0..n]
    ├── AttentionAvailabilityContract [1..n over time]
    ├── UnattendedSafetyEnvelope [0..n]
    └── PositionLotReference [0..n after reconciled fills]
```

Every object is immutable and digest chained. A new revision cannot rewrite a
historical plan.

---

## 4. PathPayoffMatrix

### 4.1 Mandatory path slots

At minimum:

- `FAILURE`
- `NORMAL_REBOUND`
- `TREND_CONTINUATION`
- `MOMENTUM_EXHAUSTION`
- `OTHER_OR_UNKNOWN`

An event-gap or jump path is separately mandatory when the instrument can gap
or when stop execution is not bounded.

### 4.2 Required fields

```yaml
schema_version:
path_payoff_matrix_id:
revision:
strategic_episode_id:
decision_cutoff:
decision_horizon:
account_equity_snapshot_ref:
position_path_plan_ref:
row_path_refs:
column_plan_refs:
includes_other_unknown: true
cell_refs:
probability_partition_proof_ref:
policy_digest:
previous_revision_ref:
matrix_digest:
```

Rows are paths. Columns are action/position plans, including:

- `NO_ACTION`;
- `PROBE_ONLY`;
- every registered staged plan;
- `REDUCE_OR_EXIT`;
- a qualified reentry counterfactual.

Each `PathPayoffCell` contains:

```yaml
cell_id:
path_id:
plan_id:
stage_sequence_ref:
tranche_activation_vector:
fill_outcome:
terminal_outcome:
exit_policy_ref:
exit_price_model:
execution_quality:
gross_payoff:
modeled_costs:
net_payoff:
account_pnl_interval:
episode_loss:
account_loss:
max_drawdown:
stress_loss:
tail_loss:
time_to_outcome:
data_status:
assumption_refs:
cell_digest:
```

A cell is a conditional result given a path and a plan. It is not the
probability of that path.

`probability_status` is:

- `CALIBRATED_OOS`;
- `ORDINAL_ONLY`;
- `UNKNOWN`.

Numeric expected value is forbidden unless the paths are mutually exclusive,
collectively exhaustive, include residual OTHER, and their probabilities are
calibrated out of sample under a frozen protocol.

### 4.3 Tranche path payoff

For tranche \(i\), path \(k\):

\[
\Pi_{ik}
=d_i q_i M_i(x_{ik}-e_i)-C_{ik},
\]

where:

- \(d_i\in\{+1,-1\}\) is side;
- \(q_i\) is reconciled quantity;
- \(M_i\) is contract multiplier;
- \(e_i\) is actual or frozen candidate entry fill;
- \(x_{ik}\) is the path-specific exit fill;
- \(C_{ik}\) includes entry/exit fees, funding when modeled, slippage, and
  non-duplicated costs.

Episode payoff:

\[
\Pi_k=\sum_i I_{ik}\Pi_{ik},
\]

where \(I_{ik}\) records whether tranche \(i\) actually activates under path
\(k\). A later tranche that never triggers cannot be counted as held.

### 4.4 Net RR

\[
L_{net}=\max(0,-\Pi_{stop}),\qquad
G_{net}=\max(0,\Pi_{target}),
\]

\[
RR_{net}=\frac{G_{net}}{L_{net}}.
\]

When modeled stop loss is zero because protection is above cost, the system
does not print infinite RR. It reports stress gap/tail loss or UNKNOWN.

### 4.5 Current-price forward RR

Existing low-cost exposure and a new add are separate actions.

For a candidate evaluated at current reference price \(m\):

\[
L_{forward}
=\max\left(
0,
-\left[dqM(s_{fill}-m)-C_{future,loss}\right]
\right),
\]

\[
G_{forward}
=\max\left(
0,
dqM(t_{fill}-m)-C_{future,win}
\right),
\]

\[
RR_{forward}=G_{forward}/L_{forward}.
\]

The original entry RR cannot substitute for the new tranche’s forward RR.
Unrealized profit on the original lot cannot make a poor new entry acceptable.

### 4.6 Break-even probability

Only in a binary net-gain/net-loss model:

\[
p_{BE}=\frac{L}{G+L}=\frac{1}{1+RR}.
\]

With a gross \(3R\) target, winning-path costs \(C_w\), and losing-path costs
\(C_l\):

\[
p_{BE}
=\frac{R+C_l}
{(3R-C_w)+(R+C_l)}.
\]

For multiple paths, break-even is:

\[
\sum_k p_k\Pi_k=0.
\]

It is generally a probability region, not one “win rate.”

If probabilities are not calibrated, report path payoffs and break-even
boundaries only. Do not report EV, Kelly size, or an “edge.”

---

## 5. SNDK illustration boundary

The user-supplied simplified illustration is:

\[
N=E/16=6.25\%E,
\]

\[
L_{gross}=10\%N=E/160=0.625\%E,
\]

\[
G_{gross}=30\%N=3E/160=1.875\%E,
\]

\[
RR_{gross}=3,\qquad p_{BE,gross}=25\%.
\]

This holds only when:

- one entry is exactly 1000;
- total notional is exactly \(E/16\);
- stop fills exactly 10% lower;
- all quantity exits at 1300;
- fees, funding, slippage, gaps, and partial fills are zero;
- only target and stop outcomes exist;
- 1300 was pre-registered rather than selected after the fact.

The known illustration also mentions entries at 1005 and 1070. Exact RR is
not identifiable without:

- both quantities and contract multiplier;
- whether \(1/16\) describes both trades together or each;
- common or separate stops and stress fills;
- pre-registered targets and partial-exit policy;
- fees, funding, slippage, and gap assumptions.

For equal quantities only, the average entry would be 1037.5 and 1300 is
approximately 25.3% above that average, not 30%. This is still not a valid
substitute for the missing actual quantities or a frozen target.

SNDK remains a seen interface illustration. Its later path cannot select the
tranche allocation or thresholds.

---

## 6. Account and episode risk envelopes

### 6.1 AccountRiskBudgetEnvelope

Episode risk alone cannot protect an account with multiple episodes, external
positions, pending orders, margin usage, and operational tail exposure.

```yaml
schema_version:
account_risk_budget_envelope_id:
account_snapshot_ref:
equity_reference:
hard_account_loss_cap:
episode_allocation_cap:
exogenous_position_reserve:
pending_order_reserve:
operational_tail_reserve:
margin_reserve:
unallocated_safety_buffer:
owner_authority_ref:
valid_from:
valid_until:
authority_scope: E0_SYNTHETIC_ONLY
previous_revision_ref:
digest:
```

```text
episode allocations
+ exogenous-position reserve
+ pending-order reserve
+ operational-tail reserve
+ margin reserve
+ unallocated safety buffer
<= hard account loss cap
```

The capital owner freezes this envelope. A market Agent cannot raise it.

### 6.2 EpisodeRiskAllocationReceipt

```yaml
schema_version:
episode_risk_allocation_receipt_id:
strategic_episode_id:
account_risk_budget_envelope_ref:
allocated_episode_risk:
prior_episode_allocations:
remaining_account_capacity:
decision_cutoff:
authority_scope: E0_SYNTHETIC_ONLY
receipt_digest:
```

Profit, exit, reentry, a new THI, or a new model call cannot automatically
increase this allocation.

### 6.3 EpisodeRiskBudgetEnvelope

```yaml
schema_version:
episode_risk_budget_envelope_id:
strategic_episode_id:
revision:
frozen_account_equity:
equity_snapshot_ref:
account_risk_budget_envelope_ref:
episode_risk_allocation_receipt_ref:
episode_risk_fraction:
episode_risk_cap:
core_risk_cap:
tactical_risk_cap:
hedge_risk_cap:
tranche_allocations:
risk_reuse_policy:
allocation_migration_policy:
portfolio_stress_policy_ref:
valid_from:
valid_until:
previous_revision_ref:
policy_digest:
envelope_digest:
```

The base equity and episode cap do not increase because the open trade is
profitable.

### 6.4 Planned tranche allocation

\[
B_{episode}=rE_0,
\]

\[
b_i=\alpha_iB_{episode},\qquad
\sum_i\alpha_i\le1.
\]

For per-unit stressed loss:

\[
\ell_i
=M_i|e_i-s_{i,stress\ fill}|
+c_{i,per\ unit}
+g_{i,gap\ buffer},
\]

\[
q_i\le b_i/\ell_i.
\]

An example such as `0.35R / 0.35R / 0.30R` means risk-budget fractions, not
nominal capital fractions. It is a configurable personal profile candidate,
not a universal constant.

If total episode risk were 0.625% of account equity, that example would reserve
approximately:

- 0.21875% account risk;
- 0.21875% account risk;
- 0.1875% account risk.

Their nominal sizes are equal to those percentages divided by their own
stressed stop distances. Different entry/stop geometry therefore produces
different nominal sizes.

### 6.5 Core episode risk remains authoritative

This candidate retains the Core episode-risk equation and all gross,
pending-order, fee, tail, and realized-loss treatment.

It adds a planning constraint:

```text
sum(pre-registered tranche risk caps) <= episode risk cap
and
current gross risk + pending risk <= episode risk cap
and
each tranche risk <= its own reserved cap
```

Unrealized profit:

- does not raise frozen equity;
- does not raise the episode cap;
- does not automatically release another tranche;
- does not offset the new tranche’s weak forward RR.

Stop tightening, closure, or allocation movement changes availability only
through the frozen risk-reuse policy or a separately accepted
`RiskBudgetRevisionReceipt`. Default E0 policy is no discretionary recycling.

### 6.6 Portfolio marginal risk

For joint stress path \(j\):

\[
\Delta L_j
=\max\left(
0,
L_{portfolio\ after,j}-L_{portfolio\ before,j}
\right).
\]

The add gate uses joint marginal risk, not isolated tranche RR alone.
Correlation, shared stops, jump exposure, and pending orders cannot be hidden
through netting.

---

## 7. PositionPathPlan

### 7.1 Required fields

```yaml
schema_version:
position_path_plan_id:
strategic_episode_id:
revision:
direction:
max_tranches:
max_adjustments:
account_risk_budget_envelope_ref:
episode_risk_budget_envelope_ref:
episode_risk_allocation_receipt_ref:
path_payoff_matrix_ref:
tranche_refs:
tranche_ordering:
predecessor_dependencies:
unregistered_action_policy: REJECT
risk_reuse_policy_ref:
attention_contract_policy_ref:
adjustment_quota_contract_ref:
valid_from:
valid_until:
previous_revision_ref:
policy_digest:
plan_digest:
```

The number of tranches is bounded. “At most three” may be chosen by a personal
profile, but is not a general theory constant.

### 7.2 TranchePlan

```yaml
schema_version:
tranche_id:
position_path_plan_id:
stage: INITIAL | CONFIRMATION | TREND
role: CORE | TACTICAL | HEDGE
parent_thi_ref:
risk_allocation:
activation_dependencies:
entry_trigger_predicates:
required_evidence_classes:
required_time_authority:
entry_geometry_ref:
stop_geometry_ref:
target_policy_ref:
path_payoff_matrix_ref:
minimum_forward_rr_policy:
minimum_value_policy:
maximum_slippage:
gap_stress_buffer:
expires_at:
allowed_attention_modes:
protection_atomicity_policy:
maximum_retries:
cancellation_predicates:
release_policy:
status:
digest:
```

`HEDGE` and ADD stages remain non-executable in E0.

### 7.3 Tranche lifecycle

```text
REGISTERED
→ ELIGIBLE
→ ARMED
→ COUNTERFACTUAL_FILLED
→ PROTECTED
→ PARTIALLY_CLOSED | CLOSED

REGISTERED/ELIGIBLE/ARMED
→ EXPIRED | CANCELLED | REJECTED
```

Every transition has a `TrancheTransitionReceipt`.

An expired or cancelled tranche cannot be revived because price later moves
in the desired direction. A new plan revision requires a new offline
chronology and cannot alter the old decision.

---

## 8. Incremental add gate

Every ADD candidate must pass all gates:

1. strategic status is ACTIVE; CHALLENGED does not permit new risk by default;
2. tranche was registered before its trigger;
3. trigger is satisfied, current, and not expired;
4. predecessor/dependency conditions pass;
5. evidence is PIT-admissible and has the required time-scale authority;
6. independent stop, target, invalidator, and horizon exist;
7. current-price forward payoff/RR passes the frozen policy;
8. tranche risk is within its reserved allocation;
9. episode, instrument, and portfolio joint stress limits pass;
10. liquidity, cost, margin, and venue constraints pass;
11. current attention mode permits the candidate;
12. entry and full protection can be atomically represented;
13. a separate accepted ADD protocol and permission envelope grant authority.

Gate 13 always fails for real execution under this E0 candidate.

An E0 replay may create `CounterfactualTrancheSelectionReceipt` with:

```yaml
authority_scope: OFFLINE_REPLAY
dispatchable: false
simulated_requested_risk:
```

It cannot create a paper/live action receipt.

The governance addendum is an extra layer. It cannot implicitly override Core
T-033 or the current PROBE_ONLY protocol.

---

## 9. Adjustment quota and plan amendment

Pre-registered stage execution is not the same as a discretionary change to
the plan.

### 9.1 AdjustmentQuotaContract

```yaml
schema_version:
adjustment_quota_contract_id:
strategic_episode_id:
max_discretionary_adjustments:
counted_intent_types:
exempt_protective_intent_types:
preplanned_stage_execution_counts:
target_extension_counts:
reentry_counts:
consumed_count:
reserved_adjustment_ref:
policy_digest:
digest:
```

A personal profile may set a bounded number, including one. This is not a
universal theory constant. For the Agent, the quota prevents silent plan drift;
it does not block any action already frozen in the staged plan.

Kill, stop, protection repair, account mismatch, timeout, and reconciliation
never consume quota and can never be blocked by it.

### 9.2 PlanAmendmentReceipt

Any discretionary change to a stage, allocation, geometry, target, exit, or
reentry plan must:

- atomically reserve quota;
- bind old and new plan digests;
- record evidence, reason, time authority, and permission;
- recompute account, episode, and portfolio risk;
- commit success/rollback idempotently;
- state whether quota was consumed.

An already crossed execution barrier cannot be cancelled by spending quota.
T-023 target extension must pass both its original gates and the frozen quota
policy when target extension is a counted action.

### 9.3 Clarifying “at most one adjustment”

The machine contract distinguishes:

- planned stage transitions, which execute the original plan;
- discretionary amendments, which alter the plan;
- mandatory protective actions, which override both.

Without this separation, a three-stage plan and a one-adjustment limit are
logically incompatible.

---

## 10. AttentionAvailabilityContract

### 10.1 Modes

`SUPERVISED`:

- candidate proposals may be evaluated;
- all normal governance and risk gates still apply.

`UNATTENDED_PROTECTED`:

- only pre-registered, machine-expressible paths are eligible;
- entry and full protection must be atomically bound;
- stale data, uncertain continuity, or missing ACK denies new risk;
- registered stop, reduce, exit, and kill behavior remains active.

`NO_NEW_RISK`:

- only hold, tighten, reduce, exit, or fail-closed actions;
- rest or unavailable attention cannot invalidate the strategic hypothesis.

### 10.2 Required fields

```yaml
schema_version:
attention_contract_id:
strategic_episode_id:
mode:
starts_at:
ends_at:
allowed_tranche_refs:
maximum_total_risk:
data_freshness_policy_ref:
scheduler_continuity_requirement:
entry_protection_atomicity:
required_ack_types:
failure_action:
next_supervised_review_at:
policy_digest:
digest:
```

If there is no trusted conditional-order/OCO/protection ACK interface,
unattended automatic ADD remains non-executable. E0 may simulate only.

The correct pre-rest transition is a risk-policy decision:

- retain protected core when risk is acceptable;
- reduce/cancel tactical or discretionary pending risk under the plan;
- enter NO_NEW_RISK when safe automation cannot be proven.

It is not a change of strategic opinion.

### 10.3 UnattendedSafetyEnvelope

Before an unattended window:

```yaml
schema_version:
unattended_safety_envelope_id:
attention_contract_ref:
open_lot_refs:
acked_stop_target_timeout_refs:
pending_order_refs:
protection_coverage:
maximum_unattended_worst_case_loss:
allowed_pre_registered_stage_refs:
forbidden_action_types:
data_and_ack_freshness:
failure_action:
digest:
```

If protection coverage, account reconciliation, ACK freshness, or a worst-case
bound cannot be proven, only `NO_NEW_RISK` and already frozen
protect/reduce/exit behavior remain eligible. Alerts do not substitute for
protection.

---

## 11. Bounded decision interface

Each review outputs:

1. is the strategic hypothesis still valid;
2. which path slot is currently supported;
3. current original-lot remaining stress risk;
4. unused but still valid tranche budget;
5. whether a registered tranche trigger is eligible;
6. total worst-case loss after the candidate;
7. candidate forward payoff vector and net RR;
8. allowed action;
9. next trusted review time;
10. which new evidence has strategic authority;
11. current attention mode;
12. explicit reason when a planned tranche expires or is denied.

The review does not reopen the entire theory unless a registered strategic
premise is challenged.

Floating P&L and subjective discomfort may be logged as behavior observations.
They are not market evidence and cannot change strategic state or add
authority.

---

## 12. Data requirements and unknowns

### 12.1 Required

- frozen account equity and episode risk base;
- every tranche’s risk allocation, role, trigger, dependency, expiry;
- candidate/actual fills, quantity, multiplier, stop and target geometry;
- fee, funding, slippage, gap, tail, and liquidity policies;
- portfolio/episode/instrument risk limits;
- full ordered intermediate bars;
- per-field available-at and source lineage;
- order, protection, cancel/replace, and ACK state for any execution claim;
- attention window and unattended capability.

### 12.2 Lawful acquisition

Real user fills, orders, ACKs, and account state require:

- the venue’s official read-only API; or
- an official exported order/trade/account history;
- explicit user authorization;
- immutable local capture and PIT lineage.

Public market endpoints cannot reconstruct private account state or queue
position.

### 12.3 Must remain UNKNOWN when absent

- SNDK entry quantities and exact combined geometry;
- whether 1300 was a pre-registered target;
- unsaved intrabar execution order;
- exact gap fill;
- unmodeled funding;
- true path probabilities;
- private venue ACK/queue state;
- participant psychology inferred from public aggregates;
- any current HYPE market state or suitable action not verified in this task.

The user-supplied HYPE discussion is an illustration of “existing core versus
new add.” This contract makes no current HYPE recommendation.

---

## 13. Evaluation and ablation

Existing A–G remain unchanged for attribution.

Add:

- `H = G + PATH_PAYOFF_MATRIX + RISK_BUDGET_ENVELOPE + STAGED_TRANCHES`
- `I = H + ATTENTION_AVAILABILITY_CONTRACT`

Required scenarios:

1. initial tranche fails immediately;
2. confirmation tranche triggers and reverses;
3. continuation without preferred pullback;
4. deep pullback then recovery;
5. false breakout add then failure;
6. normal rebound then exhaustion;
7. gap through stop;
8. unattended stale data;
9. entry and stop touched in one bar;
10. missed wake with intermediate trigger and reversal;
11. supervised→unattended transition;
12. price appreciation makes new tranche forward RR ineligible.

Functional metrics:

- risk-budget breach acceptance rate: 0;
- unregistered ADD acceptance rate: 0;
- unrealized-profit risk subsidy count: 0;
- unattended unprotected new-risk count: 0;
- future-data acceptance rate: 0;
- missed intermediate barrier count: 0;
- deterministic replay equality: 100%;
- mandatory path-slot payoff coverage: 100%.

Behavior metrics:

- registered/eligible/executed tranche count;
- eligible tranche missed due to attention;
- correct risk/expiry rejection count;
- unregistered discretionary adjustment rejection rate;
- core valid while under-participating duration;
- late-chase rejection rate.

Economic metrics remain separate:

- path-specific net payoff;
- maximum stress loss;
- account/episode/portfolio risk utilization;
- cost and turnover;
- drawdown and tail loss;
- opportunity capture relative to a pre-registered benchmark.

Without calibrated probabilities, no EV superiority claim is allowed.

---

## 14. Hard invariants

`SPR-001` — Every ADD is a registered tranche transition, never a free-text
impulse.

`SPR-002` — Total planned tranche risk does not exceed the episode cap.

`SPR-003` — Current risk plus pending risk never exceeds Core episode risk.

`SPR-004` — Existing unrealized profit does not raise the risk base or
subsidize a new tranche.

`SPR-005` — Every new tranche is evaluated at its current candidate price and
independent geometry.

`SPR-006` — A path payoff counts only tranches that activate under that path.

`SPR-007` — Numeric EV requires a valid calibrated, mutually exclusive,
exhaustive probability partition with OTHER.

`SPR-008` — Binary break-even probability is never reported as estimated
success probability.

`SPR-009` — Expired or unregistered tranche actions are rejected.

`SPR-010` — Rest/attention unavailability changes execution permissions, not
strategic truth.

`SPR-011` — Unattended new risk requires atomically registered protection and
trusted ACK/continuity.

`SPR-012` — Missing cost, gap, multiplier, quantity, or target inputs remain
UNKNOWN and cannot be filled from later outcomes.

`SPR-013` — Core T-033 and PROBE_ONLY remain authoritative; this candidate
grants no ADD permission.

`SPR-014` — SNDK later movement cannot choose tranche count, allocation, or
thresholds.

`SPR-015` — Current HYPE discussion creates no action contract or authority.

`SPR-016` — Every episode allocation fits inside an owner-frozen account risk
envelope that includes exogenous, pending, margin, operational, and safety
reserves.

`SPR-017` — Episode exit, profit, reentry, or model restart never reallocates
account risk without a new owner-authorized allocation receipt.

`SPR-018` — Planned stage execution, discretionary amendment, and mandatory
protection are separate action classes.

`SPR-019` — Every discretionary amendment atomically reserves quota and binds
old/new plan digests.

`SPR-020` — Protective and reconciliation actions are never blocked by an
adjustment quota.

`SPR-021` — Missing supervision cannot be retrospectively manufactured by
scheduler catch-up.

---

## 15. Acceptance before schema/reducer

Before this candidate may enter E0 implementation:

1. independent consistency review against Core T-033, PROBE_ONLY, episode
   risk, and the parent strategic candidate;
2. closed schemas and transition tables for all new objects;
3. proof that no object grants real ADD;
4. binary and multi-path formula tests;
5. tranche-risk, portfolio marginal-risk, and profit-non-recycling tests;
6. attention-mode transition tests;
7. SNDK calculation represented only as a bounded seen illustration;
8. H/I same-input ablation design;
9. explicit unknown behavior for absent account/execution data;
10. account-envelope allocation and external-position reserve tests;
11. planned-stage versus discretionary-adjustment quota tests;
12. unattended safety envelope and non-retrospective supervision tests.

Until these pass, the architecture may reserve module boundaries only.
Business reducers remain paused.
