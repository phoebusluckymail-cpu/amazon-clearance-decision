"""Run offline v0.4 decision cases from saved evidence; never calls an account."""
from pathlib import Path
from copy import deepcopy
from datetime import date, timedelta
from math import ceil
import csv
import json

from clearance_decision_v04 import compare_paths, simulate_path, self_test
from ad_evidence_update_v04 import (
    calibrate_ad_evidence, wilson_interval, required_order_cvr,
    evaluate_entry_decision, estimate_non_ad_increment, zero_order_probability,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'outputs/广告清货决策模型_v0.4_2026-10-21'
OUT.mkdir(exist_ok=True)
legacy = json.loads((ROOT / 'outputs/三个月广告综合预测_2026-10-20/参数与月度结果.json').read_text(encoding='utf-8'))
refund = json.loads((ROOT / 'outputs/桌垫广告成本取数_2026-10-19/退货损失估算.json').read_text(encoding='utf-8'))
targets = json.loads((ROOT / 'outputs/竞品组三个月预测_2026-10-20/三个月计算与竞品分层.json').read_text(encoding='utf-8'))
P, M, R, Q = 6.05, refund['expected_pre_ad_recovery'], refund['refund_ratio_proxy'], 95.
START = date(2026, 10, 21)  # Illustrative fee calendar, not a launch date.
TERMINALS = {'弃置条件': -1.19, '清货10%估值条件': P * .1 * .85 - .52}
UNMODELED = ['适用费用税/利用率附加未核', '未来费率沿用旧标准', '库存95与库龄132未勾稽']
BANDS = [
    dict(min_age_days=0, max_age_days=240, rate_per_m3=0, minimum_per_unit=0),
    dict(min_age_days=241, max_age_days=270, rate_per_m3=47.99, minimum_per_unit=0),
    dict(min_age_days=271, max_age_days=300, rate_per_m3=125.16, minimum_per_unit=0),
    dict(min_age_days=301, max_age_days=330, rate_per_m3=129.92, minimum_per_unit=0),
    dict(min_age_days=331, max_age_days=365, rate_per_m3=135.98, minimum_per_unit=0),
    dict(min_age_days=366, max_age_days=455, rate_per_m3=227.63, minimum_per_unit=.20),
    dict(min_age_days=456, max_age_days=None, rate_per_m3=261.97, minimum_per_unit=.25),
]


def config(days, age, terminal):
    return dict(
        start_date=START.isoformat(), horizon_days=days,
        inventory_batches=[dict(batch_id='历史95件独立年龄情景', units=Q,
                               age_days=age + 2, volume_m3_per_unit=.0017)],
        price=P, pre_ad_cash_per_dispatch=M, return_rate=R,
        return_lag_days=0, return_damage_fraction=0,
        damaged_return_net_per_unit=None, terminal_pending_return_per_unit=None,
        desired_ad_units=0, non_ad_baseline_units=1/90,
        non_ad_baseline_status='historical_total_proxy_not_identified_natural',
        cpc=.336, order_cvr=.06, units_per_order=1,
        candidate_total_budget=None, candidate_monthly_budgets=[None] * ceil(days/30),
        approved_total_budget=None, monthly_click_capacity=[None] * ceil(days/30),
        click_capacity_status='unknown', ad_response_parameters_status='unvalidated',
        ordinary_storage_rates={'2026-10': 52.2, '2026-11': 52.2, '2026-12': 52.2, '2027-01': 27.54},
        aged_fee_bands=deepcopy(BANDS), terminal_per_unit=terminal,
        terminal_feasible=None, ad_route_feasible=None,
        immediate_disposal=dict(net_per_unit=-1.19, feasible=None,
                                unmodeled_fee_items=['处置费用税/其他适用新增费未核']),
        immediate_liquidation=dict(net_per_unit=TERMINALS['清货10%估值条件'], feasible=None,
                                   unmodeled_fee_items=['清货费用税/其他适用新增费未核']),
        unmodeled_fee_items=UNMODELED.copy(), inventory_policy='fifo',
        evidence_snapshot='2026-10-19/20旧快照；2026-10-21离线条件演算，无已批准起投日',
    )


def compact(result):
    # Keep audit-relevant output; full representative run is saved separately.
    return dict(summary=result['summary'], monthly=result['monthly'],
                capacity_inputs_complete=result['capacity_inputs_complete'],
                capacity_verified=result['capacity_verified'],
                monetary_completeness=result['monetary_completeness'],
                unknowns=result['unknowns'], status=result['status'])


def bridge_check(sim, terminal):
    s = sim['summary']
    assert s['damaged_return_units'] == 0 and s['reusable_returns_pending'] == 0
    identity = s['dispatched_units'] * (M - (1-R)*terminal) - s['ad_spend'] - s['ordinary_storage'] - s['aged_storage']
    assert abs(s['modeled_totalnet'] - Q*terminal - identity) < 1e-8


# Extract only this product's detail, never add the report's total row again.
history = []
for month in ['2025-10-01', '2025-11-01', '2025-12-01', '2026-01-01']:
    relative = f'outputs/桌垫广告优化模型_2026-10-19/opt_month_{month}.json'
    raw = json.loads((ROOT / relative).read_text(encoding='utf-8'))
    data = json.loads(raw['result']['content'][0]['text'])['data']['data']
    row, = [r for r in data if r.get('asin') == 'B0EXAMPLE1' and r.get('ad_id') == '476357122462007']
    history.append(dict(period=raw['params']['report_date'], source=relative,
                        clicks=int(row['clicks']), spend=float(row['spends']),
                        orders=int(row['direct_orders']), units=float(row['direct_units'])))
hist = {k: sum(r[k] for r in history) for k in ['clicks', 'spend', 'orders', 'units']}
hist.update(cpc=hist['spend']/hist['clicks'], order_cvr=hist['orders']/hist['clicks'],
            units_per_order=hist['units']/hist['orders'])
assert hist['clicks'] == 765 and hist['orders'] == 67 and hist['units'] == 81
hist['cvr_sampling_interval_only'] = wilson_interval(successes=67, trials=765, confidence=.95)
hist['status'] = '历史描述值；价格/流量改变、归因窗口未核，非当前可用容量或未来转化保证'

# A generous per-dispatch filter, before holding cost and without organic halo.
thresholds = {}
inventory_ceiling = {}
for label, end in TERMINALS.items():
    unit_room = M - (1-R)*end
    order_room = unit_room * hist['units_per_order']
    thresholds[label] = dict(
        comparison_status='假设该退出方式可行且同单价终值；未扣持有等费的宽松初筛，不是批准CPA',
        exit_net_per_unit=end, upper_ad_cost_per_dispatch_before_holding=unit_room,
        upper_order_cpa_before_holding=order_room,
        cpc_ceiling_at_historical_conversion_before_holding=unit_room*hist['units']/hist['clicks'],
        required_order_cvr_at_historical_cpc=required_order_cvr(
            current_cpc=hist['cpc'], tolerable_order_cpa=order_room),
    )
    inventory_ceiling[label] = dict(
        condition='95库存、M/r沿旧值，退回全可再售；不扣持有/未知费，假设可售完的理论放宽上界',
        full_clearance_attempts=Q/(1-R),
        full_clearance_pre_ad_sales_cash=Q/(1-R)*M,
        immediate_same_exit_net=Q*end,
        absolute_ad_spend_ceiling_before_holding=Q*max(0, M/(1-R)-end),
        approved_budget=None,
    )
full_cash_from_success_and_failed_attempts = (
    Q*(P/1.19-.91-3.03)-Q*R/(1-R)*refund['loss_per_refunded_unit'])
assert abs(full_cash_from_success_and_failed_attempts-Q/(1-R)*M) < 1e-9
assert all(s['required_ad_spend'] > inventory_ceiling['清货10%估值条件']['absolute_ad_spend_ceiling_before_holding']
           for s in legacy['summary'].values())

# Complete the old table with terminal value; retain manual organic share only
# for traceability, never treat this old split as a committed budget recovery.
legacy_completed = []
for name, s in legacy['summary'].items():
    for label, end in TERMINALS.items():
        legacy_completed.append(dict(
            scenario=name, terminal_condition=label,
            original_dispatch=s['dispatched_units'], original_non_ad_assumption=s['non_ad_scenario_units'],
            ad_spend=s['required_ad_spend'], terminal_net=s['ending_stock']*end,
            completed_modeled_net_low=s['net_cash_low']+s['ending_stock']*end,
            completed_modeled_net_high=s['net_cash_high']+s['ending_stock']*end,
            immediate_same_exit=Q*end,
            delta_low=s['net_cash_low']+s['ending_stock']*end-Q*end,
            delta_high=s['net_cash_high']+s['ending_stock']*end-Q*end,
            status='补齐旧表的条件终值；保留旧人工非广告增长，仅用于追溯，非新预测',
        ))

# Same research budgets as v0.3, but no automatic non-ad sales growth.
forward, representative = [], None
for name, old in legacy['summary'].items():
    oldrows = [r for r in legacy['monthly'] if r['scenario'] == name]
    cfg = legacy['parameters']['configs'][name]
    L, ramp = targets['configs'][name]['L'], targets['configs'][name]['days']
    units_desire = [(1/3+(L-1/3)*min((day+.5)/ramp, 1))/30 - 1/90 for day in range(90)]
    cpc, cvr = oldrows[0]['cpc_assumption'], cfg['cvr']
    for age in [271, 330]:
        for label, end in TERMINALS.items():
            c = config(90, age, end)
            c.update(desired_ad_units=units_desire,
                     daily_requested_clicks=[x/cvr for x in units_desire],
                     cpc=cpc, order_cvr=cvr,
                     candidate_total_budget=old['required_ad_spend'],
                     candidate_monthly_budgets=[r['required_ad_spend'] for r in oldrows])
            result = compare_paths(c)
            sim = result['simulations']['ad']
            bridge_check(sim, end)
            forward.append(dict(scenario=name, initial_age_anchor=age, terminal_condition=label,
                                result=compact(sim),
                                ad_delta_vs_immediate_same_exit=sim['summary']['modeled_totalnet']-Q*end,
                                ad_delta_vs_hold_same_exit=sim['summary']['modeled_totalnet']-result['simulations']['hold']['summary']['modeled_totalnet'],
                                economic_headroom=result['ad_spend_headroom']))
            if name == '对标' and age == 271 and label == '弃置条件':
                representative = dict(config=c, comparison=result)

# A paid failure must keep the bill, rather than disappear with zero sales.
fail_cfg = deepcopy(representative['config'])
fail_cfg['order_cvr'] = 0
failure = compare_paths(fail_cfg)
assert failure['simulations']['ad']['summary']['ad_units'] == 0
assert abs(failure['simulations']['ad']['summary']['ad_spend']-141.47) < 1e-8

# Explicit toy caps verify that lack of budget lowers sales, not just the bill.
toy_cfg = deepcopy(representative['config'])
toy_cfg.update(candidate_total_budget=40, candidate_monthly_budgets=[None]*3,
               monthly_click_capacity=[20, 0, 100], click_capacity_status='artificial_constraint_example')
toy = simulate_path(toy_cfg)
assert toy['summary']['ad_spend'] <= 40+1e-9
assert abs(toy['summary']['ad_units']-40/.336*.06) < 1e-8
assert not toy['capacity_verified']

# Conditional break-even CPC by duration and old click-volume levels. Holding
# costs change with sales timing, so compute on the SAME trajectory, not by
# dividing a full-clearance budget by a different number of sales.
frontiers = []
for days in [30, 60, 90]:
    for cap in [79, 214, 375]:  # Observed old monthly levels, not a present ceiling.
        for age in [271, 330]:
            for label, end in TERMINALS.items():
                c = config(days, age, end)
                c.update(cpc=hist['cpc'], order_cvr=hist['order_cvr'], units_per_order=hist['units_per_order'],
                         monthly_click_capacity=[cap]*ceil(days/30), click_capacity_status='historical_level_sensitivity',
                         daily_requested_clicks=cap/30,
                         desired_ad_units=cap/30*hist['order_cvr']*hist['units_per_order'])
                sim = simulate_path(c)
                bridge_check(sim, end)
                s = sim['summary']
                space = s['modeled_totalnet']+s['ad_spend']-Q*end
                cap_cpc = space/s['clicks'] if s['clicks'] else None
                frontiers.append(dict(days=days, historical_click_level_per30=cap, initial_age_anchor=age,
                    terminal_condition=label, clicks=s['clicks'], dispatched_units=s['dispatched_units'],
                    net_kept_units=s['net_kept_units'], ending_stock=s['ending_stock'],
                    modeled_holding_cost=s['ordinary_storage']+s['aged_storage'],
                    same_trajectory_conditional_ad_space=space,
                    max_positive_cpc_before_unknown_costs=max(0,cap_cpc) if cap_cpc is not None else None,
                    signed_break_even_cpc=cap_cpc,
                    status='固定历史流量/转化情景的边界；降CPC能否保量未知，未核额外费，非预计实际CPC',
                    capacity_verified=False))

# No current mature cohort exists. Leave inputs missing; show an evidence update
# can run without fabricating a baseline or calling low TACOS causal uplift.
current = calibrate_ad_evidence(clicks=None, orders=None, spend=None, units=None,
                                attribution_mature=None, confidence=.95)
current_decision = evaluate_entry_decision(calibration=current, tolerable_order_cpa=None,
    spend_to_date=None, spending_boundary=None, attribution_mature=None)
natural = estimate_non_ad_increment(baseline=None, current=None)

# Persistent behavioral checks for the evidence module, including hard stop while
# attribution is pending. These are synthetic inputs, not live ad observations.
evidence_checks = []
for n, expected in [(20, 'insufficient_evidence'), (100, 'review_unfavorable_evidence')]:
    cal = calibrate_ad_evidence(clicks=n, orders=0, spend=n*.1, units=0,
                                attribution_mature=True, confidence=.95)
    dec = evaluate_entry_decision(calibration=cal, tolerable_order_cpa=.1/.06,
        spend_to_date=n*.1, spending_boundary=100, attribution_mature=True)
    assert dec['decision'] == expected
    evidence_checks.append(dict(case=f'{n}点击零单目标CVR6%', decision=dec['decision']))
cal = calibrate_ad_evidence(clicks=20, orders=0, spend=4, units=0,
                            attribution_mature=False, confidence=.95)
dec = evaluate_entry_decision(calibration=cal, tolerable_order_cpa=1,
    spend_to_date=4, spending_boundary=4, attribution_mature=False)
assert dec['decision'] == 'stop_spending_boundary'
evidence_checks.append(dict(case='归因未成熟但花费到界', decision=dec['decision']))
assert current['observed_order_cvr'] is None and natural['incremental_non_ad_units_estimate'] is None
evidence_checks.append(dict(case='缺成熟实绩/自然基线', decision='保持unknown，不编CVR或自然增量'))
free_unknown = calibrate_ad_evidence(clicks=10, orders=1, spend=0, units=1,
                                    attribution_mature=True, confidence=.95)
assert free_unknown['status'] == 'unverified_zero_cost_clicks' and free_unknown['observed_cpc'] is None
free_verified = calibrate_ad_evidence(clicks=10, orders=1, spend=0, units=1,
    attribution_mature=True, confidence=.95, zero_cost_clicks_verified=True)
assert free_verified['observed_cpc'] == 0
evidence_checks.append(dict(case='正点击零花费需核实', decision='未核时不校准为免费CPC；明确核实后才允许0'))

def save(name, value):
    (OUT/name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')

save('输入与证据状态.json', dict(identity=dict(market='DE', sid=5907, asin='B0EXAMPLE1'),
    source_dates=['2026-10-19','2026-10-20'], model_run_date='2026-10-21', historical_months=history,
    historical_aggregate=hist, generous_initial_filters=thresholds,
    relaxed_inventory_spend_ceiling=inventory_ceiling,
    illustrative_start=str(START), real_start=None, approved_budget=None, current_capacity=None,
    current_natural_baseline=None, unmodeled_fee_items=UNMODELED,
    example_config=representative['config'], assumptions=['95件含2调仓假设可用，非当前93可售事实',
    '271/330日年龄以10/19为锚，10/21增2天，非真实逐批分布',
    '期末无损坏且同日回库仅条件；M为最终期望净回收，非90天内结算现金',
    '已计分量无折现；清货10%现价代理非报价/资格', '95%仅区间计算参数，非已授权统计止损标准']))
save('旧表补齐期末处置.json', legacy_completed)
save('约束前推与路径比较.json', dict(cases=forward, representative=representative,
    paid_no_conversion_failure=failure, artificial_budget_capacity_example=toy))
save('期限流量CPC条件边界.json', frontiers)
save('实绩校准与复盘状态.json', dict(current_calibration=current, current_decision=current_decision,
    non_ad_increment=natural, historical_interval=hist['cvr_sampling_interval_only'],
    zero_order_probability_example=zero_order_probability(clicks=20, target_cvr=.06)))
with (OUT/'期限流量CPC条件边界.csv').open('w', encoding='utf-8-sig', newline='') as f:
    writer=csv.DictWriter(f,fieldnames=list(frontiers[0]));writer.writeheader();writer.writerows(frontiers)
checks=self_test()
save('验证结果.json', dict(engine_checks=checks, evidence_checks=evidence_checks,
    economic_bridge_cases=len(frontiers)+len(forward), artificial_cap_passed=True,
    relaxed_inventory_ceiling_independently_reconciled=True,
    paid_zero_conversion_keeps_spend=True, historical_outputs_overwritten=False,
    live_account_queries=False, live_execution=False))

lines = ['# 广告清货决策模型v0.4：实现与桌垫条件验证', '',
    '2026-10-21。DE sid5907 / B0EXAMPLE1。复用10月19—20日证据，未刷新账户，未投放。', '',
    '**已将审查中的计算缺口补成可运行版本：预算/容量/实物约束、同口径期末处置、零转化付费失败、实绩校准和花费边界判断。实际广告响应尚未校准；未知参数继续保留，不输出保证销量/排名或批准预算。**', '',
    '## 一、补齐剩货处置后，旧方案是否优于退出', '',
    '下表仅补齐旧v0.3的终值，仍保留其人工非广告增长。假设即时和期末都能按€1.19/件弃置；95件立即弃置为−€113.05。未核额外费仍未计。', '',
    '|旧情景|三个月发出|广告费需求|含期末弃置的已计净回收|相对立即弃置增量|',
    '|---|---:|---:|---:|---:|']
for name in ['保守','对标','乐观']:
    r=next(x for x in legacy_completed if x['scenario']==name and x['terminal_condition']=='弃置条件')
    lines.append(f"|{name}|{r['original_dispatch']:.2f}|€{r['ad_spend']:.2f}|€{r['completed_modeled_net_low']:.2f}至€{r['completed_modeled_net_high']:.2f}|€{r['delta_low']:.2f}至€{r['delta_high']:.2f}|")
lines += ['', '即使保留旧乐观情景，补齐剩货弃置后也比立即弃置多损失约€15.29—€28.85。这个条件结论无需先证明清货资格；若清货可行且估值接近旧假设，替代方案更好。具体资格、费用及库存仍须核实，不能直接执行弃置。', '',
    '## 二、不预记自然增长，同预算前推会发生什么', '',
    '广告/不开广告共用旧90天总销1件的代理基线，**它仍不是已核自然基线**。保留旧三档候选金额与CPC/CVR，每单1件显式假设；点击容量未知，因此表内是预算/目标条件上界，不是新市场销量预测。期末采用同一弃置条件。', '',
    '|情景|前推发出件数|净保留件数|期末库存|实际模拟广告费|含期末处置的已计净回收|',
    '|---|---:|---:|---:|---:|---:|']
for name in ['保守','对标','乐观']:
    rows=[x for x in forward if x['scenario']==name and x['terminal_condition']=='弃置条件']
    s=rows[0]['result']['summary']; vals=[x['result']['summary']['modeled_totalnet'] for x in rows]
    lines.append(f"|{name}|{s['dispatched_units']:.2f}|{s['net_kept_units']:.2f}|{s['ending_stock']:.2f}|€{s['ad_spend']:.2f}|€{min(vals):.2f}至€{max(vals):.2f}|")
lines += ['', '对标从旧36.33件降至26.26件，原因是原11.07件非广告假设仅保留旧基线1件，不再用增长残差补足销量。若转化为0仍可能花掉€141.47，程序已明确保留该失败账单。未改善分支不等于广告费0。', '',
    '## 三、先求值得做所需的条件', '',
    f"还可以先做整批物理上限筛选：旧95件即使全部卖完，按退款可再售模型最多约{Q/(1-R):.2f}次发出，广告前最终回收约€{Q/(1-R)*M:.2f}。不扣任何未来持有费时，相对弃置的整批广告上限约€{inventory_ceiling['弃置条件']['absolute_ad_spend_ceiling_before_holding']:.2f}；若10%估值清货条件成立，则约€{inventory_ceiling['清货10%估值条件']['absolute_ad_spend_ceiling_before_holding']:.2f}。后者低于旧三档全部需求金额，即便全部库存都成交，也无法挽回已经花出的那些广告费。该上限不依赖销量如何分广告/自然，但依赖旧M/r、库存和退出条件，且不是建议花满的预算。", '',
    '主力历史4个月为97/214/375/79次点击；合计765点击、€241.29、直接67单/81件。订单CVR8.758%、每单1.209件、实际CPC€0.3154。旧价格/季节与当前不同，只作历史描述。', '',
    '|比较条件|未扣持有费的每发出件宽松广告空间|沿历史转化/件单比的宽松CPC参照|',
    '|---|---:|---:|']
for label,t in thresholds.items():
    lines.append(f"|{label}|€{t['upper_ad_cost_per_dispatch_before_holding']:.3f}|€{t['cpc_ceiling_at_historical_conversion_before_holding']:.3f}|")
lines += ['', '计入持有费后门槛更严。下面固定历史转化/件单比，只改变获得的点击规模、期限及库龄情景，计算同轨迹CPC打平边界。降价竞价后能否保持这些点击量未知。清货10%仅为现价代理估值，不是报价。', '',
    '|条件示例|净保留件数|含已计持有费的CPC打平上限|',
    '|---|---:|---:|']
for term,days,cap in [('弃置条件',30,79),('弃置条件',30,214),('弃置条件',30,375),('清货10%估值条件',30,375)]:
    rs=[x for x in frontiers if x['terminal_condition']==term and x['days']==days and x['historical_click_level_per30']==cap]
    lo,hi=min(x['max_positive_cpc_before_unknown_costs'] for x in rs),max(x['max_positive_cpc_before_unknown_costs'] for x in rs)
    value=f'€{lo:.3f}—€{hi:.3f}' if hi>0 else '该轨迹即使广告费0也无正空间'
    lines.append(f"|{term}，{days}天、{cap}点击|{rs[0]['net_kept_units']:.2f}|{value}|")
lines += ['', '30/60/90天共36种条件边界在CSV/JSON；这能用来筛哪些入口值得补证或测试，不能把旧月点击数当当前容量，更不能将打平上限直接下成bid。未核额外费会改变边界。', '',
    '## 四、如何从实测更新', '',
    '逐入口输入匹配本品的成熟点击、花费、订单和件数，更新CPC、订单CVR及区间、每单件数；用经济目标CVR评估证据。花费到界先停释放，即使归因待回补。20点击零单、目标CVR6%的例子仍是证据不足；100点击零单为不利证据复查，统计停投另依预选规则，不自动授权。', '',
    '自然增量缺匹配基线/成熟数据/可辩护对照设计时保持not_identified。收录/自然位继续记录观察和目标，不生成确定增长函数。当前新实绩、容量和批准额度均未知，完整净回收及刚性额度保持null。', '',
    '## 五、验证、限制和下一步', '',
    f"已保存：引擎{checks['passed']}项行为自检、证据模块{len(evidence_checks)}组接入检查、{len(frontiers)+len(forward)}条独立经济恒等式核验，虚拟€40和容量限制生效，零转化仍计费。未覆盖旧输出。可重复运行work/run_clearance_v04_20261021.py。", '',
    '库存沿用95（含2调仓假设可用），真实可售93与库龄源132仍冲突。年龄271/330以10/19为锚，示例10/21起推进；费率及2027沿用旧条件，费用税/利用率附加未核。退款同日回库且无损坏只用于本次演算，引擎已支持延迟/损坏及在途终值；M是最终期望回收，非期内结算现金。所有金额无折现。', '',
    '下一步由Codex优先核可行退出资格/报价、库存库龄，并围绕历史主力入口检查低CPC能否取得相关点击；如准备实际测试，再填具体花费容忍、实体配置、归因成熟和复查条件并取得相应授权。当前条件不支持按旧方案规模投放；商品仍未结案，未改变售价或广告。', '',
    '算法：01_目标与规则/三个月广告清货决策与校准算法_v0.4.md。输入与状态、旧表补终值、约束前推/失败账单、36种期限流量边界、校准状态及验证结果均在本目录；旧v0.3和PPT作为原条件快照保留。']
(OUT/'模型实现与条件验证报告.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print(json.dumps(dict(engine_checks=checks['passed'], forward_cases=len(forward), frontier_cases=len(frontiers),
    thresholds=thresholds, base_forward_summary=representative['comparison']['simulations']['ad']['summary'],
    legacy_optimistic_completed=[x for x in legacy_completed if x['scenario']=='乐观']),ensure_ascii=False,indent=2))
