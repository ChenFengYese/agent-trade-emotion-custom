# Strategic Episode & Position Governance Challenger v0.1

Status: `E0_CANDIDATE_REVIEWED_FOR_OFFLINE_IMPLEMENTATION`

Core acceptance: `NOT_ACCEPTED_AS_CORE_ADDENDUM`

Independent consistency review: `NO_BLOCKING_P0_FOR_SCHEMA_REDUCER`

Runtime authority: `NONE`

Paper authority: `NONE`

Live authority: `NONE`

Change class: `NEW_CANDIDATE_THEORY_CONTRACT`

Primary authority retained: `CORE_TRADING_THEORY_v2_1.md`

Applies to: offline deterministic design, synthetic transition tests, frozen point-in-time replay, and future shadow evaluation only.

Does not modify: Core v2.1, cycles 1–24, the SNDK incident record, portfolio history, automation configuration, prompts, thresholds, or any prior output.

---

## 1. Purpose

This candidate contract closes a specific gap between market analysis and action:

> a useful strategic hypothesis can exist while risk, execution, target management, and repeated reviews accidentally erase or strand that hypothesis.

The contract therefore governs the full path from point-in-time evidence to a position action while keeping five layers separate:

1. raw market evidence;
2. derived market analysis;
3. hypothesis and strategic episode state;
4. decision policy and permission;
5. portfolio execution.

It does not claim that the underlying market theory predicts profit. It defines how a machine must preserve, challenge, invalidate, execute, and evaluate a theory without silently changing its meaning.

---

## 2. Authority and conflict resolution

### 2.1 Authority order

Until this document is independently reviewed and accepted, authority remains:

1. immutable historical artifacts and their original point-in-time contracts;
2. `CORE_TRADING_THEORY_v2_1.md`;
3. accepted protocol and transaction artifacts bound to that Core version;
4. this document as a non-authoritative challenger;
5. design notes and shadow governance configurations.

This document must not be used to reinterpret or repair a historical decision.

### 2.2 Resolved candidate conflicts

The following resolutions are proposed for offline testing. None has paper authority.

| Conflict | Candidate resolution |
|---|---|
| Core T-023 permits conditional target extension, while the dynamic graph challenger forbids it | Preserve Core T-023 as the higher authority. Target extension is representable only in `PROFIT_LOCKED`, under a pre-frozen meta-policy, with positive absolute and relative value gates, no horizon extension, a versioned `GeometryRevisionReceipt`, and execution ACK before the old barrier is reached. At E0 the value gates are not calibrated, so permission is denied. |
| `PROBE → POSITION_CONFIRMED` suggests added risk, while post-fill risk is monotonic | A confirmed addition must be a new THI and a new lot with its own permission, while remaining inside the cumulative episode risk cap. It may not mutate the locked risk of an existing lot. At E0 all added-risk actions are denied. |
| Reentry contracts appear to imply automatic reentry, while the graph theory forbids automatic reentry | `ReentryContract` creates a review obligation and, if conditions pass, an eligibility event. It is never an order, risk approval, or action permission. |
| `HEDGE` is requested, while the current single-strategy-position and sign invariants do not define hedge accounting | Keep the role in the schema but set authority to `DISABLED_PENDING_SEPARATE_HEDGE_CONTRACT`. |

---

## 3. Non-claims

Acceptance of this contract would not establish:

- predictive validity;
- causal identification;
- calibrated probabilities;
- profitability;
- superiority to buy-and-hold;
- paper or live trading permission;
- applicability of a BTC time profile to another instrument;
- permission to activate the paused automation;
- permission to change any historical artifact.

The SNDK incident is a seen functional incident fixture. It may test whether a known failure is representable and prevented, but it may not be used as the only parameter-selection or success sample.

---

## 4. Canonical end-to-end flow

```text
PolicyEvent
→ freeze PointInTimeInformationSet
→ admit RawMarketEvidence
→ compute DeterministicMeasures
→ produce MultiScaleMarketState
→ update CompetingHypothesisSet
→ reduce StrategicEpisodeState
→ reduce PositionLots, Targets, Geometry, and Reentry obligations
→ propose TypedActionIntent
→ apply TimeframePromotionGate
→ apply StrategicTransitionGate
→ apply EpisodeRiskGate
→ apply ActionPermissionGate
→ produce GovernedActionReceipt and, in E0, no executable acceptance
→ optionally produce a separate CounterfactualPolicyReceipt
→ in E0, send only CounterfactualPolicyReceipt to an offline replay adapter
→ in a future separately authorized scope, send only a scope-matching accepted
  receipt to the correspondingly authorized execution adapter
→ record ACK, fills, state transition, ledger entries, and evaluation clocks atomically
```

Every arrow is a typed boundary. Narrative text may explain a result but may not replace any object, receipt, or transition.

---

## 5. Object model and cardinality

### 5.1 Aggregate structure

```text
Instrument
└── StrategicEpisode [0..n over time; at most 1 active per strategy and instrument]
    ├── Opportunity [1..n]
    │   ├── MechanismHypothesis / MHI [1..n]
    │   └── PathHypothesis / PHI [1..n]
    │       └── TradeHypothesis / THI [0..n]
    │           └── PositionLot [0..n]
    ├── ReentryContract [0..n]
    ├── ReviewClock [1..n]
    ├── GeometryVersion [0..n, immutable]
    └── TransitionReceipt [1..n]
```

### 5.2 Required separation

- A market episode is not a strategic episode.
- A strategic hypothesis is not a trade hypothesis.
- A position role is not an entry stage.
- A target event is not a strategic invalidation.
- An execution fill is not a theory-state transition.
- Reentry eligibility is not reentry permission.
- A report is not authoritative state.

### 5.3 Single-owner rule

Each authoritative object has exactly one semantic owner:

| Object | Owner |
|---|---|
| raw source record and lineage | evidence source adapter |
| admitted evidence and promotion receipt | evidence domain |
| MHI/PHI/THI and their state | hypothesis domain |
| strategic and exposure axes | strategic episode domain |
| lot role and binding | position governance domain |
| geometry version | geometry domain |
| reentry lifecycle | reentry domain |
| action permission | governance gate |
| cash, fills, fees, and actual lots | portfolio/execution adapter |
| immutable event bytes and commit lineage | event store/unit of work |

No language model, report renderer, summary, or scheduler owns these objects.

---

## 6. Point-in-time information contract

### 6.1 Required timestamps

Every external or derived datum must include:

- `observed_at`: when the represented event occurred;
- `available_at`: earliest time the system could lawfully consume it;
- `ingested_at`: when the runtime obtained it;
- `source_event_id` or a stable source key;
- `source_revision`, when the provider can revise history;
- `lineage_digest`.

A decision at `decision_cutoff` may use a datum only when:

```text
available_at <= decision_cutoff
```

Later prices, revisions, labels, reviews, and realized outcomes may only enter evaluation after their own `available_at`.

### 6.2 Data-quality states

An input field is one of:

- `OBSERVED`;
- `DERIVED`;
- `PROXY`;
- `MISSING`;
- `CONFLICTED`;
- `STALE`;
- `NOT_APPLICABLE`.

Missing data must remain visible. It may not be imputed by narrative certainty.

### 6.3 Inference from unavailable data

When a desired variable cannot be legally observed, the system may maintain multiple explicit path hypotheses:

```text
Unavailable construct
→ observable proxy set
→ competing mechanism interpretations
→ support predicates
→ falsifier predicates
→ confidence interval or ordinal confidence
→ next lawful evidence request
```

Each inference must record:

- the unavailable construct;
- lawful proxies used;
- alternative explanations;
- which observations would separate those explanations;
- whether the inference can affect strategy, risk, or execution;
- the legal acquisition route for the missing source, if one exists.

No proxy may be renamed as the unavailable construct. Public aggregates, for example, do not identify participant psychology.

---

## 7. Multi-time-scale authority

### 7.1 Instrument-specific profile

Each instrument and market structure requires an accepted `TimeframeAuthorityProfile`:

```yaml
profile_id:
instrument_id:
market_structure:
strategic_timeframes:
structural_timeframes:
risk_timeframes:
execution_timeframes:
review_clocks:
normal_range_policy_ref:
promotion_policy_ref:
valid_from:
valid_until:
evidence_refs:
status:
```

A BTC profile cannot be silently reused for SNDK or any other instrument. If no profile is frozen, strategic transitions and new risk are denied.

### 7.2 Permissions

| Signal authority | May do | May not do alone |
|---|---|---|
| strategic | create, challenge, invalidate, or close a strategic episode | bypass risk and execution gates |
| structural | change strategic confidence or request strategic review | directly send an order |
| risk | reduce exposure, tighten protection, or invoke an emergency exit | declare the hypothesis invalid |
| tactical | time entry, split size, reduce tactical exposure, improve execution | remove core strategic exposure or invalidate the episode |
| noise | be recorded for later calibration | change state or action |

### 7.3 Promotion

A lower-time-frame signal gains higher authority only through an immutable `PromotionReceipt` containing:

- source signal IDs;
- source and requested target authority;
- magnitude relative to a pre-frozen normal range;
- persistence across a pre-frozen independent window;
- independent evidence class confirmation;
- the exact strategic premise affected;
- event qualification;
- policy version;
- pass/fail/unknown verdict.

Failure, missing evidence, or plugin error yields `UNKNOWN` or `REJECTED`, never silent promotion.

---

## 8. Strategic episode aggregate

### 8.1 Two orthogonal axes

One six-value state would conflate the validity of a hypothesis with the amount of exposure. The authoritative aggregate therefore has two axes.

`strategic_status`:

- `ACTIVE`
- `CHALLENGED`
- `INVALIDATED`
- `CLOSED`

`exposure_status`:

- `FLAT`
- `EXPOSED`
- `RISK_REDUCED`
- `EXIT_PENDING`
- `RECONCILE_PENDING`

`ReentryContract.status` is a third, independent workflow object and is not an
exposure fact.

The requested workflow labels are deterministic projections, evaluated in the
priority order shown below:

| Priority | Workflow projection | Predicate |
|---|---|---|
| 1 | `CLOSED` | strategic=CLOSED, exposure=FLAT, no open order, reconciliation complete, no nonterminal reentry contract |
| 2 | `INVALIDATED` | strategic=INVALIDATED |
| 3 | `REENTRY_PENDING` | strategic in ACTIVE/CHALLENGED, authoritative CORE quantity is zero, and a nonterminal reentry contract exists |
| 4 | `RISK_REDUCED` | strategic in ACTIVE/CHALLENGED and exposure=RISK_REDUCED |
| 5 | `CHALLENGED` | strategic=CHALLENGED |
| 6 | `ACTIVE` | strategic=ACTIVE |

The projection is for workflow and presentation. Gates evaluate the two authoritative axes.

Legal combinations:

| Strategic status | Legal exposure states | Additional condition |
|---|---|---|
| ACTIVE | FLAT, EXPOSED, RISK_REDUCED, EXIT_PENDING, RECONCILE_PENDING | FLAT after prior CORE exit requires a nonterminal reentry contract; FLAT before first entry does not |
| CHALLENGED | FLAT, EXPOSED, RISK_REDUCED, EXIT_PENDING, RECONCILE_PENDING | same as ACTIVE |
| INVALIDATED | FLAT, EXPOSED, RISK_REDUCED, EXIT_PENDING, RECONCILE_PENDING | no new risk; all nonterminal reentry contracts are cancelled |
| CLOSED | FLAT only | all orders terminal, position zero, reconciliation complete |

Illegal combinations include CLOSED with any exposure or pending order,
INVALIDATED with new-risk authorization, and ACTIVE/CHALLENGED after a prior
CORE exit with neither authoritative CORE exposure nor a required reentry
contract.

### 8.2 Required aggregate fields

```yaml
schema_version:
strategic_episode_id:
strategy_id:
instrument_id:
opened_at:
decision_horizon:
strategic_hypothesis_id:
strategic_status:
exposure_status:
workflow_projection:
market_episode_state_ref:
execution_state_ref:
competing_hypothesis_set_ref:
premise_set:
hard_invalidator_set:
soft_challenge_set:
timeframe_authority_profile_ref:
active_lot_refs:
active_geometry_refs:
open_reentry_contract_refs:
review_clock_refs:
previous_accepted_state_ref:
previous_decision_ref:
latest_review_update_ref:
pending_verification_items:
cumulative_episode_risk:
episode_risk_cap:
last_transition_receipt_ref:
previous_state_digest:
state_digest:
```

Every aggregate reference uses:

```yaml
object_id:
revision:
digest:
available_at:
decision_cutoff:
```

All references in one aggregate must bind the same `decision_cutoff`, and each
referenced `available_at` must not exceed it. Mixed-cutoff aggregates are
rejected.

For one instrument and strategic episode, accepted aggregate versions form one
contiguous chain. A candidate with a missing or mismatched
`previous_accepted_state_ref` or `previous_state_digest` is rejected. The next
step must consume the prior accepted state, decision, review update,
invalidators, challenges, pending verification items, and state digest; it may
not rebuild continuity from the current snapshot alone.

### 8.3 Strategic transition requirements

`ACTIVE → CHALLENGED` requires:

- admitted evidence;
- an exact premise mapping;
- sufficient authority or a valid promotion receipt;
- a reason code;
- a next review clock.

`ACTIVE/CHALLENGED → INVALIDATED` requires:

- at least one pre-registered hard invalidator, or an accepted theory-defined compound invalidation rule;
- admissible point-in-time evidence;
- the required time-scale authority;
- an `InvalidationReceipt`;
- cancellation of all old reentry contracts.

`INVALIDATED → ACTIVE` is forbidden. A new direction or renewed thesis creates
a new strategic episode only after the old episode has closed under Section
8.4 and the required cooldown receipt exists.

`ACTIVE/CHALLENGED → CLOSED` is permitted only when:

- the decision horizon ends;
- the opportunity is completed under its accepted close rule;
- or administrative closure occurs without claiming invalidation.

`INVALIDATED → CLOSED` is required after every order is terminal, net strategy
position is zero, portfolio reconciliation is complete, and all old reentry
contracts are cancelled. The terminal state permanently records
`closure_reason=INVALIDATED`.

### 8.4 Exposure transition requirements

Exposure states are derived:

```text
FLAT
  iff reconciled net strategy quantity = 0
  and no pending entry/exposure quantity exists

RISK_REDUCED
  iff reconciled net strategy quantity != 0
  and 0 <= current gross frozen-risk exposure < frozen reference exposure

EXPOSED
  iff reconciled net strategy quantity != 0
  and the RISK_REDUCED predicate is false
  and no exit/reconciliation state has priority

EXIT_PENDING
  iff an accepted nonterminal exit order exists

RECONCILE_PENDING
  iff portfolio or order truth cannot be proven
```

If current gross frozen-risk exposure exceeds the frozen reference exposure
without separate accepted added-risk authority, the state is
`RECONCILE_PENDING` with a risk-breach reason, not EXPOSED.

The frozen reference comes from an immutable `ExposureReferenceReceipt`
created at the first reconciled PositionLock, or at a separately authorized
reentry/addition. It records reference quantities, gross worst-case risk,
portfolio snapshot, decision cutoff, permission digest, and prior reference.
It classifies exposure only; it never resets episode risk or consumed loss.

The transition relation is closed:

| From | To | Required cause |
|---|---|---|
| FLAT | EXPOSED | first or reentry fill reconciled and reference receipt committed |
| FLAT | RECONCILE_PENDING | unexpected position/order or account mismatch |
| EXPOSED | RISK_REDUCED | quantity/risk is lawfully reduced below the frozen reference |
| RISK_REDUCED | EXPOSED | restoration under separately accepted authority or a newly accepted reference after reentry/addition |
| EXPOSED/RISK_REDUCED | EXIT_PENDING | accepted nonterminal exit request |
| EXIT_PENDING | EXPOSED/RISK_REDUCED | exit reject, cancel, or no-fill and reconciled residual exposure |
| EXIT_PENDING | RECONCILE_PENDING | fill, unknown order state, or account result still needs reconciliation |
| EXIT_PENDING | FLAT | full exit and reconciliation commit atomically |
| RECONCILE_PENDING | FLAT | reconciliation proves zero strategy quantity and no pending exposure |
| RECONCILE_PENDING | EXPOSED/RISK_REDUCED | reconciliation proves residual exposure and derives its risk state |
| any exposure state of a non-CLOSED aggregate | RECONCILE_PENDING | account mismatch or unprovable portfolio truth |
| EXPOSED/RISK_REDUCED | FLAT | a fill and reconciliation commit atomically without an observable pending interval |

A surviving thesis with zero authoritative CORE quantity requires:

- strategic status still ACTIVE or CHALLENGED;
- an atomically opened `ReentryContract`.

Reentry from FLAT or tactical-only residual exposure to authoritative CORE
exposure requires:

- reentry eligibility;
- a new THI;
- a new risk decision;
- a new governed action receipt;
- an acknowledged fill.

A terminal reentry contract does not itself close an episode. Episode closure
still requires the strategic and execution conditions above. A nonterminal
contract may not disappear merely because no action was taken for several
cycles.

### 8.5 TransitionReceipt

Every accepted change to either axis must produce:

```yaml
schema_version:
transition_receipt_id:
strategic_episode_id:
previous_state_ref:
previous_state_digest:
new_state_ref:
new_state_digest:
strategic_status_before:
strategic_status_after:
exposure_status_before:
exposure_status_after:
added_evidence_refs:
removed_evidence_refs:
trigger_rule_ref:
timeframe_authority_profile_ref:
promotion_receipt_refs:
decision_cutoff:
reason_codes:
policy_digest:
receipt_digest:
```

No transition is accepted when this receipt is absent, when the previous state
does not match the accepted chain head, or when evidence is removed without a
registered expiry, conflict, or correction reason.

### 8.6 Compatibility with the prior A/B/C/D view

The prior four-state view remains a derived compatibility projection:

| Prior label | Candidate derivation |
|---|---|
| `A_VALID` | strategic=ACTIVE with no active tactical-disturbance reason |
| `B_TACTICAL_DISTURBANCE` | strategic=ACTIVE plus an admitted `TACTICAL` or `RISK` reason; exposure may or may not be RISK_REDUCED |
| `C_CHALLENGED` | strategic=CHALLENGED |
| `D_INVALIDATED` | strategic=INVALIDATED |

`B_TACTICAL_DISTURBANCE` is not recoverable from exposure alone. It is a joint
projection of strategic state, admitted reason class, and current behavior.
`CLOSED` has no prior A/B/C/D equivalent.

---

## 9. Competing hypotheses and continuity

### 9.1 Persistent set

Every strategic episode maintains a versioned competing hypothesis set. At least:

- one primary path;
- zero or more plausible alternatives;
- one null/no-edge path when logically applicable.

Each path records:

- mechanism;
- expected time horizon;
- expected path, not only terminal direction;
- support predicates;
- falsifier predicates;
- observation obligations;
- current ordinal confidence or calibrated probability, if calibration exists;
- prior revision reference.

### 9.2 Update rule

Each event produces a delta:

```text
previous hypothesis set
+ newly admitted evidence
+ explicit missing/conflicted evidence
→ revised weights and predicates
```

The system may not regenerate a new independent market essay and discard the previous set. Unchanged hypotheses remain unchanged. A confidence reduction must identify:

- the exact new evidence;
- the premise or path component affected;
- the update rule;
- the old and new value;
- whether the change affects strategy, exposure, or execution.

### 9.3 Deletion rule

A hypothesis leaves the active set only by:

- explicit invalidation;
- horizon expiry;
- merge with an equivalently defined hypothesis and full lineage;
- episode closure.

Summary compression, context limits, missing text, or a new model call are not valid deletion events.

---

## 10. Position lots: role and stage

### 10.1 Orthogonal dimensions

`role`:

- `CORE`
- `TACTICAL`
- `HEDGE`

`entry_stage`:

- `PROBE`
- `POSITION_CONFIRMED`

A tactical lot may be a probe or a confirmed lot. A core lot may also be a probe or confirmed lot. These labels cannot substitute for each other.

### 10.2 PositionLot reference

```yaml
lot_id:
instrument_id:
strategic_episode_id:
parent_thi:
role:
entry_stage:
side:
max_authorized_quantity:
reconciled_quantity_projection:
reconciled_entry_price_projection:
portfolio_snapshot_ref:
projection_as_of:
opened_at:
risk_budget:
position_lock_ref:
active_geometry_version_ref:
active_geometry_regime_projection:
active_geometry_valid_from_projection:
active_geometry_valid_until_projection:
active_geometry_invalidation_predicates_projection:
active_geometry_replacement_policy_ref_projection:
exit_policy_ref:
reentry_policy_ref:
status:
```

Actual cash, quantity, fill, and fee truth remain owned by the portfolio adapter. The strategic domain holds immutable references and reconciled projections only.

`reconciled_quantity_projection` is derived from the referenced portfolio
snapshot. The strategic domain cannot edit it or represent it as an
authoritative fill.

All `active_geometry_*_projection` fields are read-only projections of
`active_geometry_version_ref`. Geometry domain remains their sole authority.

### 10.3 Role permissions

`CORE`:

- represents exposure intended to capture the accepted strategic horizon;
- cannot be removed by a tactical signal alone;
- may be reduced for accepted risk reasons without invalidating the thesis;
- if fully removed while the thesis survives, must open reentry review atomically.

`TACTICAL`:

- optimizes execution and path-specific exposure;
- may be reduced or exited on tactical authority;
- cannot change strategic status.

`HEDGE`:

- schema only;
- action authority is `DISABLED_PENDING_SEPARATE_HEDGE_CONTRACT`;
- must not be simulated as enabled when measuring V2 acceptance.

### 10.4 Added risk

After a lot has a `PositionLock`, its risk budget cannot increase. `POSITION_CONFIRMED` or any addition requires:

- a new THI;
- a new lot;
- a new permission decision;
- updated cumulative episode risk that remains within the original episode cap;
- no reset of consumed risk due to a new THI, reentry, or model call.

These are necessary governance conditions, not ADD authority. At E0 this path
is schema-valid but permission-denied. It remains disabled in every later
scope unless a separate accepted ADD protocol, calibrated evidence, and
permission envelope explicitly authorize it and define the limited override,
if any, to Core T-033.

### 10.5 One net strategy position

The Core single-position constraints remain authoritative:

- all non-HEDGE lots in one strategic episode have the episode direction;
- multiple lots are internal accounting partitions of one net strategy
  position, not independent strategy positions;
- an opposite-direction non-HEDGE lot is invalid;
- an exit cannot automatically reverse the sign of the net position;
- a new same- or opposite-direction episode cannot receive new risk until the
  old episode is terminal, every order is terminal, the position is zero,
  reconciliation is complete, and a `CooldownReceipt` exists;
- this challenger grants no same-direction cooldown exception. A future
  accepted protocol must explicitly define one if required.

Generic fixed targets may dispose of `TACTICAL` quantity only by default.
Removing the final `CORE` quantity requires one of:

- accepted strategic invalidation;
- an account-level risk limit with a simultaneously opened reentry contract
  when the strategic thesis survives;
- formal strategic episode completion.

---

## 11. Target semantics

### 11.1 Target kinds

`EXECUTION_BARRIER`:

- represents an accepted executable instruction;
- when reached, the execution adapter applies the already accepted order semantics;
- a later language-model review cannot retroactively decide to ignore the barrier.

`MANAGEMENT_CHECKPOINT`:

- schedules a review;
- does not itself create an order or fill;
- may result in hold, reduce, tighten, or a candidate target revision.

A legacy or generic “fixed target” with no frozen role, quantity, and execution
semantics is not silently upgraded into an execution order. In a new V2
contract it defaults to `MANAGEMENT_CHECKPOINT`. A target becomes an
`EXECUTION_BARRIER` only when the accepted pre-trade contract binds its lot
role, quantity, price rule, and order behavior.

### 11.2 TargetReachedEvent

```yaml
schema_version:
event_id:
strategic_episode_id:
lot_id:
position_role:
target_id:
target_kind:
geometry_version:
observed_at:
available_at:
source_sequence:
crossing_evidence_refs:
execution_order_ref:
fill_status:
remaining_horizon:
computed_policy_ref:
event_digest:
```

`allowed_transition_set` is computed from the accepted policy and state; it is
not trusted from an external event payload.

Target-kind transitions are closed:

| Target kind | Permitted direct result | Forbidden at crossing |
|---|---|---|
| `EXECUTION_BARRIER` | execute the pre-frozen order semantics; record fill, partial fill, reject/unknown, and reconciliation | HOLD, target extension, quantity/role change, or a new discretionary exit decision |
| `MANAGEMENT_CHECKPOINT` | emit a candidate intent for HOLD_CORE, TAKE_PARTIAL_PROFIT, TRAIL_CORE, TIGHTEN_STOP, target revision, or strategic review | direct fill or portfolio mutation |

It never implies strategic invalidation.

At a `MANAGEMENT_CHECKPOINT`, the decision reducer must explicitly compare:

- trend continuation;
- normal pullback;
- momentum exhaustion;
- trend failure.

The resulting action may be partial tactical profit-taking, preservation or
trailing of core exposure, tighter protection, a candidate dynamic target
revision, or strategic exit if an independent invalidation rule passes.

Once an `EXECUTION_BARRIER` is crossed, every target revision without a
confirmed prior ACK is stale and cannot prevent execution of the old barrier.

### 11.3 PostTargetHypothesisReviewReceipt

Every management-checkpoint review has four fixed slots:

```yaml
schema_version:
post_target_review_receipt_id:
strategic_episode_id:
target_event_ref:
decision_cutoff:
hypothesis_slots:
  TREND_CONTINUATION:
    verdict:
    hypothesis_ref:
    evidence_refs:
  NORMAL_PULLBACK:
    verdict:
    hypothesis_ref:
    evidence_refs:
  MOMENTUM_EXHAUSTION:
    verdict:
    hypothesis_ref:
    evidence_refs:
  TREND_FAILURE:
    verdict:
    hypothesis_ref:
    evidence_refs:
policy_digest:
selected_candidate_intent_ref:
strategic_invalidation_receipt_ref:
previous_state_digest:
receipt_digest:
```

Each verdict is `SUPPORTED | CHALLENGED | REJECTED | UNKNOWN`. The
deterministic governance reducer signs the comparison result; the language
model may only propose evidence mappings.

All four slots are mandatory. A missing slot invalidates the receipt. If any
required slot is UNKNOWN, the default is no new risk and no target extension;
the system may keep core, tighten protection, or reduce tactical exposure
within already accepted authority. `EXIT_STRATEGIC` additionally requires an
independent accepted invalidation receipt; this review cannot manufacture one.

### 11.4 Target extension under T-023

Candidate representation of Core T-023 requires all of:

1. the lot is already in `PROFIT_LOCKED`;
2. the original policy registered extension eligibility before entry;
3. the absolute expected-value lower bound of remaining exposure is positive;
4. the relative value over immediate exit passes the pre-frozen margin;
5. stop protection is not loosened;
6. decision horizon is not extended;
7. a new immutable geometry version is created;
8. a `GeometryRevisionReceipt` is accepted;
9. the execution venue acknowledges replacement before the old barrier is reached.

Until calibration and acceptance of items 3–4, `EXTEND_WITH_RECEIPT` is denied.

If the old barrier is reached before replacement ACK, the old barrier remains authoritative.

---

## 12. Geometry lifecycle

### 12.1 Immutable versions

Every geometry version contains:

```yaml
geometry_version_id:
parent_geometry_version_id:
strategic_episode_id:
lot_id:
created_at:
available_at:
entry_reference:
regime:
valid_from:
valid_until:
stop_barrier:
target_set:
horizon_end:
normal_range_policy_ref:
invalidation_predicates:
replacement_policy_ref:
change_reason_code:
supporting_evidence_refs:
analysis_geometry_status:
execution_barrier_status:
activation_authority:
governance_activation_receipt_ref:
venue_ack_ref:
digest:
```

No version is edited in place.

When regime migration invalidates a static entry zone or support anchor, the
analysis component becomes `STALE_FOR_NEW_DECISIONS`, and a new dynamic
analysis geometry must be built from then-available structure under
`replacement_policy_ref`. The old distant zone cannot remain an indefinite
reason to reject reentry.

That analytical invalidation never terminates an ACKed stop or executable
target protecting an existing position. Its execution component remains
`ACTIVE_PROTECTION` until replacement ACK, actual trigger, or the lot closes.
Only an unfilled candidate geometry or a closed lot may make the complete
version immediately terminal.

### 12.2 Lifecycle

Analysis/checkpoint lifecycle:

```text
DRAFT → PROPOSED → ACTIVE_ANALYSIS
ACTIVE_ANALYSIS → STALE_FOR_NEW_DECISIONS | SUPERSEDED | EXPIRED
```

`ACTIVE_ANALYSIS` requires a deterministic governance activation receipt. It
never changes an exchange order.

Executable-barrier lifecycle:

```text
NONE → PENDING_VENUE_ACK → ACTIVE_PROTECTION
ACTIVE_PROTECTION → SUPERSEDED | TRIGGERED | CANCELLED
PENDING_VENUE_ACK → REJECTED | ACK_TIMEOUT | HALTED_RECONCILE
```

An executable version becomes `ACTIVE_PROTECTION` only after a venue ACK
proves that the old order was cancelled or atomically replaced. Old
ACTIVE_PROTECTION→SUPERSEDED and new PENDING_VENUE_ACK→ACTIVE_PROTECTION are
one transaction. If ACK ordering relative to a barrier crossing cannot be
proved, the old barrier and any resulting fill remain authoritative. Reject,
timeout, unknown order state, or inconsistent cancel/replace state enters
`HALTED_RECONCILE` when protection cannot be proven.

A management checkpoint therefore uses `activation_authority=GOVERNANCE`;
stop and executable-target geometry uses
`activation_authority=VENUE_ACK`. Turning a checkpoint decision into an
executable barrier requires a separate venue-ACK transition.

### 12.3 Monotonic rules

- stops may tighten but may not loosen after PositionLock;
- horizon may shorten but may not lengthen;
- target movement follows Section 11.4 only;
- a new THI does not mutate an old lot’s geometry;
- strategy invalidation triggers exit handling but does not rewrite old geometry.

### 12.4 GeometryRevisionReceipt

```yaml
schema_version:
geometry_revision_receipt_id:
strategic_episode_id:
lot_id:
old_geometry_ref:
old_geometry_digest:
new_geometry_ref:
new_geometry_digest:
activation_authority:
governance_activation_receipt_ref:
request_id:
cancel_request_id:
cancel_ack_id:
replace_request_id:
replace_ack_id:
fill_ids:
authority_scope:
reason_codes:
t023_absolute_value_gate:
t023_relative_value_gate:
state_before:
state_after:
requested_at:
effective_at:
stale_state_verdict:
previous_receipt_digest:
receipt_digest:
```

For `activation_authority=GOVERNANCE`, a missing governance activation receipt
rejects the revision. For `activation_authority=VENUE_ACK`, a missing venue ACK
rejects it. Stale state or an already crossed old executable barrier also
rejects the revision. A receipt records the outcome; it does not manufacture
authority.

---

## 13. Reentry contract

### 13.1 Purpose

The contract prevents a risk or tactical exit from becoming an unexamined permanent strategic exit.

It does not force a trade.

### 13.2 Required fields

```yaml
schema_version:
reentry_contract_id:
strategic_episode_id:
exit_action_receipt_ref:
exit_reason_class:
strategic_status_at_exit:
opened_at:
earliest_review_at:
latest_review_at:
eligibility_predicates:
disqualifying_predicates:
required_evidence_classes:
pullback_reentry_predicates:
continuation_reentry_predicates:
time_review_predicates:
dynamic_anchor_policy_ref:
risk_budget:
candidate_size_policy_ref:
review_clock_ref:
status:
deferral_count:
max_deferrals:
last_evaluation_ref:
terminal_reason:
digest:
```

### 13.3 Lifecycle

| From | To | Required cause |
|---|---|---|
| OPEN | DUE | earliest or mandatory review clock reached |
| OPEN/DUE/ELIGIBLE | CANCELLED_INVALIDATED | strategic status becomes INVALIDATED |
| OPEN/DUE/ELIGIBLE | CANCELLED_CLOSED | episode closes for a non-invalidation terminal reason |
| DUE | ELIGIBLE | one frozen pullback, continuation, or time-review route passes |
| DUE | OPEN | explicit UNKNOWN deferral allowed by the frozen contract and `deferral_count < max_deferrals` |
| ELIGIBLE | DUE | current-cutoff evidence no longer passes eligibility but the contract remains reviewable |
| OPEN/DUE/ELIGIBLE | EXPIRED | expiry rule reached or UNKNOWN occurs with no frozen deferral authority |
| ELIGIBLE | EXECUTED | the new THI receives separate action permission and the required partial/core reentry fill is reconciled |

`ELIGIBLE` means only that a new THI may be proposed. It does not mean:

- an order exists;
- risk is approved;
- price is acceptable;
- the strategic status is ACTIVE rather than CHALLENGED;
- the prior exit was wrong.

Every reentry action proposal must re-evaluate eligibility and disqualifying
predicates at its current decision cutoff. A past ELIGIBLE state is not a
permanent entitlement. If the current predicates fail, the contract returns
to DUE or expires under its frozen policy.

### 13.4 Mandatory evaluation

At `latest_review_at`, the system must emit exactly one:

- eligibility evaluation;
- explicit unknown with a new allowed review clock, if the frozen contract permits deferral;
- terminal cancellation/expiry reason.

Silence, summary loss, a paused model call, or repeated `WAIT` is not a valid result.

The contract must represent three independent lawful routes:

- pullback reentry;
- continuation reentry when no preferred pullback occurs;
- mandatory time-based review at the latest review clock.

The third route does not force an order, but it must reconsider a minimum probe
under the frozen risk budget instead of indefinitely waiting for obsolete
geometry.

The trigger is uniform: authoritative strategic `CORE` quantity reaches zero
while strategic status remains ACTIVE or CHALLENGED. Tactical residual
quantity may remain, but it does not satisfy the missing CORE participation
obligation. A partial reentry satisfies the contract only when its accepted
policy identifies the fill as the required minimum CORE probe and the fill is
reconciled.

If `max_deferrals` is not frozen, UNKNOWN terminates as `EXPIRED_UNKNOWN`;
unbounded deferral is forbidden.

The strategic `→ INVALIDATED` transition and terminal cancellation of every
nonterminal reentry contract occur in one atomic state transaction.

---

## 14. Action policy

### 14.1 Typed action intent

```yaml
schema_version:
action_intent_id:
decision_cutoff:
strategic_episode_id:
parent_thi:
lot_refs:
intent_type:
strategic_status_before:
exposure_status_before:
reason_class:
reason_codes:
evidence_refs:
promotion_receipt_refs:
geometry_refs:
reentry_contract_ref:
requested_quantity:
requested_risk_delta:
expected_state_delta:
candidate_digest:
```

### 14.2 Intent registry

Risk-neutral or risk-reducing candidates:

- `HOLD`
- `HOLD_CORE`
- `NO_NEW_RISK`
- `REDUCE_TACTICAL`
- `TAKE_PARTIAL_PROFIT`
- `REDUCE_CORE_RISK`
- `TRAIL_CORE`
- `EXIT_ROLE`
- `EXIT_ALL_INVALIDATED`
- `EXIT_STRATEGIC`
- `TIGHTEN_STOP`
- `ARM_REENTRY_REVIEW`
- `CREATE_REENTRY_CONTRACT`
- `CANCEL_REENTRY`
- `INVALIDATE_OLD_GEOMETRY`
- `REBUILD_DYNAMIC_GEOMETRY`

New-risk or geometry-expanding candidates:

- `OPEN_PROBE`
- `ADD_TACTICAL`
- `ADD_CORE_CONFIRMED`
- `REENTER_PROBE`
- `REENTER_PARTIAL`
- `EXTEND_TARGET`
- `OPEN_HEDGE`

### 14.3 Decision gates

Every candidate passes, in order:

1. schema and lineage gate;
2. point-in-time gate;
3. prior-state continuity gate;
4. evidence-admission gate;
5. time-scale authority/promotion gate;
6. strategic transition gate;
7. geometry gate;
8. reentry gate, when relevant;
9. episode and portfolio risk gate;
10. runtime permission gate;
11. stale-state and idempotency gate.

Only the final gate may produce a scope-specific receipt. At E0 the
authoritative `GovernedActionReceipt` is limited to:

```yaml
status: DENIED | UNKNOWN | ABSTAIN
authority_scope: E0_NO_ACTION_AUTHORITY
dispatchable: false
max_risk: 0
```

A separate replay-only object may record a simulated policy choice:

```yaml
schema_version:
counterfactual_policy_receipt_id:
candidate_intent_ref:
status: COUNTERFACTUAL_SELECTED | COUNTERFACTUAL_REJECTED
authority_scope: OFFLINE_REPLAY
dispatchable: false
simulated_requested_risk:
frozen_policy_digest:
frozen_input_digest:
receipt_digest:
```

The offline replay adapter consumes only `CounterfactualPolicyReceipt`.
Paper/live adapters reject both E0 objects. A counterfactual selection cannot
be confused with action acceptance and may simulate nonzero requested risk
without claiming real risk authority.

### 14.4 Abstention

`ABSTAIN_WITH_OBLIGATION` is a review outcome, not an order. It must include:

- the unresolved predicate;
- the missing evidence;
- the next lawful acquisition or observation route;
- a bounded review clock;
- permitted protective action for existing exposure.

It cannot leave new risk implicitly authorized and cannot strand an active reentry contract.

---

## 15. Episode and portfolio risk

### 15.1 Separate ledgers

The system tracks:

- lot locked risk;
- current portfolio worst-case risk;
- cumulative risk consumed by the strategic episode;
- realized P&L;
- unrealized P&L;
- fees and transaction costs;
- benchmark holding return;
- opportunity loss relative to that benchmark.

Opportunity loss is an evaluation metric, not cash loss. It may not alter historical P&L.

### 15.2 Risk-cap persistence

The strategic episode risk cap is frozen when the episode receives action eligibility. It cannot be reset by:

- a new cycle;
- a new THI;
- a reentry;
- a new lot;
- a model restart;
- a state summary;
- a target revision.

The authoritative Core episode-risk equation is retained:

\[
R_{episode}=L_{realized}^{-}
+\sum_j q_j\max\{0,s(P_{e,j}-S_{ack,j})\}
+\sum_j(C_{exit\ stress,j}+Tail_j)
+R_{pending}
\le R_{episode}^{max},
\]

where:

\[
L_{realized}^{-}=\sum_j\max(0,-PnL_{realized,j}^{net}).
\]

Risk is computed gross across non-HEDGE lots. Cross-lot netting may not erase
worst-case risk. Realized loss is never recycled into available episode risk;
profits do not replenish the cap. Pending entry quantity, late fills, exits,
fees/funding where applicable, stressed exit cost, and tail exposure must be
represented exactly once under the accepted Core accounting policy.

Every `PositionLock` records:

```yaml
position_lock_id:
strategic_episode_id:
lot_id:
side:
q_auth:
max_authorized_quantity:
entry_fill_vwap:
initial_stop_ref:
initial_target_refs:
horizon_end:
permission_digest:
portfolio_snapshot_ref:
locked_at:
digest:
```

`q_auth` is the cumulative quantity at the first authoritative nonzero fill.
After that fill, authorized quantity for the existing lot can only decrease.
The remainder is cancelled and remains in `R_pending` until cancel ACK.
Late fill is protected first and then reduced-only back to no more than
`q_auth`; an inconsistent or unprotected position enters reconciliation/halt.

A new lot may not reuse exited risk or bypass the gross episode equation.
More importantly, this governance contract never grants ADD authority.
`ADD_TACTICAL` and `ADD_CORE_CONFIRMED` remain `DISABLED` unless a separate,
accepted, calibrated ADD protocol and permission envelope explicitly define
their limited relationship to Core T-033. The governance gates are additional
to Core data, calibration, EV, liquidity, protection, risk, and reconciliation
gates; they do not replace them.

### 15.3 Empty-position cost

Flat exposure has zero direct market P&L but not zero evaluation consequence. Evaluation must separately score:

- avoided downside;
- foregone upside;
- time spent flat while the strategic thesis remained eligible;
- unjustified exit;
- reentry delay;
- drawdown.

No single one of these automatically proves a decision correct.

---

## 16. Event-driven scheduler

### 16.1 Scheduler role

The scheduler wakes deterministic reducers. It does not decide market direction.

Valid wake events include:

- new admitted market evidence;
- bar or session close required by the authority profile;
- target, stop, or horizon barrier;
- execution ACK/fill/reject;
- review clock due;
- reentry review due;
- trusted material event;
- data-integrity or risk emergency.

An hourly timer may be one review source, but it is not the core strategy loop.
Strategic clocks normally bind accepted closed higher-time-frame bars such as
4H/1D, while execution may use 1H/15M or a qualified event only when the
instrument-specific profile says so.

The scheduler must compare expected and completed slots. Every missing slot
produces a `ScheduleGapReceipt`; all closed bars since the last processed
barrier cursor are fetched and replayed in order before the cursor advances.
Skipping directly to the latest bar is forbidden.

### 16.2 Barrier priority

When a reliable same-source sequence proves real causal order, that order is
retained and is never reordered. Core priority applies only to the same
event-time or to events inside one frozen snapshot that cannot be totally
ordered. Within that boundary, source sequence cannot lower the priority of a
kill, account mismatch, stop, or protection repair.

For simultaneous or cross-source events that cannot be totally ordered, the
Core priority is authoritative:

```text
KILL/ACCOUNT_MISMATCH
→ STOP_HIT
→ PROTECTION_REPAIR
→ STRUCTURE_EXIT
→ TARGET_HIT
→ TIMEOUT
→ BARRIER_UPDATE
→ NO_CHANGE
```

When only OHLC data show that multiple barriers were touched within the same bar and intrabar order is unknowable:

- mark `AMBIGUOUS_BARRIER_ORDER`;
- execute the authoritative replay outcome using `STOP_FIRST`;
- also compute favorable/adverse bounds as diagnostics;
- never substitute the favorable bound for the authoritative accounting result.

### 16.3 Event ordering

For a given deterministic source sequence:

1. verify source lineage and deduplicate;
2. apply already acknowledged execution events;
3. apply active hard barriers;
4. freeze the resulting portfolio snapshot;
5. admit new evidence;
6. update hypotheses and strategic state;
7. evaluate reviews and reentry obligations;
8. govern new action candidates;
9. commit state, receipts, and clocks atomically;
10. dispatch accepted action receipts;
11. record asynchronous venue ACK/fill as later events.

A model response cannot precede a barrier already reached under the active geometry.

### 16.4 Idempotency

Every event, transition, and action authorization has a stable ID and digest. Replaying the same committed event:

- produces no new state change;
- produces no duplicate order;
- produces no duplicate reentry contract;
- returns the original receipt or an explicit duplicate result.

---

## 17. Language-model boundary

The language model may:

- summarize admitted evidence;
- propose MHI/PHI/THI candidates;
- propose premise mappings and competing explanations;
- propose action intents;
- explain deterministic gate results.

It may not:

- own state;
- mutate a hypothesis or geometry;
- sign a receipt;
- infer unavailable data as fact;
- change a threshold after seeing an outcome;
- issue a portfolio action directly;
- reconstruct missing prior state from prose and call it continuous;
- suppress an overdue review obligation.

All model output is untrusted proposal input until parsed, validated, and governed.

---

## 18. Evaluation contract

### 18.1 Four separate evaluation groups

1. **Theory evaluation**
   - hypothesis support/falsification at the original horizon;
   - calibration, when available;
   - path and mechanism discrimination.

2. **Governance fidelity**
   - illegal time-scale escalation;
   - invalid strategic transitions;
   - risk action misclassified as thesis invalidation;
   - missing reentry obligations;
   - state discontinuity.

3. **Execution and risk**
   - fills, slippage, fees;
   - realized/unrealized P&L;
   - drawdown;
   - barrier and ACK correctness.

4. **Opportunity capture**
   - benchmark holding return;
   - strategy return;
   - relative opportunity loss;
   - eligible-flat duration;
   - reentry delay.

These groups may be jointly reported but may not be collapsed into a single narrative verdict.

This governance addendum does not replace or merge the Core outcome taxonomy.
`TP`, `SL`, `STRUCTURE_EXIT`, and `TIMEOUT` remain distinct market-path
competing risks; `NO_FILL` and `PARTIAL_FILL` remain execution results; and
`RISK_KILL`, `ACCOUNT_MISMATCH`, and data/execution halt remain operational
overrides.

### 18.2 Decision-horizon integrity

A tactical decision may be evaluated at a tactical horizon. A strategic hypothesis must be evaluated at its registered strategic horizon.

Short-term favorable price movement after an exit cannot:

- prove strategic invalidation;
- cancel a reentry obligation;
- change the original decision record;
- raise the frozen reentry threshold.

Opportunity loss, reentry delay, recent P&L, and other evaluation outcomes may
enter only a new frozen offline challenger/calibration process. They may not
update live or in-run timeframe profiles, promotion rules, reentry predicates,
risk limits, position sizes, or target-extension thresholds.

### 18.3 Frozen replay

At decision step `t`, replay may use only the state and data available at `t`. Later data may score the earlier decision only after the action is frozen.

Every replay result must bind:

- dataset digest;
- code digest;
- policy digest;
- initial-state digest;
- event sequence digest;
- scenario/ablation ID;
- output ledger digest.

---

## 19. Required ablations

The V2 offline implementation must support at least:

| ID | Variant |
|---|---|
| A | frozen V1 behavior, without retrospective repair |
| B | A + persistent strategic episode state |
| C | B + CORE/TACTICAL role separation |
| D | C + multi-hypothesis review after target checkpoints |
| E | D + mandatory ReentryContract |
| F | E + expiring and rebuildable dynamic geometry |
| G | F + scheduler continuity and event-driven matching repair |

Additional frozen counterfactual policies required for the SNDK incident:

- original Agent rules as actually recoverable;
- strict strategic-hypothesis preservation;
- tactical-reduction-only policy.

If the original Agent policy is not fully recoverable from historical artifacts, that variant must be labeled `PARTIALLY_IDENTIFIED`; missing rules may not be invented.

---

## 20. Hard invariants

`CDP-001` — Raw evidence, analysis, hypothesis state, policy, and execution must be separately represented.

`CDP-002` — A decision may consume only inputs with `available_at <= decision_cutoff`.

`CDP-003` — Strategic, market-episode, and execution state remain distinct and may not be implicitly mapped.

`CDP-004` — A strategic transition requires a prior-state digest and an immutable transition receipt.

`CDP-005` — Lower-time-frame evidence cannot gain strategic authority without an accepted promotion receipt.

`CDP-006` — A tactical or risk action cannot by itself invalidate a strategic hypothesis.

`CDP-007` — A core hypothesis cannot be invalidated without a registered hard invalidator or accepted compound rule.

`CDP-008` — Authoritative CORE quantity reaching zero while the thesis remains ACTIVE or CHALLENGED atomically opens a reentry review contract, even if tactical residual exposure remains.

`CDP-009` — A reentry contract creates review eligibility only; it never authorizes an order.

`CDP-010` — `TargetReachedEvent` never implies strategic invalidation.

`CDP-011` — Geometry is versioned and immutable; ACK-before-effect rules are explicit.

`CDP-012` — Stop protection cannot loosen and the original horizon cannot extend after PositionLock.

`CDP-013` — Target extension follows Core T-023 only and remains denied until its value gates are calibrated and accepted.

`CDP-014` — Existing-lot locked risk cannot increase after PositionLock.

`CDP-015` — A new THI, lot, or reentry does not reset the episode risk cap or consumed-risk ledger.

`CDP-016` — `HEDGE` actions are denied until a separate accepted hedge contract exists.

`CDP-017` — Reports, summaries, and model text are projections, not authoritative state.

`CDP-018` — Missing, stale, conflicted, or unavailable data remain explicit and fail closed for new risk.

`CDP-019` — Duplicate events and retries cannot duplicate state transitions, receipts, or orders.

`CDP-020` — An overdue reentry or horizon review must produce a deterministic outcome; silence is invalid.

`CDP-021` — Flat exposure is separated into direct P&L and opportunity-capture evaluation.

`CDP-022` — Evaluation at one horizon cannot validate or invalidate a decision defined at another horizon.

`CDP-023` — The SNDK seen incident cannot be the sole tuning or acceptance sample.

`CDP-024` — No accepted offline result grants paper/live authority or automation activation.

`CDP-025` — CLOSED requires zero position, terminal orders, completed reconciliation, and no nonterminal reentry contract; INVALIDATED reaches CLOSED only through that terminal path.

`CDP-026` — Non-HEDGE lots are same-direction accounting partitions of one Core strategy position; reverse lots and automatic reversal are forbidden.

`CDP-027` — A new episode cannot receive risk before the prior episode closes and a cooldown receipt exists.

`CDP-028` — Core event priority and STOP_FIRST ambiguity handling cannot be weakened by source sequence.

`CDP-029` — EXECUTION_BARRIER and MANAGEMENT_CHECKPOINT have disjoint direct transition sets.

`CDP-030` — ADD remains disabled without a separately accepted ADD protocol and explicit limited treatment of Core T-033.

`CDP-031` — Core market-path, execution-result, and operational-override taxonomies remain distinct.

`CDP-032` — Evaluation outputs cannot update in-run decision parameters or authority profiles.

`CDP-033` — Exposure status is derived from reconciled quantity, pending orders, current gross risk, and an immutable exposure reference; portfolio uncertainty always enters RECONCILE_PENDING.

`CDP-034` — Regime migration may stale analytical geometry but cannot terminate ACKed protection for an open lot.

`CDP-035` — E0 governance receipts never contain executable acceptance; nonzero simulated risk exists only in a separate replay-only counterfactual receipt.

`CDP-036` — A post-target management review has all four fixed hypothesis slots; missing slots fail closed and strategic exit still requires independent invalidation.

---

## 21. Permission matrix at E0

| Capability | Offline representation | Frozen replay | Paper | Live |
|---|---:|---:|---:|---:|
| persistent strategic state | allowed | allowed | no authority granted; existing accepted authority unchanged | no authority granted |
| competing hypothesis update | allowed | allowed | no action authority granted | no authority granted |
| HOLD / NO_NEW_RISK | allowed | allowed | no authority granted; existing accepted authority unchanged | no authority granted |
| risk-reducing candidate action | allowed | allowed | no authority granted; existing accepted authority unchanged | no authority granted |
| new-risk action | schema only | counterfactual only | no authority granted | no authority granted |
| target extension | schema only | counterfactual only | no authority granted | no authority granted |
| reentry eligibility | allowed | allowed | no order authority granted | no authority granted |
| hedge | schema only | excluded | no authority granted | no authority granted |
| scheduler wake/reducer | offline only | allowed | no authority granted | no authority granted |

This matrix neither grants nor revokes any separate, already accepted Core or
protocol permission. It defines only this challenger’s authority.

---

## 22. Falsifiers and failure conditions

This candidate contract fails its functional purpose if any accepted implementation can:

1. transition an ACTIVE strategic hypothesis to INVALIDATED using an unpromoted tactical signal;
2. fully exit core exposure without invalidation and without an atomic reentry review contract;
3. strand `REENTRY_PENDING` beyond its latest review clock without a terminal or deferred receipt;
4. mutate prior geometry or use a target version that was never acknowledged;
5. reset episode risk through a new THI or reentry;
6. convert a target hit into strategic invalidation;
7. use later data in an earlier replay step;
8. execute a raw language-model action without a governed action receipt;
9. report opportunity loss as realized cash loss;
10. treat one favorable short-term outcome as proof of a longer-horizon rule;
11. apply a time profile to an unaccepted instrument;
12. produce different state digests from identical ordered inputs and policy versions.

Predictive and economic validity require separate falsifiers and out-of-sample evidence.

---

## 23. Minimum acceptance evidence

Before this challenger can be proposed as an accepted Core addendum, all of the following are required:

1. independent theory review of every conflict resolution;
2. machine-readable schemas for every authoritative object;
3. deterministic state-transition tables and reducers;
4. exhaustive valid/invalid transition tests;
5. PIT replay with digest-bound inputs and outputs;
6. same-bar ambiguity handling;
7. duplicate/reordered event tests;
8. missing-state and missing-evidence fail-closed tests;
9. role/stage and lot/account reconciliation tests;
10. reentry lifecycle tests including overdue obligations;
11. geometry ACK race tests;
12. episode-risk persistence tests;
13. A–G ablation results;
14. SNDK seen-incident functional replay;
15. at least one independently frozen non-SNDK cross-scenario suite;
16. explicit review of residual theory, implementation, data, state, and scheduler failures;
17. a separate authorization decision for any paper canary.

---

## 24. Open theoretical parameters

The following remain deliberately unspecified and must not be guessed by implementation:

- numeric confidence-update rules;
- instrument-specific normal ranges;
- persistence windows for promotion;
- independent evidence-class requirements;
- strategic and execution timeframes for non-BTC instruments;
- episode risk caps;
- target-extension value thresholds;
- reentry eligibility thresholds and maximum deferral count;
- core/tactical allocation ranges;
- cost/slippage models;
- benchmark definition by scenario.

Until frozen with evidence, these fields produce `UNKNOWN` or permission denial for new risk.

---

## 25. Candidate freeze statement

This document is a theory candidate, not a repair to historical facts.

Its immediate purpose is to give the V2 offline rebuild a testable semantic contract while preserving the current Core and the paused legacy automation. Engineering may implement only the offline, no-authority portions after this candidate has received an independent consistency review. Any later amendment must create a new version and preserve this file and its digest.
