"""Pure conditional clearance calculator; no I/O, account calls or fitted forecast.

Public API: simulate_path(config, *, with_ads), compare_paths(config), self_test().
Daily demand/CPC/CVR may be scalars or horizon_days-long lists. Budget/capacity
windows are consecutive 30-day windows, NOT calendar months. None means unknown;
numeric zero is an explicit zero. Candidate budgets constrain research, approved
budget is reported separately and NEVER inferred from an economic headroom.

Inventory is expected fractional units. non_ad_baseline_units is kept identical
in ad/no-ad paths; the API deliberately has no speculative organic-growth input.
M=pre_ad_cash_per_dispatch must already include expected refund cash effects.
Refund lag affects physical availability only; M is ultimate expected proceeds,
not a dated cash receipt. Returned stock retains its original inventory age.

totalnet is available only when the path's modeled money inputs are complete.
modeled_totalnet is the sum of KNOWN components and is never a complete figure
when unknowns remain. Feasibility, cost completeness and permission are separate.
All results remain conditional, even when input fields happen to be complete.
"""

from __future__ import annotations

from calendar import monthrange
from copy import deepcopy
from datetime import date, timedelta
from math import ceil, isfinite


EPS = 1e-10


def _number(value, name, *, minimum=None, maximum=None, optional=False):
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} must be a finite number; unknown is not zero")
    value = float(value)
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be <= {maximum}")
    return value


def _series(value, length, name, *, optional=False, minimum=0, maximum=None):
    values = value if isinstance(value, (list, tuple)) else [value] * length
    if len(values) != length:
        raise ValueError(f"{name} needs {length} entries")
    return [_number(v, f"{name}[{i}]", optional=optional, minimum=minimum,
                    maximum=maximum) for i, v in enumerate(values)]


def _truth(value, name):
    if value is not None and type(value) is not bool:
        raise ValueError(f"{name} must be true, false, or None (unknown)")
    return value


def _and_truth(*values):
    if False in values:
        return False
    return None if None in values else True


def _safe_ratio(numerator, denominator):
    return numerator / denominator if denominator > EPS else None


def _prepare(config):
    c = deepcopy(config)
    n = c.get("horizon_days", 90)
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 90:
        raise ValueError("horizon_days must be an integer from 1 to 90")
    c["horizon_days"] = n
    c["start"] = date.fromisoformat(c["start_date"])
    windows = ceil(n / 30)
    for key in ("desired_ad_units", "non_ad_baseline_units", "cpc", "order_cvr", "units_per_order"):
        c[key] = _series(c.get(key), n, key, maximum=1 if key == "order_cvr" else None)
    c["daily_requested_clicks"] = (None if c.get("daily_requested_clicks") is None else
                                    _series(c["daily_requested_clicks"], n, "daily_requested_clicks"))
    if any(x <= 0 for x in c["units_per_order"]):
        raise ValueError("units_per_order must be positive")
    for key in ("candidate_monthly_budgets", "monthly_click_capacity"):
        c[key] = _series(c.get(key), windows, key, optional=True)
    for key in ("candidate_total_budget", "approved_total_budget"):
        c[key] = _number(c.get(key), key, minimum=0, optional=True)
    c["price"] = _number(c.get("price"), "price", minimum=0, optional=True)
    c["pre_ad_cash_per_dispatch"] = _number(c.get("pre_ad_cash_per_dispatch"),
                                             "pre_ad_cash_per_dispatch", optional=True)
    c["return_rate"] = _number(c.get("return_rate"), "return_rate", minimum=0, maximum=1)
    c["return_damage_fraction"] = _number(c.get("return_damage_fraction"),
                                            "return_damage_fraction", minimum=0, maximum=1)
    lag = c.get("return_lag_days")
    if isinstance(lag, bool) or not isinstance(lag, int) or lag < 0:
        raise ValueError("return_lag_days must be an explicit nonnegative integer")
    for key in ("terminal_per_unit", "terminal_pending_return_per_unit", "damaged_return_net_per_unit"):
        c[key] = _number(c.get(key), key, optional=True)
    for key in ("terminal_feasible", "ad_route_feasible"):
        c[key] = _truth(c.get(key), key)
    policy = c.get("inventory_policy", "fifo")
    if policy not in ("fifo", "input_order"):
        raise ValueError("inventory_policy must be fifo or input_order")
    c["inventory_policy"] = policy
    batches = c.get("inventory_batches")
    if not isinstance(batches, list):
        raise ValueError("inventory_batches must be a list of currently sellable batches")
    for i, b in enumerate(batches):
        b["batch_id"] = str(b.get("batch_id", i))
        b["units"] = _number(b.get("units"), f"batch {i} units", minimum=0)
        b["age_days"] = _number(b.get("age_days"), f"batch {i} age_days", minimum=0, optional=True)
        b["volume_m3_per_unit"] = _number(b.get("volume_m3_per_unit"),
                                            f"batch {i} volume_m3_per_unit", minimum=0, optional=True)
        if b["units"] > EPS and b["volume_m3_per_unit"] == 0:
            raise ValueError(f"batch {i} physical stock volume must be positive or None (unknown)")
    bands = c["aged_fee_bands"] = c.get("aged_fee_bands")
    if bands is not None:
        if not isinstance(bands, list):
            raise ValueError("aged_fee_bands must be a list or None")
        for i, band in enumerate(bands):
            lo = _number(band.get("min_age_days"), "min_age_days", minimum=0)
            hi = _number(band.get("max_age_days"), "max_age_days", minimum=lo, optional=True)
            band.update(min_age_days=lo, max_age_days=hi,
                        rate_per_m3=_number(band.get("rate_per_m3"), "rate_per_m3", minimum=0),
                        minimum_per_unit=_number(band.get("minimum_per_unit"), "minimum_per_unit", minimum=0))
            for previous in bands[:i]:
                if lo <= (previous["max_age_days"] if previous["max_age_days"] is not None else float("inf")) and previous["min_age_days"] <= (hi if hi is not None else float("inf")):
                    raise ValueError("aged fee bands overlap")
    rates = c.get("ordinary_storage_rates")
    if rates is not None:
        if not isinstance(rates, dict):
            raise ValueError("ordinary_storage_rates uses explicit YYYY-MM keys")
        for key, value in rates.items():
            rates[key] = _number(value, f"ordinary_storage_rates {key}", minimum=0, optional=True)
    if not isinstance(c.get("unmodeled_fee_items", []), list):
        raise ValueError("unmodeled_fee_items must be a list")
    return c


def _aged_cost(batches, day, bands):
    total, unknown = 0.0, []
    for b in batches:
        if b["units"] <= EPS:
            continue
        if bands == []:  # Explicitly stated no applicable surcharge, not missing data.
            continue
        if bands is None or b["age_days"] is None:
            unknown.append("aged_storage_schedule_or_batch_age")
            continue
        age = b["age_days"] + day
        band = next((x for x in bands if x["min_age_days"] <= age and
                     (x["max_age_days"] is None or age <= x["max_age_days"])), None)
        if band is None:
            unknown.append(f"aged_storage_uncovered_age:{age:g}")
            continue
        volume = b["volume_m3_per_unit"]
        if volume is None and band["rate_per_m3"] > 0:
            unknown.append("aged_storage_volume")
            continue
        total += b["units"] * max((volume or 0.0) * band["rate_per_m3"], band["minimum_per_unit"])
    return total, unknown


def _volume(batches):
    if any(b["units"] > EPS and b["volume_m3_per_unit"] is None for b in batches):
        return None
    return sum(b["units"] * (b["volume_m3_per_unit"] or 0) for b in batches)


def _dispatch(batches, units, *, fifo):
    # Age is measured at the common initial date; return batches keep that age.
    order = sorted(range(len(batches)), key=lambda i: -(batches[i]["age_days"] or 0)) if fifo else range(len(batches))
    taken = []
    for i in order:
        if units <= EPS:
            break
        b = batches[i]
        take = min(units, b["units"])
        if take <= EPS:
            continue
        b["units"] -= take
        units -= take
        taken.append(dict(b, units=take))
    return taken


def simulate_path(config, *, with_ads=True):
    """Compute one expected-units policy, respecting explicit research constraints.

    The ad desire series is an incremental AD-unit target, not total sales. Baseline
    non-ad demand gets inventory priority. Unknown capacity permits calculation of
    a demand/budget-conditional UPPER BOUND; it does not assert unlimited traffic.
    With daily_requested_clicks, clicks feed FORWARD to sales and zero conversion
    still costs money. Without it, units reverse to required clicks; positive ad
    desire with zero conversion is rejected rather than inventing finite clicks.
    Returns can be reused on a later day (lag 0: end of the same day); there is no
    infinite intraday resale loop. Damage/disposal value is charged in expectation
    at dispatch; M must exclude that additional damage disposition cost.
    """
    c = _prepare(config)
    n, start = c["horizon_days"], c["start"]
    batches = deepcopy(c["inventory_batches"])
    initial = sum(b["units"] for b in batches)
    months = []
    for i in range(ceil(n / 30)):
        months.append(dict(window=i + 1, starting_stock=None, ending_stock=None,
                           ad_units=0.0, non_ad_units=0.0, dispatched_units=0.0,
                           clicks=0.0, ad_spend=0.0, ordinary_storage=0.0,
                           aged_storage=0.0, sales_cash=0.0, damage_net=0.0,
                           desired_ad_units=0.0, unmet_ad_units=0.0,
                           unmet_non_ad_units=0.0, binding_constraints=[]))
    daily, fee_nodes, pending, unknowns = [], [], [], set(c.get("unmodeled_fee_items", []))
    total_spend, all_damage, all_net_kept = 0.0, 0.0, 0.0
    unknown_money = set(c.get("unmodeled_fee_items", []))
    fifo_unknown_age = c["inventory_policy"] == "fifo" and sum(b["units"] > EPS for b in batches) > 1 and any(b["age_days"] is None and b["units"] > EPS for b in batches)
    if fifo_unknown_age:
        unknowns.add("fifo_batch_age_unknown; allocation_is_input_order_for_unknown_ages")

    for day in range(n):
        when, mi = start + timedelta(days=day), day // 30
        m = months[mi]
        due = [event for event in pending if event["due_day"] <= day]
        pending = [event for event in pending if event["due_day"] > day]
        batches.extend(dict(event["batch"]) for event in due if event["batch"]["units"] > EPS)
        opening = sum(b["units"] for b in batches)
        open_vol = _volume(batches)
        if m["starting_stock"] is None:
            m["starting_stock"] = opening
        aged, missing = (0.0, []) if when.day != 15 else _aged_cost(batches, day, c["aged_fee_bands"])
        if when.day == 15:
            fee_nodes.append(dict(date=when.isoformat(), opening_stock=opening,
                                  known_aged_fee=aged, unknowns=missing))
        unknown_money.update(missing)
        desired_baseline = c["non_ad_baseline_units"][day]
        baseline = min(desired_baseline, opening)
        available_ad = max(0.0, opening - baseline)
        ad_desire = c["desired_ad_units"][day] if with_ads else 0.0
        cpc, conversion = c["cpc"][day], c["order_cvr"][day] * c["units_per_order"][day]
        bindings = []
        if baseline + ad_desire > opening + EPS:
            bindings.append("sellable_inventory")
        requested_clicks = c["daily_requested_clicks"][day] if with_ads and c["daily_requested_clicks"] is not None else None
        if requested_clicks is not None:
            # A stocked but non-converting listing can still incur click expense.
            desired_clicks = min(requested_clicks, available_ad / conversion) if conversion > 0 else requested_clicks
            if available_ad <= EPS:
                desired_clicks = 0.0
            if desired_clicks + EPS < requested_clicks:
                bindings.append("sellable_inventory")
        else:
            if ad_desire > EPS and available_ad > EPS and conversion == 0:
                raise ValueError("positive desired_ad_units with zero CVR needs daily_requested_clicks for a paid failure branch")
            desired_clicks = min(ad_desire, available_ad) / conversion if conversion > 0 else 0.0
        limits = {"demand_and_inventory": desired_clicks}
        capacity = c["monthly_click_capacity"][mi]
        if capacity is not None:
            limits["monthly_click_capacity"] = max(0.0, capacity - m["clicks"])
        monthly_budget = c["candidate_monthly_budgets"][mi]
        if cpc > 0 and monthly_budget is not None:
            limits["candidate_monthly_budget"] = max(0.0, monthly_budget - m["ad_spend"]) / cpc
        if cpc > 0 and c["candidate_total_budget"] is not None:
            limits["candidate_total_budget"] = max(0.0, c["candidate_total_budget"] - total_spend) / cpc
        clicks = max(0.0, min(limits.values()))
        if clicks + EPS < desired_clicks:
            bindings.extend(k for k, v in limits.items() if k != "demand_and_inventory" and abs(v - clicks) <= EPS)
        ad, spend = clicks * conversion, clicks * cpc
        dispatch = baseline + ad
        taken = _dispatch(batches, dispatch, fifo=c["inventory_policy"] == "fifo" and not fifo_unknown_age)
        if abs(sum(b["units"] for b in taken) - dispatch) > 1e-7:
            raise AssertionError("physical dispatch exceeded available stock")
        return_good = dispatch * c["return_rate"] * (1 - c["return_damage_fraction"])
        damage = dispatch * c["return_rate"] * c["return_damage_fraction"]
        all_damage += damage
        all_net_kept += dispatch * (1 - c["return_rate"])
        for b in taken:
            returned = dict(b, units=b["units"] * c["return_rate"] * (1 - c["return_damage_fraction"]))
            if returned["units"] <= EPS:
                continue
            if c["return_lag_days"] == 0:
                batches.append(returned)
            else:
                pending.append(dict(due_day=day + c["return_lag_days"], batch=returned))
        # Prune depleted entries while retaining ages of reusable returned cohorts.
        batches = [b for b in batches if b["units"] > EPS]
        closing = sum(b["units"] for b in batches)
        close_vol = _volume(batches)
        month_key = f"{when.year:04d}-{when.month:02d}"
        rate = (c.get("ordinary_storage_rates") or {}).get(month_key)
        normal = 0.0
        if opening > EPS or closing > EPS:
            if rate is None:
                unknown_money.add(f"ordinary_storage_rate:{month_key}")
            elif rate > 0 and (open_vol is None or close_vol is None):
                unknown_money.add("ordinary_storage_volume")
            elif rate > 0:
                normal = (open_vol + close_vol) / 2 * rate / monthrange(when.year, when.month)[1]
        cash = 0.0
        if dispatch > EPS:
            if c["pre_ad_cash_per_dispatch"] is None:
                unknown_money.add("pre_ad_cash_per_dispatch")
            else:
                cash = dispatch * c["pre_ad_cash_per_dispatch"]
        damage_net = 0.0
        if damage > EPS:
            if c["damaged_return_net_per_unit"] is None:
                unknown_money.add("damaged_return_disposition_net")
            else:
                damage_net = damage * c["damaged_return_net_per_unit"]
        row = dict(day=day + 1, date=when.isoformat(), window=mi + 1,
                   opening_stock=opening, ending_stock=closing, ad_units=ad,
                   non_ad_units=baseline, dispatched_units=dispatch,
                   desired_ad_units=ad_desire, unmet_ad_units=max(0.0, ad_desire - ad),
                   unmet_non_ad_units=max(0.0, desired_baseline - baseline),
                   clicks=clicks, ad_spend=spend, ordinary_storage=normal,
                   aged_storage=aged, sales_cash=cash, damage_net=damage_net,
                   returned_reusable_units=return_good, damaged_return_units=damage,
                   binding_constraints=bindings)
        for key in ("ad_units", "non_ad_units", "dispatched_units", "desired_ad_units",
                    "unmet_ad_units", "unmet_non_ad_units", "clicks", "ad_spend",
                    "ordinary_storage", "aged_storage", "sales_cash", "damage_net"):
            m[key] += row[key]
        m["ending_stock"] = closing
        m["binding_constraints"] = sorted(set(m["binding_constraints"] + bindings))
        daily.append(row)
        total_spend += spend

    ending = sum(b["units"] for b in batches)
    pending_good = sum(x["batch"]["units"] for x in pending)
    terminal, pending_terminal = 0.0, 0.0
    if ending > EPS:
        if c["terminal_per_unit"] is None:
            unknown_money.add("terminal_per_unit")
        else:
            terminal = ending * c["terminal_per_unit"]
    if pending_good > EPS:
        if c["terminal_pending_return_per_unit"] is None:
            unknown_money.add("terminal_pending_return_per_unit")
        else:
            pending_terminal = pending_good * c["terminal_pending_return_per_unit"]
    aggregate = {key: sum(m[key] for m in months) for key in
                 ("ad_units", "non_ad_units", "dispatched_units", "clicks", "ad_spend",
                  "ordinary_storage", "aged_storage", "sales_cash", "damage_net",
                  "desired_ad_units", "unmet_ad_units", "unmet_non_ad_units")}
    component_net = aggregate["sales_cash"] + aggregate["damage_net"] - aggregate["ad_spend"] - aggregate["ordinary_storage"] - aggregate["aged_storage"] + terminal + pending_terminal
    unknowns.update(unknown_money)
    capacity_complete = all(x is not None for x in c["monthly_click_capacity"])
    # A number can be a sensitivity assumption; presence is not verification.
    capacity_verified = capacity_complete and c.get("click_capacity_status") == "verified_ceiling"
    if with_ads and not capacity_verified:
        unknowns.add("monthly_click_capacity_unverified; budget/demand_upper_bound_only")
    if with_ads and c.get("ad_response_parameters_status") != "validated":
        unknowns.add("ad_response_parameters_unvalidated")
    if with_ads and c["candidate_total_budget"] is None and any(x is None for x in c["candidate_monthly_budgets"]):
        unknowns.add("candidate_budget_not_fully_bounded; research_demand_upper_bound_only")
    if c.get("non_ad_baseline_status") != "verified_natural_baseline":
        unknowns.add("non_ad_baseline_not_verified_natural")
    remaining_needs_terminal = ending + pending_good > EPS
    feasibility = c["terminal_feasible"] if remaining_needs_terminal else True
    if with_ads:
        feasibility = _and_truth(feasibility, c["ad_route_feasible"])
    if feasibility is None:
        unknowns.add("route_feasibility_unknown")
    if abs(initial - ending - pending_good - all_net_kept - all_damage) > 1e-7:
        raise AssertionError("inventory conservation failed")
    for i, m in enumerate(months):
        if c["candidate_monthly_budgets"][i] is not None and m["ad_spend"] > c["candidate_monthly_budgets"][i] + EPS:
            raise AssertionError("monthly candidate budget exceeded")
        if c["monthly_click_capacity"][i] is not None and m["clicks"] > c["monthly_click_capacity"][i] + EPS:
            raise AssertionError("click capacity exceeded")
    if c["candidate_total_budget"] is not None and total_spend > c["candidate_total_budget"] + EPS:
        raise AssertionError("total candidate budget exceeded")
    gross = aggregate["dispatched_units"] * c["price"] if c["price"] is not None else None
    ad_sales = aggregate["ad_units"] * c["price"] if c["price"] is not None else None
    aggregate.update(ending_stock=ending, reusable_returns_pending=pending_good,
                     net_kept_units=all_net_kept, damaged_return_units=all_damage,
                     terminal_net=terminal, pending_return_terminal_net=pending_terminal,
                     gross_sales=gross, ad_sales=ad_sales,
                     ad_cpa=_safe_ratio(total_spend, aggregate["ad_units"]),
                     acos=_safe_ratio(total_spend, ad_sales) if ad_sales is not None else None,
                     tacos=_safe_ratio(total_spend, gross) if gross is not None else None,
                     modeled_totalnet=component_net,
                     totalnet=None if unknown_money else component_net)
    return dict(path="ad_plus_terminal" if with_ads else "hold_no_ad_plus_terminal",
                status="conditional_not_forecast_not_approved", feasible=feasibility,
                click_mode="forward_requested_clicks" if c["daily_requested_clicks"] is not None else "reverse_required_clicks",
                capacity_inputs_complete=capacity_complete if with_ads else None,
                capacity_verified=capacity_verified if with_ads else None,
                approved_total_budget=c["approved_total_budget"],
                candidate_total_budget=c["candidate_total_budget"],
                spend_within_approved_amount=(total_spend <= c["approved_total_budget"] + EPS) if c["approved_total_budget"] is not None else None,
                monetary_completeness=not unknown_money,
                unmodeled_fee_items=sorted(unknown_money), unknowns=sorted(unknowns),
                summary=aggregate, monthly=months, daily=daily, fee_nodes=fee_nodes,
                limitations=["expected fractional units; not realized order/inventory records",
                             "monthly capacity is a ceiling, not evidence that clicks can be bought on these dates",
                             "same baseline in both paths; no assumed organic uplift finances the ad budget",
                             "M includes expected refund cash; return lag is physical only, not cash settlement timing",
                             "terminal pending-return value can settle after the modeled horizon",
                             "candidate research budgets never authorize account execution"])


def _immediate(config, key, quantity):
    path = config.get(key) or {}
    feasible = _truth(path.get("feasible"), f"{key}.feasible")
    value = _number(path.get("net_per_unit"), f"{key}.net_per_unit", optional=True)
    unknown = list(path.get("unmodeled_fee_items", []))
    if value is None and quantity > EPS:
        unknown.append("net_per_unit")
    modeled = quantity * value if value is not None else 0.0
    return dict(path=key, feasible=feasible, monetary_completeness=not unknown,
                totalnet=None if unknown else modeled, modeled_totalnet=modeled,
                unmodeled_fee_items=unknown,
                status="conditional_quote; unknown eligibility is not a feasible optimum")


def compare_paths(config):
    """Compare identical initial sellable inventory and expected ultimate proceeds.

    Headroom is conditional on THIS constrained dispatch/terminal trajectory.
    Changing a candidate budget changes sales, stock and headroom; it is not an
    optimizer, a released allowance, or proof that a fixed point is achievable.
    Only explicit feasible=True + complete money paths enter the conditional cash
    comparison. Feasible denotes route eligibility, never achievable sales.
    Unknown-eligibility paths may be shown in conditional benchmarks, never chosen
    as the feasible optimum. Missing alternatives prevent global-optimum claims.
    """
    c = _prepare(config)
    q = sum(b["units"] for b in c["inventory_batches"])
    ad = simulate_path(config, with_ads=True)
    hold = simulate_path(config, with_ads=False)
    immediate = [_immediate(config, k, q) for k in ("immediate_disposal", "immediate_liquidation")]
    entries = {x["path"]: dict(path=x["path"], feasible=x["feasible"],
                totalnet=x["summary"]["totalnet"], modeled_totalnet=x["summary"]["modeled_totalnet"],
                monetary_completeness=x["monetary_completeness"],
                unmodeled_fee_items=x["unmodeled_fee_items"]) for x in (ad, hold)}
    entries.update({x["path"]: x for x in immediate})
    alternatives = [x for x in entries.values() if x["path"] != "ad_plus_terminal"]
    feasible_alts = [x for x in alternatives if x["feasible"] is True and x["totalnet"] is not None]
    all_feasible = [x for x in entries.values() if x["feasible"] is True and x["totalnet"] is not None]
    conditional_alts = [x for x in alternatives if x["feasible"] is not False]
    best = max(all_feasible, key=lambda x: x["totalnet"]) if all_feasible else None
    comparator = max(feasible_alts, key=lambda x: x["totalnet"]) if feasible_alts else None
    # A missing quote is not a zero-valued competitor in a conditional optimum.
    conditional_alts = [x for x in conditional_alts if not x["unmodeled_fee_items"]]
    conditional_best = max(conditional_alts, key=lambda x: x["modeled_totalnet"]) if conditional_alts else None
    pre_ad_net = ad["summary"]["modeled_totalnet"] + ad["summary"]["ad_spend"]
    signed = pre_ad_net - comparator["totalnet"] if comparator and ad["monetary_completeness"] else None
    conditional_signed = pre_ad_net - conditional_best["modeled_totalnet"] if conditional_best else None
    remaining_unknowns = [x["path"] for x in alternatives if x["feasible"] is None or
                          (x["feasible"] is not False and x["totalnet"] is None)]
    verified_basis = (signed is not None and not remaining_unknowns and ad["feasible"] is True
                      and ad["capacity_verified"] and not ad["unknowns"]
                      and config.get("ad_response_parameters_status") == "validated")
    for x in alternatives:
        entries[x["path"]]["ad_delta_totalnet"] = (ad["summary"]["totalnet"] - x["totalnet"]) if ad["summary"]["totalnet"] is not None and x["totalnet"] is not None else None
        entries[x["path"]]["ad_delta_known_components"] = ad["summary"]["modeled_totalnet"] - x["modeled_totalnet"] if not x["unmodeled_fee_items"] else None
    return dict(status="conditional_decision_support_not_a_validated_forecast", paths=entries,
                simulations={"ad": ad, "hold": hold},
                best_conditional_cash_path_among_eligible_routes=best["path"] if best else None,
                best_executable_path=None, execution_ready=False,
                feasibility_definition="route eligibility only; not traffic/sales attainability or execution authorization",
                feasible_alternative_benchmark=comparator["path"] if comparator else None,
                conditional_alternative_benchmark=conditional_best["path"] if conditional_best else None,
                global_optimum_identified=False,
                alternatives_with_unresolved_eligibility_or_money=remaining_unknowns,
                ad_spend_headroom=dict(
                    basis="fixed constrained sales/stock trajectory before advertising spend; not an optimizer",
                    signed_vs_feasible_alternative=signed,
                    max_nonnegative_vs_feasible_alternative=max(0.0, signed) if signed is not None else None,
                    conditional_signed_vs_known_component_alternative=conditional_signed,
                    conditional_max_nonnegative=max(0.0, conditional_signed) if conditional_signed is not None else None,
                    rigid_headroom=max(0.0, signed) if verified_basis else None,
                    rigid_basis_verified=verified_basis,
                    approval_inferred=False),
                evidence_snapshot=config.get("evidence_snapshot", "caller-supplied conditions; not live verified"))


def self_test():
    """Small meaningful invariants for constraint, unknown, return and comparison logic."""
    base = dict(start_date="2026-10-01", horizon_days=90,
                inventory_batches=[dict(batch_id="a", units=100, age_days=10, volume_m3_per_unit=.001)],
                price=10, pre_ad_cash_per_dispatch=3, return_rate=0,
                return_lag_days=0, return_damage_fraction=0,
                desired_ad_units=1, non_ad_baseline_units=0,
                non_ad_baseline_status="verified_natural_baseline",
                cpc=1, order_cvr=.5, units_per_order=1,
                candidate_total_budget=None, candidate_monthly_budgets=None,
                monthly_click_capacity=None, ordinary_storage_rates={"2026-10":0,"2026-11":0,"2026-12":0},
                aged_fee_bands=[], terminal_per_unit=-1,
                terminal_feasible=True, ad_route_feasible=True,
                immediate_disposal=dict(net_per_unit=-1, feasible=True),
                immediate_liquidation=dict(net_per_unit=0, feasible=None))
    tests = []
    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        tests.append(name)
    b = deepcopy(base); b["candidate_total_budget"] = 10
    x = simulate_path(b)
    check("total budget binds expected units", abs(x["summary"]["ad_spend"]-10)<EPS and abs(x["summary"]["ad_units"]-5)<EPS)
    check("unknown capacity is conditional upper bound", not x["capacity_verified"] and "not_forecast" in x["status"])
    b = deepcopy(base); b["monthly_click_capacity"] = [4,0,2]; b["candidate_monthly_budgets"] = [1,100,100]
    x = simulate_path(b)
    check("monthly budget and click limits both bind", abs(x["summary"]["ad_spend"]-3)<EPS and abs(x["summary"]["ad_units"]-1.5)<EPS)
    b = deepcopy(base); b["inventory_batches"][0]["units"] = 2
    x = simulate_path(b)
    check("physical inventory cannot be oversold", abs(x["summary"]["ad_units"]-2)<EPS and abs(x["summary"]["ending_stock"])<EPS)
    b["return_rate"] = .5; b["return_damage_fraction"] = .2; b["return_lag_days"] = 100
    b["damaged_return_net_per_unit"] = -2; b["terminal_pending_return_per_unit"] = -1
    x = simulate_path(b)
    check("late returns not recycled early", abs(x["summary"]["ad_units"]-2)<EPS and abs(x["summary"]["reusable_returns_pending"]-.8)<EPS and abs(x["summary"]["damaged_return_units"]-.2)<EPS)
    b["terminal_pending_return_per_unit"] = None
    x = simulate_path(b)
    check("pending-return unknown value is not zero", x["summary"]["totalnet"] is None and "terminal_pending_return_per_unit" in x["unmodeled_fee_items"])
    b = deepcopy(base); b["desired_ad_units"] = 0; b["candidate_total_budget"] = 0
    x = compare_paths(b)
    check("unknown liquidation cannot win eligible cash comparison", x["best_conditional_cash_path_among_eligible_routes"] != "immediate_liquidation" and x["conditional_alternative_benchmark"] == "immediate_liquidation")
    check("manual/unverified response cannot release rigid budget", x["ad_spend_headroom"]["rigid_headroom"] is None)
    b = deepcopy(base); b["ordinary_storage_rates"] = None
    x = simulate_path(b)
    check("missing storage fee is not zero", x["summary"]["totalnet"] is None and not x["monetary_completeness"])
    b = deepcopy(base); b["inventory_batches"] = []; b["order_cvr"] = 0
    x = simulate_path(b)
    check("zero inventory and CVR remain defined", x["summary"]["dispatched_units"]==0 and x["summary"]["ad_cpa"] is None)
    b = deepcopy(base); b["candidate_total_budget"] = 10; b["approved_total_budget"] = 0
    x = simulate_path(b)
    check("candidate research and execution approval separate", x["summary"]["ad_spend"]==10 and x["spend_within_approved_amount"] is False)
    b = deepcopy(base); b["order_cvr"] = 0; b["daily_requested_clicks"] = 1; b["candidate_total_budget"] = 10
    x = simulate_path(b)
    check("paid no-conversion branch retains click expense", x["summary"]["ad_spend"]==10 and x["summary"]["ad_units"]==0)
    b = deepcopy(base); b["return_rate"] = .1; b["candidate_total_budget"] = 10
    x = simulate_path(b); s = x["summary"]; initial = 100; terminal = -1
    identity = s["dispatched_units"] * (3 - (1-.1)*terminal) - s["ad_spend"] - s["ordinary_storage"] - s["aged_storage"]
    check("terminal economic bridge prevents double counting", abs(s["modeled_totalnet"] - initial*terminal - identity)<1e-8)
    b = deepcopy(base); del b["aged_fee_bands"]; b["horizon_days"] = 15; b["desired_ad_units"] = 0
    x = simulate_path(b)
    check("omitted aged fee table becomes unknown at fee node", x["summary"]["totalnet"] is None and "aged_storage_schedule_or_batch_age" in x["unmodeled_fee_items"])
    b = deepcopy(base); b["inventory_batches"][0]["volume_m3_per_unit"] = 0
    rejected = False
    try:
        simulate_path(b)
    except ValueError as exc:
        rejected = "volume must be positive" in str(exc)
    check("positive physical stock cannot have zero volume", rejected)
    b = deepcopy(base); b["order_cvr"] = 1
    x = compare_paths(b)
    check("conditional cash winner is never executable without attainable-sales validation", x["best_conditional_cash_path_among_eligible_routes"] == "ad_plus_terminal" and x["best_executable_path"] is None and x["execution_ready"] is False)
    return dict(passed=len(tests), tests=tests)


if __name__ == "__main__":
    import json
    print(json.dumps(self_test(), ensure_ascii=False, indent=2))
