# Bounded Agent Autonomy Challenger v0.1

Status: `E0_REVIEW_DRAFT`

Runtime authority: `NONE`

Paper authority: `NONE`

Live authority: `NONE`

Current autonomy level: `L2_OFFLINE_COUNTERFACTUAL_SELECTION`

Primary authority retained: `CORE_TRADING_THEORY_v2_1.md`

Parent candidates:

- `STRATEGIC_EPISODE_POSITION_GOVERNANCE_CHALLENGER_v0_1.md`
- `PATH_RISK_AND_STAGED_POSITION_GOVERNANCE_CHALLENGER_v0_1.md`

---

## 1. Finding

The system must not reduce a dynamic market Agent to:

```text
write analysis
→ pass a narrow static validator
→ otherwise ABSTAIN
```

The correct relationship is:

```text
Agent dynamically proposes and ranks hypotheses, paths, geometry, and actions
→ deterministic engines recompute facts, payoff, and risk
→ a constraint kernel removes only typed illegal/unsafe/unauthorized options
→ Agent selects among the remaining feasible options
→ governance records the selection and authority scope
```

The framework supports state, calculation, safety, audit, and execution
integrity. It does not replace market judgment with a fixed target or a
permanently shrinking action set.

Autonomy does not mean self-granted risk, permission, data authority, or order
dispatch.

---

## 2. Human and Agent failure are similar in output, not mechanism

Human:

- attention and P&L pressure can reweight evidence;
- repeated discretionary decisions create fatigue;
- immediate risk relief can dominate opportunity capture.

Agent:

- a stateless current snapshot overweights recent evidence;
- a narrow schema can omit lawful actions;
- static validators can make risk reduction easy and participation hard;
- an evaluation function can assign zero cost to prolonged eligible flatness.

The repair for the Agent is institutional:

- persistent accepted state;
- broad but typed candidate action space;
- deterministic path/risk calculation;
- bounded adaptive authority;
- explicit opportunity and abstention evaluation.

---

## 3. Six responsibilities inside four code layers

The six responsibilities are modules, not six new architecture layers.

| Responsibility | Four-layer placement | Authority |
|---|---|---|
| Market Deliberator | Infrastructure model adapter implementing an Application port; proposals use Domain schemas | proposes evidence interpretations and competing paths |
| Strategic State Manager | Domain Strategic + Application use case | owns accepted state reducer, not market creativity |
| Path Payoff/Risk Engine | Domain Path Risk | owns deterministic calculation |
| Position Policy Engine | Domain Position/Governance | owns risk envelope and feasible action constraints |
| Executor | Infrastructure adapter | executes only scope-matching receipts; E0 replay only |
| Independent Auditor | Domain Evaluation + Application audit use case | evaluates fidelity, overconstraint, abstention, opportunity and risk |

No large prompt owns all six responsibilities.

---

## 4. Autonomy classes

### 4.1 Non-negotiable invariants

The Agent cannot change:

- point-in-time boundaries;
- source lineage and missing-data truth;
- immutable prior state and receipts;
- account, episode, instrument, and portfolio risk caps;
- owner-set authority envelopes;
- experiment freeze and holdout chronology;
- Core barrier priority and protection;
- venue/account reconciliation truth;
- paper/live authorization;
- code, policy, or prompt digests inside a run.

### 4.2 Bounded adaptive choices

Within an accepted envelope, the Agent may propose and rank:

- competing path compositions from the accepted mechanism/path grammar;
- support/challenge deltas and uncertainty;
- market-stage migration;
- dynamic analytical geometry;
- management checkpoints;
- CORE/TACTICAL allocation candidates;
- partial profit-taking;
- trailing protection candidates;
- registered tranche activation;
- reentry candidates;
- hold/no-action;
- a bounded plan amendment;
- the next review question and evidence request.

### 4.3 Escalation-only changes

The Agent may propose, but cannot activate:

- a new primitive mechanism;
- an unregistered data source;
- a new risk limit;
- a new ADD protocol;
- a new hedge contract;
- a new target-extension value rule;
- a policy/profile change;
- paper/live authority.

These become offline theory or policy review requests.

---

## 5. AutonomyEnvelope

```yaml
schema_version:
autonomy_envelope_id:
strategic_episode_id:
autonomy_level:
valid_from:
valid_until:
allowed_proposal_types:
allowed_selection_intents:
allowed_path_grammar_ref:
allowed_geometry_generators:
position_path_plan_ref:
account_risk_envelope_ref:
episode_risk_envelope_ref:
adjustment_quota_contract_ref:
attention_availability_contract_ref:
maximum_candidate_count:
maximum_model_calls:
maximum_counterfactual_risk:
non_negotiable_invariant_refs:
escalation_only_change_types:
permission_scope:
policy_registry_digest:
model_policy_digest:
previous_revision_ref:
envelope_digest:
```

At E0:

```yaml
autonomy_level: L2_OFFLINE_COUNTERFACTUAL_SELECTION
permission_scope: OFFLINE_REPLAY
maximum_counterfactual_risk: synthetic only
dispatchable: false
```

An envelope narrows authority but must not silently narrow the semantic action
space below the theory contract.

---

## 6. Deliberation-to-selection chain

### 6.1 AgentMarketDeliberationProposal

```yaml
schema_version:
proposal_id:
decision_cutoff:
previous_accepted_state_ref:
previous_state_digest:
admitted_evidence_refs:
competing_hypothesis_revision_proposals:
path_support_proposals:
uncertainty_and_unknowns:
geometry_proposals:
action_candidate_refs:
initial_ranking:
rejected_alternatives:
next_review_question:
model_identity_ref:
effective_prompt_digest:
input_bundle_digest:
raw_output_digest:
parsed_proposal_digest:
```

The proposal is not state or permission.

### 6.2 DeterministicCalculationReceipt

For every candidate:

```yaml
calculation_receipt_id:
candidate_action_ref:
path_payoff_matrix_ref:
forward_payoff_vector:
break_even_boundaries:
probability_status:
account_risk_before:
account_risk_after:
episode_risk_before:
episode_risk_after:
portfolio_marginal_stress:
cost_and_execution_bounds:
attention_compatibility:
calculation_status:
unknown_fields:
policy_digest:
receipt_digest:
```

The engine recalculates quantities and risks. It does not trust arithmetic
inside model prose.

### 6.3 ConstraintVerdict

Each constraint returns:

```yaml
constraint_verdict_id:
candidate_action_ref:
constraint_id:
verdict: PASS | REJECT | UNKNOWN
reason_code:
violated_invariant_ref:
required_missing_input:
hard_or_soft:
policy_digest:
verdict_digest:
```

Only non-negotiable hard constraints can remove an action from the feasible
set. A market opinion encoded as a static threshold cannot masquerade as a
safety invariant.

### 6.4 FeasibleActionSet

```yaml
schema_version:
feasible_action_set_id:
proposal_ref:
calculation_receipt_refs:
constraint_verdict_refs:
feasible_candidate_refs:
unknown_candidate_refs:
rejected_candidate_refs:
rejection_attribution:
opportunity_actions_considered:
set_completeness:
policy_digest:
set_digest:
```

The constraint kernel owns feasibility, not final market selection.

If `set_completeness=false`, the result is UNKNOWN and must schedule a bounded
review; it cannot be represented as a confident ABSTAIN.

### 6.5 AgentSelectionProposal

The Agent receives the frozen feasible set and returns:

```yaml
selection_proposal_id:
feasible_action_set_ref:
selected_candidate_ref:
selection_ranking:
selection_reason_codes:
uncertainty:
abstain_obligation_ref:
model_identity_ref:
effective_prompt_digest:
raw_output_digest:
parsed_selection_digest:
```

The Agent cannot select a rejected or unknown action.

### 6.6 AgentSelectionReceipt

The governance recorder verifies:

- the selected candidate belongs to the exact feasible set;
- the envelope and state are still current;
- no input or proposal changed;
- selection and model/prompt digests are bound;
- the authority scope remains E0.

Output:

```yaml
status: COUNTERFACTUAL_SELECTION_RECORDED
dispatchable: false
authority_scope: OFFLINE_REPLAY
```

This is not an action receipt.

---

## 7. Candidate action space

The semantic candidate registry must include, when the governing theory and
episode state make them meaningful:

- `NO_ACTION`
- `HOLD_CORE`
- `REDUCE_TACTICAL`
- `TAKE_PARTIAL_PROFIT`
- `TRAIL_CORE`
- `TIGHTEN_STOP`
- `REBUILD_DYNAMIC_GEOMETRY`
- `ACTIVATE_REGISTERED_CONFIRMATION_TRANCHE`
- `ACTIVATE_REGISTERED_TREND_TRANCHE`
- `EXIT_STRATEGIC`
- `CREATE_REENTRY_CONTRACT`
- `REENTER_PARTIAL`
- `ABSTAIN_WITH_OBLIGATION`

Schema presence is not execution authority. ADD and reentry remain
counterfactual at E0.

The framework fails if it omits an action the accepted theory defines, even
when the Agent would have selected it.

---

## 8. Dynamic paths without uncontrolled theory mutation

The Agent may:

- compose variable-length paths from accepted primitive mechanisms;
- maintain multiple paths plus OTHER/UNKNOWN;
- revise support, ordering, and expected milestones;
- propose new compound paths;
- migrate market stage;
- request new evidence.

The Agent may not silently add a new primitive mechanism at runtime.

An observation outside the library is recorded as:

```text
OTHER_PATH_CANDIDATE
→ offline theory-delta request
→ independent review
→ new version if accepted
```

This preserves dynamic analysis without allowing in-run ontology drift.

---

## 9. Objective and selection

### 9.1 Calibrated mode

Only with valid calibrated probabilities and a frozen utility policy may the
Agent rank feasible candidates by risk-adjusted expected utility.

### 9.2 Ordinal/unknown mode

Without calibrated probabilities:

- report payoff vectors and break-even boundaries;
- apply robust dominance, worst-case, and regret bounds if frozen;
- expose uncertainty to the Agent;
- do not manufacture numeric EV;
- allow counterfactual selection only.

“Highest EV” cannot be the objective when EV is not identified.

### 9.3 Opportunity cost

Opportunity capture enters evaluation and candidate comparison separately from
cash P&L. It cannot override hard risk limits or rewrite an earlier decision.

The system must make visible:

- eligible-flat duration;
- unallocated valid risk;
- missed registered tranche;
- reentry delay;
- rejected action and exact constraint;
- counterfactual opportunity payoff.

---

## 10. Detecting institutional over-conservatism

### 10.1 Failure predicates

`ABSTAIN_ABSORPTION`:

- a surviving strategic thesis;
- one or more complete, risk-feasible actions;
- repeated ABSTAIN without a typed obligation or new evidence need.

`STATIC_POLICY_DOMINANCE`:

- dynamic path/stage changes;
- feasible action set remains unchanged because an obsolete static geometry or
  fixed target has veto authority.

`ASYMMETRIC_ACTION_THRESHOLD`:

- risk reduction accepted by weak evidence;
- restoration/add/hold requires materially stronger evidence not frozen by
  theory.

`ANALYSIS_ACTION_DISCONNECT`:

- the Agent raises continuation/reentry support;
- no corresponding semantic action enters the candidate set.

`OPPORTUNITY_COST_BLINDNESS`:

- eligible flatness or unused risk is absent from evaluation.

### 10.2 Required audit metrics

- dynamic-analysis-to-action-candidate conversion rate;
- feasible-action-set nonempty rate;
- action-set diversity by market state;
- constraint rejection attribution;
- ABSTAIN while feasible rate;
- eligible-flat duration;
- qualified tranche/reentry omission rate;
- risk violation rate;
- model selection variance under repeated frozen proposals;
- decision/state/selection digest continuity.

Zero risk violations and nonzero action diversity are joint requirements.
Safety alone is not functional success.

---

## 11. Autonomy capability ladder

| Level | Capability | Current authority |
|---|---|---|
| L0 | observe only | available |
| L1 | typed path/action proposals | E0 allowed |
| L2 | select among offline feasible actions | current candidate |
| L3 | shadow selection beside an existing run | future, separately approved |
| L4 | bounded paper action selection | not authorized |
| L5 | bounded live action selection | not authorized |

Advancement requires new evidence and explicit authorization. L2 test success
does not imply L3–L5.

---

## 12. Model reliability and reproducibility

The dynamic model may be nondeterministic. Therefore:

- every proposal and selection binds model identity, parameters, prompt bytes,
  input bundle, raw output, and parsed output;
- system-mechanics A–I ablations use the same frozen proposal stream;
- model-quality evaluation is a separate repeated-sampling experiment;
- a regenerated model answer cannot replace a historical proposal;
- parser failure is UNKNOWN, not ABSTAIN;
- model outage cannot cancel protection, risk, or review clocks.

The deterministic kernel is reproducible even when model judgment is sampled.

---

## 13. Hard invariants

`AUT-001` — Agent judgment proposes and selects; it does not own committed
state, calculation truth, permission, or execution.

`AUT-002` — The constraint kernel removes actions only with typed constraints.

`AUT-003` — A static market opinion is not a safety invariant.

`AUT-004` — The candidate registry covers every action defined by the accepted
theory for the current episode state.

`AUT-005` — The Agent selects only from the exact frozen feasible set.

`AUT-006` — A feasible-set selection is counterfactual-only at E0.

`AUT-007` — The Agent cannot modify risk, PIT, authority, policy, or prompt
digests inside a run.

`AUT-008` — Missing/unknown feasibility cannot become confident ABSTAIN.

`AUT-009` — Repeated feasible ABSTAIN is audited as a potential system/model
failure, not rewarded as automatic prudence.

`AUT-010` — Opportunity cost is visible but cannot override hard risk.

`AUT-011` — A path change cannot auto-grant ADD, reverse, reentry, or hedge
authority.

`AUT-012` — Primitive mechanism expansion requires an offline theory version.

`AUT-013` — Reports and explanations cannot change the feasible set.

`AUT-014` — E0 records cannot be consumed by paper/live adapters.

`AUT-015` — A model’s professional language is not evidence that the decision
function is correct.

---

## 14. Acceptance before implementation

1. independent review of the boundary between dynamic judgment and hard
   constraints;
2. closed schemas for envelope, proposal, calculation, constraints, feasible
   set, selection, and receipt;
3. a complete semantic candidate registry;
4. tests showing an obsolete static rule cannot silently remove a lawful
   action;
5. tests showing the Agent cannot select a rejected action;
6. tests for nonempty-feasible-set ABSTAIN and bounded obligations;
7. same-proposal-stream A–I ablations;
8. repeated-sampling model-variance evaluation kept separate;
9. E0 paper/live rejection;
10. no changes to Core, V1 runtime, cycles, or automation.

Until these pass, this document reserves contracts only. It grants no action
authority.
