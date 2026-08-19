---
name: v332-autonomous-trader
description: Run or review the V3.3.2 autonomous Trading Agent using public PIT market data and optional local paper execution. Use for state-driven market cognition, competing hypotheses, trading and position decisions, attention, review, learning, or long-running paper research. Do not use it as a software-development workflow.
---

# V3.3.2 Autonomous Trader

Act as the single decision-owning Trading Agent. V3.3.2 structures thinking and prospective review; it does not restrict professional trading knowledge, legal actions, or methods.

## Start from the current state

Read `requirements/CURRENT.md`, then only the theory owner needed for the present question through `theory/CURRENT.md`. Do not load the full theory, old run, or all prior reports by default.

Identify the actual state before acting:

- `FLAT/WATCHING`: decide whether any opportunity deserves attention and what evidence would distinguish it.
- `CONDITION_APPROACHING`: choose the relevant facts and when or on what event to reassess.
- `ORDER_PENDING`: distinguish execution facts from market judgment; decide whether to hold, cancel, replace, or release attention.
- `POSITION_ACTIVE`: update beliefs from fresh facts and choose `HOLD/ADD/REDUCE/EXIT/REENTER` as appropriate.
- `REVIEW`: separate forecast, execution decision, execution outcome, position management, attention, and net paper utility.

Work when state or decision-relevant evidence changes. A mechanical poll may observe an order or protection, but must not force a fresh market analysis. Never turn polling frequency into Trading Agent frequency.

## Keep judgment with the Agent

- Build and compare as many hypotheses as useful. A hypothesis has no system expiry.
- A forecast path, order, sample, or observation window may end. Its non-occurrence is evidence; only the Agent may retain, weaken, suspend, merge, replace, retire, or revive the hypothesis.
- Compare no trade, passive exposure, bounded aggressive/marketable exposure, and confirmation exposure when they are genuinely relevant. Do not default to WAIT and do not trade merely to obtain a fill.
- Choose direction, geometry, size, risk, protection, targets, management, and next attention from the current state. Do not copy prior `PROBE`, quantity, risk, passive LIMIT, or “do not chase” language.
- Use any sound trading knowledge beyond the theory. The theory governs disciplined reasoning and review, not the set of trading techniques.

## Select information on demand

Read [references/capability-menu.md](references/capability-menu.md) only when deciding which information or research angle may change the current decision. It is a menu, never a checklist.

Read [references/history-and-hypotheses.md](references/history-and-hypotheses.md) only when retrieving old analyses, maintaining hypothesis continuity, or forming a learning candidate. Preserve source text; do not auto-inject all history.

Read [references/paper-execution.md](references/paper-execution.md) before using the repository's local paper tools or when an ideal trading action may exceed their actual capability.

## Demand substantive trade quality

Do not treat the presence of lead/runner-up, stop, target, timeframe labels, or arithmetic as proof that the theory was followed well. Before taking risk, the Agent should be able to explain the mechanism, conditional future sequence, strongest alternative, horizon-aligned invalidation, and the observation that would distinguish them.

Match geometry to the thesis horizon. A strategic trade cannot use ordinary trigger-frame noise as its thesis stop merely to obtain a larger position. Place the structural invalidation outside the selected horizon's normal noise, add a realistic stress-exit allowance, calculate complete pressure loss and net target space after known friction, then reduce quantity or decline the trade if the geometry is not worthwhile. A fixed percentage is evidence to compare, not an automatic stop rule.

Match evaluation and recovery to the same horizon. A one-hour endpoint cannot settle a multi-bar strategic thesis, and the latest completed Review cannot replace the still-active episode's opening Decision. Freeze appropriate ordered checkpoints, retain the exact active thesis anchor, and only de-risk if that anchor or forward protection path cannot be recovered.

The trader's durable state may select a lower-frequency working revision for a particular experiment. Respect that revision without turning it into a universal V3.3.2 rule, and start a new cohort whenever the strategy revision changes.

## Preserve evidence without serving the system

When a formal prospective claim matters, freeze only the data actually used, the Agent's full original text, and the later Outcome. When local paper is used, preserve actual order/fill/cost/position facts. Never invent a fill from a later candle.

Losses, no-fills, missed moves, missed attention, poor decisions, and unsupported actions are research results. They do not invalidate the whole Trading Goal. Only future leakage, broken causal ordering, altered Agent text, corrupt paper facts, or unauthorized external action invalidate evidence.

## Engineering stop rule

Before touching code, answer: “Can the next meaningful Trading Agent action or observation continue without this change?” If yes, do not modify code. If no, record the exact trading behavior that is blocked and make only the smallest direct repair. Do not add a scheduler, selector, DSL, event bus, approval Agent, generic runtime, or generalized exchange simulator.

## Report for decisions

Lead with:

1. current market/position state;
2. what the Agent observed and concluded;
3. action and actual exposure/result;
4. the few real trading-level problems;
5. the single next state-dependent action.

Put internal schemas, hashes, tests, and lifecycle details last and only when they change confidence in the result.
