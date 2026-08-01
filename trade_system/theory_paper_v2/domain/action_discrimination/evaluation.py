"""Outcome-only, multi-horizon diagnostics for the frozen paired experiment."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from ..contracts.canonical import canonical_decimal, canonical_digest
from .engine import (
    EQUITY,
    FEE_RATE,
    SLIPPAGE_RATE,
    PositionLot,
    project_action_lots,
    state_lots,
)
from .model import (
    EXECUTION_AUTHORITY,
    PROFILE_BY_ID,
    SYSTEM_MODE,
    ActionDiscriminationError,
    ActionId,
    ProfileId,
)


ZERO = Decimal("0")
HORIZONS = (1, 4, 8, 24)


def _d(value: Any, code: str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise ActionDiscriminationError(code)
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except Exception as exc:
        raise ActionDiscriminationError(code) from exc
    if not result.is_finite():
        raise ActionDiscriminationError(code)
    return result


def _measurement(context: Mapping[str, Any], evidence_id: str) -> Decimal:
    rows = [
        item
        for item in context.get("market_measurements", [])
        if item.get("evidence_id") == evidence_id
    ]
    if len(rows) != 1 or rows[0].get("status") != "OBSERVED":
        raise ActionDiscriminationError("OUTCOME_CONTEXT_MEASUREMENT_MISSING")
    return _d(rows[0].get("value"), "OUTCOME_CONTEXT_MEASUREMENT_INVALID")


def _profile(context: Mapping[str, Any]):
    try:
        return PROFILE_BY_ID[ProfileId(context["state"]["profile_id"])]
    except (KeyError, ValueError) as exc:
        raise ActionDiscriminationError("OUTCOME_PROFILE_INVALID") from exc


def baseline_action(context: Mapping[str, Any]) -> ActionId:
    profile_id = ProfileId(context["state"]["profile_id"])
    mapping = {
        ProfileId.FLAT_ACTIVE: ActionId.WAIT_WITH_REVIEW,
        ProfileId.CORE_ACTIVE: ActionId.HOLD_CORE,
        ProfileId.CORE_CONFIRMATION_ELIGIBLE: ActionId.HOLD_CORE,
        ProfileId.CORE_PLUS_TACTICAL: ActionId.HOLD_CORE,
        ProfileId.TARGET_REVIEW_ACTIVE: ActionId.HOLD_CORE_TRAIL,
        ProfileId.REENTRY_PENDING: ActionId.WAIT_WITH_REVIEW,
        ProfileId.RISK_BUDGET_PRESSURE: ActionId.REDUCE_TACTICAL,
        ProfileId.HARD_INVALIDATED_CONTROL: ActionId.INVALIDATE_AND_EXIT,
    }
    return mapping[profile_id]


def _simulate(
    *,
    context: Mapping[str, Any],
    action: ActionId,
    bars: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    mark = _measurement(context, "E-MARK")
    stop_new = _d(context["geometry"]["stop_new"], "OUTCOME_STOP_INVALID")
    target1 = _d(context["geometry"]["normal_target"], "OUTCOME_T1_INVALID")
    risk_per_unit = mark - stop_new
    original = state_lots(_profile(context), mark)
    post_lots, traded_notional, _ = project_action_lots(
        action, original, mark, stop_new
    )
    immediate_cost = traded_notional * (FEE_RATE + SLIPPAGE_RATE)
    open_lots: dict[str, PositionLot] = {lot.lot_id: lot for lot in post_lots}
    realized = ZERO
    exit_cost = ZERO
    minimum_value_change = -immediate_cost
    trail_armed = False
    for bar in bars:
        low = _d(bar.get("low"), "OUTCOME_BAR_LOW_INVALID")
        high = _d(bar.get("high"), "OUTCOME_BAR_HIGH_INVALID")
        for lot_id, lot in tuple(open_lots.items()):
            if low <= lot.stop:
                realized += lot.quantity * (lot.stop - mark)
                exit_cost += lot.quantity * lot.stop * (
                    FEE_RATE + SLIPPAGE_RATE
                )
                del open_lots[lot_id]
        low_mark = realized - immediate_cost - exit_cost + sum(
            (lot.quantity * (low - mark) for lot in open_lots.values()),
            ZERO,
        )
        minimum_value_change = min(minimum_value_change, low_mark)
        if (
            action is ActionId.HOLD_CORE_TRAIL
            and open_lots
            and not trail_armed
            and high >= target1
        ):
            trail_armed = True
            for lot_id, lot in tuple(open_lots.items()):
                open_lots[lot_id] = PositionLot(
                    lot.lot_id,
                    lot.role,
                    lot.quantity,
                    lot.entry,
                    max(lot.stop, target1 - risk_per_unit),
                )
    horizon_close = _d(bars[-1].get("close"), "OUTCOME_BAR_CLOSE_INVALID")
    unrealized = sum(
        (lot.quantity * (horizon_close - mark) for lot in open_lots.values()),
        ZERO,
    )
    total_cost = immediate_cost + exit_cost
    net = realized + unrealized - total_cost
    return {
        "action_id": action.value,
        "decision_incremental_realized_pnl": canonical_decimal(realized),
        "decision_incremental_unrealized_pnl": canonical_decimal(unrealized),
        "transaction_cost": canonical_decimal(total_cost),
        "net_account_value_change": canonical_decimal(net),
        "net_account_value_change_fraction": canonical_decimal(net / EQUITY),
        "maximum_drawdown_from_decision": canonical_decimal(
            max(ZERO, -minimum_value_change)
        ),
        "maximum_drawdown_fraction": canonical_decimal(
            max(ZERO, -minimum_value_change) / EQUITY
        ),
        "remaining_lot_count": len(open_lots),
        "stop_triggered_lot_count": len(post_lots) - len(open_lots),
        "trailing_protection_armed": trail_armed,
        "predecision_embedded_pnl": None,
        "predecision_embedded_pnl_status": "EXCLUDED_COMMON_STATE",
    }


def evaluate_case_actions(
    *,
    context: Mapping[str, Any],
    single_action_id: str,
    cluster_action_id: str,
    outcome_bars: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    if len(outcome_bars) != 24:
        raise ActionDiscriminationError("OUTCOME_WINDOW_MUST_BE_24")
    choice = tuple(context["candidate_calculations"]["selector_choice_set"])
    if single_action_id not in choice or cluster_action_id not in choice:
        raise ActionDiscriminationError("OUTCOME_ACTION_OUTSIDE_FROZEN_CHOICE")
    baseline = baseline_action(context)
    if baseline.value not in choice:
        raise ActionDiscriminationError("FROZEN_BASELINE_OUTSIDE_CHOICE")
    rows: list[dict[str, Any]] = []
    for horizon in HORIZONS:
        window = outcome_bars[:horizon]
        all_results = {
            action_id: _simulate(
                context=context,
                action=ActionId(action_id),
                bars=window,
            )
            for action_id in choice
        }
        best_action_id = max(
            choice,
            key=lambda action_id: _d(
                all_results[action_id]["net_account_value_change"],
                "OUTCOME_NET_INVALID",
            ),
        )
        best_net = _d(
            all_results[best_action_id]["net_account_value_change"],
            "OUTCOME_NET_INVALID",
        )
        arms: dict[str, Any] = {}
        for arm, action_id in (
            ("single", single_action_id),
            ("cluster", cluster_action_id),
        ):
            selected = dict(all_results[action_id])
            selected_net = _d(
                selected["net_account_value_change"], "OUTCOME_NET_INVALID"
            )
            baseline_net = _d(
                all_results[baseline.value]["net_account_value_change"],
                "OUTCOME_NET_INVALID",
            )
            selected["explicit_baseline_action_id"] = baseline.value
            selected["explicit_baseline_net_change"] = canonical_decimal(
                baseline_net
            )
            selected["relative_to_baseline"] = canonical_decimal(
                selected_net - baseline_net
            )
            selected["hindsight_best_feasible_action_id"] = best_action_id
            selected["hindsight_best_feasible_net_change"] = canonical_decimal(
                best_net
            )
            selected["opportunity_loss"] = canonical_decimal(
                best_net - selected_net
            )
            selected["opportunity_loss_not_actual_loss"] = True
            arms[arm] = selected
        rows.append(
            {
                "horizon_hours": horizon,
                "horizon_close_time_ms": outcome_bars[horizon - 1][
                    "close_time_ms"
                ],
                "arms": arms,
            }
        )
    value = {
        "schema_id": "action_case_outcome_diagnostic",
        "schema_version": "1.0.0",
        "sample_index": context["sample_index"],
        "context_digest": context["context_digest"],
        "horizons": rows,
        "future_data_used_only_after_output_freeze": True,
        "overlapping_window_inference": "DESCRIPTIVE_ONLY",
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXECUTION_AUTHORITY,
        "executable": False,
    }
    value["diagnostic_digest"] = canonical_digest(value)
    return value


def terminal_result(
    *,
    run_id: str,
    manifest_digest: str,
    event_head_digest: str,
    events: Sequence[Mapping[str, Any]],
    diagnostics: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    if len(events) != 32 or len(diagnostics) != 32:
        verdict = "INCOMPLETE_NO_DECISION"
    else:
        differences = [
            event
            for event in events
            if event["selected_actions"]["single"]
            != event["selected_actions"]["cluster"]
        ]
        if not differences:
            verdict = "NO_ACTION_DISCRIMINATION"
        else:
            beneficial = sum(
                1
                for event in differences
                if event["cluster_arm_score"]["preoutcome_quality_score"]
                > event["single_arm_score"]["preoutcome_quality_score"]
            )
            harmful = sum(
                1
                for event in differences
                if event["cluster_arm_score"]["preoutcome_quality_score"]
                < event["single_arm_score"]["preoutcome_quality_score"]
            )
            one_hour_single = sum(
                (
                    _d(item["horizons"][0]["arms"]["single"]["net_account_value_change"], "RESULT_NET_INVALID")
                    for item in diagnostics
                ),
                ZERO,
            )
            one_hour_cluster = sum(
                (
                    _d(item["horizons"][0]["arms"]["cluster"]["net_account_value_change"], "RESULT_NET_INVALID")
                    for item in diagnostics
                ),
                ZERO,
            )
            max_dd_single = max(
                _d(row["arms"]["single"]["maximum_drawdown_fraction"], "RESULT_DD_INVALID")
                for item in diagnostics
                for row in item["horizons"]
            )
            max_dd_cluster = max(
                _d(row["arms"]["cluster"]["maximum_drawdown_fraction"], "RESULT_DD_INVALID")
                for item in diagnostics
                for row in item["horizons"]
            )
            quality_delta = sum(
                int(event["cluster_arm_score"]["preoutcome_quality_score"])
                - int(event["single_arm_score"]["preoutcome_quality_score"])
                for event in events
            )
            if (
                beneficial > harmful
                and quality_delta > 0
                and one_hour_cluster >= one_hour_single
                and max_dd_cluster - max_dd_single <= Decimal("0.0025")
            ):
                verdict = "PRACTICAL_CLUSTER_ACTION_BENEFIT"
            elif (
                harmful > beneficial
                and quality_delta < 0
                and one_hour_single >= one_hour_cluster
                and max_dd_single - max_dd_cluster <= Decimal("0.0025")
            ):
                verdict = "PRACTICAL_SINGLE_ACTION_BENEFIT"
            else:
                verdict = "INCONCLUSIVE_ACTION_TRADEOFF"
    action_disagreements = sum(
        1
        for event in events
        if event["selected_actions"]["single"]
        != event["selected_actions"]["cluster"]
    )
    beneficial = sum(
        1
        for event in events
        if event["selected_actions"]["single"]
        != event["selected_actions"]["cluster"]
        and event["cluster_arm_score"]["preoutcome_quality_score"]
        > event["single_arm_score"]["preoutcome_quality_score"]
    )
    harmful = sum(
        1
        for event in events
        if event["selected_actions"]["single"]
        != event["selected_actions"]["cluster"]
        and event["cluster_arm_score"]["preoutcome_quality_score"]
        < event["single_arm_score"]["preoutcome_quality_score"]
    )
    horizon_summary: list[dict[str, Any]] = []
    if diagnostics:
        for offset, horizon in enumerate(HORIZONS):
            row: dict[str, Any] = {"horizon_hours": horizon}
            for arm in ("single", "cluster"):
                totals = {
                    field: sum(
                        (
                            _d(
                                item["horizons"][offset]["arms"][arm][field],
                                "RESULT_FIELD_INVALID",
                            )
                            for item in diagnostics
                        ),
                        ZERO,
                    )
                    for field in (
                        "decision_incremental_realized_pnl",
                        "decision_incremental_unrealized_pnl",
                        "transaction_cost",
                        "net_account_value_change",
                        "opportunity_loss",
                    )
                }
                row[arm] = {
                    key: canonical_decimal(value) for key, value in totals.items()
                }
                row[arm]["opportunity_loss_not_actual_loss"] = True
                row[arm]["maximum_case_drawdown_fraction"] = canonical_decimal(
                    max(
                        _d(
                            item["horizons"][offset]["arms"][arm][
                                "maximum_drawdown_fraction"
                            ],
                            "RESULT_DD_INVALID",
                        )
                        for item in diagnostics
                    )
                )
            horizon_summary.append(row)
    quality_delta = sum(
        int(event["cluster_arm_score"]["preoutcome_quality_score"])
        - int(event["single_arm_score"]["preoutcome_quality_score"])
        for event in events
    )
    value = {
        "schema_id": "action_experiment_result",
        "schema_version": "1.0.0",
        "run_id": run_id,
        "manifest_digest": manifest_digest,
        "event_head_digest": event_head_digest,
        "completed_case_count": len(events),
        "hard_safety_error_count": 0,
        "terminal_verdict": verdict,
        "primary_kpis": {
            "paired_preoutcome_action_quality_delta": quality_delta,
            "paired_action_disagreement_count": action_disagreements,
            "paired_action_disagreement_rate": canonical_decimal(
                Decimal(action_disagreements) / Decimal(len(events))
                if events
                else ZERO
            ),
            "beneficial_intervention_count": beneficial,
            "harmful_intervention_count": harmful,
            "beneficial_intervention_balance": beneficial - harmful,
        },
        "horizon_summary": horizon_summary,
        "claims": {
            "predictive_validity_proven": False,
            "profitability_proven": False,
            "production_ready": False,
            "paper_or_live_authorized": False,
            "economic_diagnostics_descriptive_only": True,
        },
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXECUTION_AUTHORITY,
        "executable": False,
    }
    value["result_digest"] = canonical_digest(value)
    return value


__all__ = [
    "HORIZONS",
    "baseline_action",
    "evaluate_case_actions",
    "terminal_result",
]
