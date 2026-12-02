"""Pure, offline evidence updates for the 90-day advertising model (v0.4).

No account actions, I/O, model-wide defaults or automatic budget releases occur
here.  Counts must describe the same product/entry, attribution definition and
click cohort.  ``orders`` is an order count, not attributed units; paid order CVR
is orders / clicks.  The caller must decide when attribution is mature.  An
explicit confidence level is a statistical input, never spending authorization.

All public functions return JSON-serializable dictionaries; missing data remain
None.  Wilson limits describe binomial sampling uncertainty under independent,
exchangeable click outcomes, not traffic quality changes or future guarantees.
If orders / clicks is not a compatible Bernoulli measure (e.g. orders > clicks),
the function reports that incompatibility rather than forcing a probability.
"""

from __future__ import annotations

import math
from numbers import Real
from statistics import NormalDist
from typing import Any, Mapping


def _number(value: Any, name: str, *, minimum: float = 0.0) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite number or None")
    result = float(value)
    if not math.isfinite(result) or result < minimum:
        raise ValueError(f"{name} must be finite and >= {minimum}")
    return result


def _count(value: Any, name: str) -> int | None:
    number = _number(value, name)
    if number is None:
        return None
    if not number.is_integer():
        raise ValueError(f"{name} must be an integer count or None")
    return int(number)


def _probability(value: Any, name: str, *, open_interval: bool = False) -> float:
    number = _number(value, name)
    if number is None or number > 1 or (open_interval and not 0 < number < 1):
        suffix = "strictly between 0 and 1" if open_interval else "between 0 and 1"
        raise ValueError(f"{name} must be {suffix}")
    return number


def _flag(value: Any, name: str, *, allow_none: bool = False) -> bool | None:
    if value is None and allow_none:
        return None
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean" + (" or None" if allow_none else ""))
    return value


def wilson_interval(*, successes: int, trials: int, confidence: float) -> dict[str, Any]:
    """Two-sided Wilson score interval; explicit confidence and genuine counts.

    With zero trials, the interval and point estimate remain missing, not 0.
    The confidence level does not specify a business stop or a Bayesian chance
    that the true/future CVR lies inside the returned limits.
    """
    successes = _count(successes, "successes")
    trials = _count(trials, "trials")
    confidence = _probability(confidence, "confidence", open_interval=True)
    if successes is None or trials is None:
        return {"status": "missing_counts", "point": None, "lower": None,
                "upper": None, "confidence": confidence, "method": "wilson_two_sided"}
    if successes > trials:
        return {"status": "incompatible_binomial_counts", "point": None,
                "lower": None, "upper": None, "confidence": confidence,
                "method": "wilson_two_sided"}
    if trials == 0:
        return {"status": "no_trials", "point": None, "lower": None,
                "upper": None, "confidence": confidence, "method": "wilson_two_sided"}
    # Lower-tail form avoids rounding 1-alpha/2 to exactly 1 at high confidence.
    z = -NormalDist().inv_cdf((1 - confidence) / 2)
    p = successes / trials
    denominator = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / denominator
    radius = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / denominator
    return {"status": "estimated", "point": p, "lower": max(0.0, center - radius),
            "upper": min(1.0, center + radius), "confidence": confidence,
            "method": "wilson_two_sided"}


def calibrate_ad_evidence(
    *, clicks: int | None, orders: int | None, spend: float | None,
    units: float | None, attribution_mature: bool | None, confidence: float,
    zero_cost_clicks_verified: bool = False,
) -> dict[str, Any]:
    """Calibrate one matched, mature product/entry cohort without pooling it.

    ``spend`` must belong to these same clicks.  Spend-to-date, including pending
    clicks, is a separate input to ``evaluate_entry_decision``.  If attribution is
    immature or unknown, CPC may still be observed but CVR/CPA/units-per-order
    are not promoted to calibrated inputs.  Missing units do not become one.
    Invalid mixed-period orders > clicks are reported, not silently clipped.
    Positive clicks with zero spend require explicit confirmation of genuine
    zero-cost clicks; otherwise a missing/unsettled cost must not become free
    CPC.  Until verified, neither this cohort's CVR nor its cost statistics are
    promoted to economic forecast inputs.  This flag does not verify attribution.
    """
    clicks = _count(clicks, "clicks")
    orders = _count(orders, "orders")
    spend = _number(spend, "spend")
    units = _number(units, "units")
    attribution_mature = _flag(attribution_mature, "attribution_mature", allow_none=True)
    zero_cost_verified = _flag(zero_cost_clicks_verified, "zero_cost_clicks_verified")
    confidence = _probability(confidence, "confidence", open_interval=True)
    issues: list[str] = []
    if clicks == 0 and (spend not in (None, 0.0) or orders not in (None, 0)):
        issues.append("positive_spend_or_orders_with_zero_clicks")
    if orders == 0 and units not in (None, 0.0):
        issues.append("positive_units_with_zero_orders")
    if orders is not None and units is not None and units < orders:
        issues.append("units_below_orders_check_unit_definition")
    if clicks is not None and orders is not None and orders > clicks:
        issues.append("orders_exceed_clicks_not_binomial_compatible")
    unverified_zero_cost = clicks is not None and clicks > 0 and spend == 0.0 and not zero_cost_verified
    if unverified_zero_cost:
        issues.append("positive_clicks_zero_spend_requires_cost_verification")
    observed_cpc = spend / clicks if spend is not None and clicks and not unverified_zero_cost else None
    result: dict[str, Any] = {
        "status": "insufficient_evidence", "clicks": clicks, "orders": orders,
        "spend": spend, "units": units, "attribution_mature": attribution_mature,
        "zero_cost_clicks_verified": zero_cost_verified,
        "confidence": confidence, "observed_cpc": observed_cpc,
        "observed_order_cvr": None, "observed_order_cpa": None,
        "units_per_order": None, "cvr_interval": None, "issues": issues,
        "forecast_cvr_candidates": None,
        "caveats": [
            "cohort_identity_currency_attribution_and_period_matching_required",
            "interval_covers_sampling_uncertainty_not_future_traffic_or_causal_effects",
            "no_pooling_of_unrelated_terms_products_or_ad_configuration_changes",
            "counts_require_orders_as_bernoulli_click_outcomes_for_wilson_approximation",
            "positive_clicks_zero_spend_not_free_cpc_without_explicit_verification",
        ],
    }
    if issues:
        result["status"] = ("unverified_zero_cost_clicks" if issues == ["positive_clicks_zero_spend_requires_cost_verification"]
                            else "incompatible_counts")
        return result
    if attribution_mature is not True:
        result["status"] = "pending_attribution" if attribution_mature is False else "attribution_maturity_unknown"
        return result
    if clicks is None or orders is None:
        result["status"] = "missing_mature_counts"
        return result
    if clicks == 0:
        result["status"] = "no_mature_clicks"
        return result
    interval = wilson_interval(successes=orders, trials=clicks, confidence=confidence)
    result.update(
        status="calibrated_with_sampling_uncertainty",
        observed_order_cvr=orders / clicks,
        observed_order_cpa=spend / orders if spend is not None and orders else None,
        units_per_order=units / orders if units is not None and orders else None,
        cvr_interval=interval,
        forecast_cvr_candidates={"lower": interval["lower"], "point": interval["point"], "upper": interval["upper"]},
    )
    if spend is None:
        result["issues"].append("missing_matched_spend_cpc_and_cpa_not_identified")
    if units is None:
        result["issues"].append("missing_units_per_order_no_default_to_one")
    if orders == 0:
        result["issues"].append("zero_orders_does_not_prove_zero_true_cvr")
    return result


def required_order_cvr(
    *, current_cpc: float | None, tolerable_order_cpa: float | None,
) -> dict[str, Any]:
    """CVR needed for a stated order CPA: CPC / CPA (not per-unit CPA).

    The tolerated CPA must come from a same-horizon economic comparison outside
    this function.  CPC is a stated current scenario, not suggested bid; this
    function does not infer that a bid change preserves traffic or conversion.
    """
    cpc = _number(current_cpc, "current_cpc")
    cpa = _number(tolerable_order_cpa, "tolerable_order_cpa")
    result = {"status": "missing_economic_inputs", "current_cpc": cpc,
              "tolerable_order_cpa": cpa, "required_order_cvr": None,
              "cvr_above_one": None}
    if cpc is None or cpa is None:
        return result
    if cpa == 0:
        result["status"] = "no_positive_order_cpa_room"
        return result
    target = cpc / cpa
    if not math.isfinite(target):
        raise ValueError("CPC / tolerable_order_cpa overflowed; check economic units")
    result.update(status="unattainable_under_one_order_per_click" if target > 1 else "calculated",
                  required_order_cvr=target, cvr_above_one=target > 1)
    return result


def zero_order_probability(*, clicks: int | None, target_cvr: float) -> dict[str, Any]:
    """Probability of zero orders for n independent clicks at a fixed target CVR.

    This is a likelihood under that target, not the probability the target is
    true.  No universal click count or significance threshold is supplied.
    """
    clicks = _count(clicks, "clicks")
    target = _probability(target_cvr, "target_cvr")
    probability = None
    if clicks is not None:
        probability = 1.0 if clicks == 0 or target == 0 else (0.0 if target == 1 else math.exp(clicks * math.log1p(-target)))
    return {"status": "calculated" if clicks is not None else "missing_clicks",
            "clicks": clicks, "target_cvr": target,
            "zero_order_probability_under_target": probability,
            "interpretation": "likelihood_under_fixed_target_not_probability_target_is_true"}


def evaluate_entry_decision(
    *, calibration: Mapping[str, Any], tolerable_order_cpa: float | None,
    spend_to_date: float | None, spending_boundary: float | None,
    attribution_mature: bool | None, current_cpc: float | None = None,
    statistical_stop_authorized: bool = False,
) -> dict[str, Any]:
    """Keep hard spending limits, uncertain evidence and business rules separate.

    ``spend_to_date`` includes pending clicks and other unsettled attributed
    results, so an exhausted limit prevents further spend even while waiting.
    A confidence interval alone never authorizes a statistical stop.  The caller
    may set ``statistical_stop_authorized`` only for an explicitly chosen rule.
    Even ``continue_within_boundary`` is an offline recommendation, not authority
    to launch, replenish budgets or spend the unused amount.  ``spending_boundary``
    is supplied by the caller; this function does not claim it is approved.
    """
    spend = _number(spend_to_date, "spend_to_date")
    boundary = _number(spending_boundary, "spending_boundary")
    mature = _flag(attribution_mature, "attribution_mature", allow_none=True)
    stop_rule = _flag(statistical_stop_authorized, "statistical_stop_authorized")
    if not isinstance(calibration, Mapping):
        raise ValueError("calibration must be a mapping from calibrate_ad_evidence")
    cpc = _number(current_cpc, "current_cpc")
    cpc_source = "explicit_current_cpc" if cpc is not None else "matched_observed_cpc"
    if cpc is None:
        cpc = _number(calibration.get("observed_cpc"), "calibration.observed_cpc")
    economics = required_order_cvr(current_cpc=cpc, tolerable_order_cpa=tolerable_order_cpa)
    if spend is None or boundary is None:
        spending_state = "spending_boundary_or_actual_spend_missing"
    elif spend >= boundary:
        spending_state = "stop_spending_boundary"
    else:
        spending_state = "within_spending_boundary"
    remaining = max(0.0, boundary - spend) if boundary is not None and spend is not None else None
    target = economics["required_order_cvr"]
    evidence_state = "insufficient_evidence"
    probability = None
    if calibration.get("attribution_mature") is not mature:
        evidence_state = "maturity_inputs_disagree"
    elif mature is not True:
        evidence_state = "pending_attribution" if mature is False else "attribution_maturity_unknown"
    elif calibration.get("status") != "calibrated_with_sampling_uncertainty":
        evidence_state = "insufficient_evidence"
    elif target is None:
        evidence_state = "economic_target_missing_or_no_positive_room"
    elif target > 1:
        evidence_state = "economic_target_unattainable_under_binomial_model"
    else:
        interval = calibration.get("cvr_interval") or {}
        lower, upper = interval.get("lower"), interval.get("upper")
        if lower is not None and upper is not None:
            if upper < target:
                evidence_state = "upper_interval_below_required_cvr"
            elif lower >= target:
                evidence_state = "lower_interval_supports_required_cvr"
            else:
                evidence_state = "interval_straddles_required_cvr"
            if calibration.get("orders") == 0:
                probability = zero_order_probability(clicks=calibration.get("clicks"), target_cvr=target)
    # Spending limit takes precedence; it is independent of attribution maturity.
    if spending_state == "stop_spending_boundary":
        decision = "stop_spending_boundary"
    elif spending_state != "within_spending_boundary":
        decision = "spending_boundary_missing"
    elif mature is not True:
        decision = "wait_for_attribution"
    elif economics["status"] == "no_positive_order_cpa_room":
        decision = "no_positive_economic_room"
    elif target is not None and target > 1:
        decision = "revise_cpc_or_economic_target"
    elif evidence_state == "upper_interval_below_required_cvr":
        decision = "stop_under_preselected_statistical_rule" if stop_rule else "review_unfavorable_evidence"
    elif evidence_state == "lower_interval_supports_required_cvr":
        decision = "continue_within_boundary"
    else:
        decision = "insufficient_evidence"
    return {
        "decision": decision, "spending_state": spending_state, "evidence_state": evidence_state,
        "economics": economics, "cpc_source": cpc_source, "spend_to_date": spend,
        "spending_boundary": boundary, "remaining_boundary": remaining,
        "statistical_stop_authorized": stop_rule, "confidence": calibration.get("confidence"),
        "zero_order_check": probability,
        "execution_authorized": False,
        "caveats": [
            "confidence_level_is_not_business_stop_authorization",
            "repeat_peeking_and_many_terms_require_preselected_review_rules",
            "intervals_do_not_guarantee_future_cvr_or_rank_growth",
            "continuation_requires_existing_execution_authorization_and_remaining_portfolio_limit",
            "boundary_is_caller_supplied_and_not_certified_as_approved_here",
        ],
    }


def _non_ad_period(value: Mapping[str, Any] | None, name: str) -> dict[str, Any]:
    if value is None:
        return {"status": "missing_period", "non_ad_units": None, "days": None, "daily_units": None}
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be a mapping or None")
    units = _number(value.get("non_ad_units"), f"{name}.non_ad_units")
    days = _number(value.get("days"), f"{name}.days")
    mature = _flag(value.get("mature"), f"{name}.mature", allow_none=True)
    if days == 0:
        raise ValueError(f"{name}.days must be positive when supplied")
    status = ("not_mature" if mature is not True else
              "missing_units_or_days" if units is None or days is None else "usable")
    return {"status": status, "non_ad_units": units, "days": days, "mature": mature,
            "daily_units": units / days if status == "usable" else None}


def estimate_non_ad_increment(
    *, baseline: Mapping[str, Any] | None, current: Mapping[str, Any] | None,
    control_baseline: Mapping[str, Any] | None = None,
    control_current: Mapping[str, Any] | None = None,
    matched_windows: bool = False,
    counterfactual_design_validated: bool = False,
    adjustment: str = "control_ratio",
) -> dict[str, Any]:
    """Describe non-ad changes; identify increment only under explicit conditions.

    Each period uses {"non_ad_units": <number/None>, "days": <positive>,
    "mature": <bool/None>}.  ``matched_windows`` confirms same item/market,
    measurement definitions, attribution coverage and comparable exposure; unit
    returns/refunds must use the same basis.  It does not mean causality.

    Controls must be unaffected by the tested ad changes and represent the same
    contemporaneous trend.  ``counterfactual_design_validated`` confirms the
    caller has evaluated those design assumptions (e.g. stock/price/promotion,
    seasonality and pretrends).  A boolean cannot itself validate them.  Without
    controls, maturity or this confirmation, the causal increment stays None.

    ``control_ratio`` multiplies own baseline daily units by control's current /
    baseline daily ratio; zero control baseline is undefined.  Explicit alternate
    ``difference_in_differences`` subtracts the control's absolute daily change,
    requiring comparable absolute scale.  Negative estimates remain negative.
    Non-ad-attributed units are not necessarily organic search units; low TACOS
    is neither an input nor proof of ad-driven increment.  No rank model is fit.
    """
    matched = _flag(matched_windows, "matched_windows")
    design = _flag(counterfactual_design_validated, "counterfactual_design_validated")
    if adjustment not in {"control_ratio", "difference_in_differences"}:
        raise ValueError("adjustment must be control_ratio or difference_in_differences")
    periods = {
        "baseline": _non_ad_period(baseline, "baseline"),
        "current": _non_ad_period(current, "current"),
        "control_baseline": _non_ad_period(control_baseline, "control_baseline"),
        "control_current": _non_ad_period(control_current, "control_current"),
    }
    result: dict[str, Any] = {
        "identification_status": "not_identified", "reason": None,
        "adjustment": adjustment, "matched_windows": matched,
        "counterfactual_design_validated": design, "periods": periods,
        "descriptive_non_ad_change_units_per_day": None,
        "descriptive_change_at_current_duration": None,
        "counterfactual_current_non_ad_units": None,
        "incremental_non_ad_units_estimate": None,
        "uncertainty_interval": None, "usable_as_committed_budget_recovery": False,
        "caveats": [
            "non_ad_attributed_does_not_mean_organic_search",
            "low_tacos_does_not_identify_ad_caused_non_ad_sales",
            "no_rank_or_indexing_causal_function_estimated",
            "conditional_point_estimate_has_no_sampling_or_design_uncertainty_interval",
            "validation_flag_records_caller_judgment_not_a_statistical_validation_test",
        ],
    }
    if not matched:
        result["reason"] = "period_scope_and_measurement_matching_not_confirmed"
        return result
    if any(periods[k]["status"] != "usable" for k in ("baseline", "current")):
        result["reason"] = "missing_or_immature_own_baseline_or_current"
        return result
    b, c = periods["baseline"], periods["current"]
    change = c["daily_units"] - b["daily_units"]
    result["descriptive_non_ad_change_units_per_day"] = change
    result["descriptive_change_at_current_duration"] = change * c["days"]
    if any(periods[k]["status"] != "usable" for k in ("control_baseline", "control_current")):
        result["reason"] = "missing_or_immature_contemporaneous_control"
        return result
    if not design:
        result["reason"] = "counterfactual_design_not_validated"
        return result
    cb, cc = periods["control_baseline"], periods["control_current"]
    if adjustment == "control_ratio":
        if cb["daily_units"] == 0:
            result["reason"] = "zero_control_baseline_ratio_undefined"
            return result
        trend = cc["daily_units"] / cb["daily_units"]
        expected_daily = b["daily_units"] * trend
        result["control_trend_ratio"] = trend
    else:
        trend_change = cc["daily_units"] - cb["daily_units"]
        expected_daily = b["daily_units"] + trend_change
        result["control_daily_change"] = trend_change
        if expected_daily < 0:
            result["reason"] = "negative_counterfactual_mean_design_incompatible"
            return result
    expected = expected_daily * c["days"]
    result.update(
        identification_status="conditional_on_design_assumptions",
        reason="matched_mature_control_adjustment_with_explicit_design_assumptions",
        counterfactual_current_non_ad_units=expected,
        incremental_non_ad_units_estimate=c["non_ad_units"] - expected,
    )
    return result


__all__ = [
    "wilson_interval", "calibrate_ad_evidence", "required_order_cvr",
    "zero_order_probability", "evaluate_entry_decision", "estimate_non_ad_increment",
]
