"""Conditional three-month target, required advertising, inventory and cash model."""
from pathlib import Path
from datetime import date,timedelta
from calendar import monthrange
import json,csv,math
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/三个月广告综合预测_2026-10-20';OUT.mkdir(exist_ok=True)
sales=json.loads((ROOT/'outputs/竞品组三个月预测_2026-10-20/三个月计算与竞品分层.json').read_text(encoding='utf-8'))
bids=json.loads((ROOT/'outputs/建议竞价实查_2026-10-20/SP建议竞价标准化.json').read_text(encoding='utf-8'))
refund=json.loads((ROOT/'outputs/桌垫广告成本取数_2026-10-19/退货损失估算.json').read_text(encoding='utf-8'))
P=6.05;M=refund['expected_pre_ad_recovery'];R=refund['refund_ratio_proxy'];V=.0017;Q0=95.
START=date(2026,10,21);AGE_ANCHOR=date(2026,10,19)
mix={'tastenmeister mauspad deutsch':.4,'excel schreibtischunterlage deutsch':.3,
     'schreibtischunterlage excel deutsch':.2,'schreibtisch unterlage':.1}
bid_by_word={r['keyword']:r for r in bids['rows'] if r['strategy']=='仅降低/固定' and r['match']=='精准'}
assert abs(sum(mix.values())-1)<1e-12
weighted_bid=sum(w*bid_by_word[k]['suggested_bid'] for k,w in mix.items())
assert abs(weighted_bid-.448)<1e-12
WORDS=['excel schreibtischunterlage deutsch','exel spickzettel schreibtischunterlage','tastenmeister mauspad deutsch',
 'schreibtischunterlage excel deutsch','excel mauspad deutsch','exel mauspad deutsch','tastatur unterlage',
 'schreibtisch unterlage','schreibtisch unterlegmatte','schreibtischunterlage','mauspad xxl']
CONFIG={
 '保守':dict(ad_fraction=[.9,.9,.9],cvr=.03,cpc_factor=1.,visible_word_goals=[3,4,5],
   core_rank_goals=['30—100','20—80','15—60'],mid_rank_goals=['未定','未定','未定'],big_rank_goals=['未定']*3),
 '对标':dict(ad_fraction=[.9,.75,.6],cvr=.06,cpc_factor=.75,visible_word_goals=[5,7,9],
   core_rank_goals=['20—80','10—40','5—30'],mid_rank_goals=['未定','50—100','30—80'],big_rank_goals=['未定']*3),
 '乐观':dict(ad_fraction=[.85,.6,.4],cvr=67/765,cpc_factor=.5,visible_word_goals=[7,9,11],
   core_rank_goals=['10—40','5—20','3—15'],mid_rank_goals=['50—100','30—80','20—60'],big_rank_goals=['未定','未定','60—150'])}

def ratio_or_none(numerator,denominator):
    """An undefined rate is missing, not zero (e.g. no sales or no ad sales)."""
    return numerator/denominator if denominator else None

def validate_inputs():
    if not all(math.isfinite(x) for x in (P,M,R,V,Q0,weighted_bid)):
        raise ValueError('价格、现金回收、退款率、体积、库存和建议价必须为有限数值')
    if P<=0 or V<=0 or Q0<0 or not 0<=R<1 or weighted_bid<0:
        raise ValueError('需价格/体积>0、库存>=0、0<=退款率<1、建议价>=0')
    b=sales['parameters']['baseline_total_units_per30']
    if not math.isfinite(b) or b<0:
        raise ValueError('销量基线必须为非负有限数值')
    for name,cfg in CONFIG.items():
        target=sales['configs'][name]
        if not math.isfinite(target['L']) or target['L']<0 or not math.isfinite(target['days']) or target['days']<=0:
            raise ValueError(f'{name}需目标销量>=0、达标天数>0')
        fractions=cfg['ad_fraction']
        if len(fractions)!=3 or any(not math.isfinite(a) or not 0<=a<=1 for a in fractions):
            raise ValueError(f'{name}需三个0至1之间的广告份额')
        if not math.isfinite(cfg['cvr']) or not 0<=cfg['cvr']<=1 or (any(fractions) and cfg['cvr']==0):
            raise ValueError(f'{name}有广告需求时订单CVR须>0且<=1，不能反推零转化的有限点击')
        if not math.isfinite(cfg['cpc_factor']) or cfg['cpc_factor']<0:
            raise ValueError(f'{name}CPC折算须为非负有限数值')

validate_inputs()

def age_fee(age):
    # Legacy saved rate assumptions; boundaries and future fees not freshly verified.
    if age<241:return 0.
    if age<=270:return V*47.99
    if age<=300:return V*125.16
    if age<=330:return V*129.92
    if age<=365:return V*135.98
    if age<=455:return max(V*227.63,.20)
    return max(V*261.97,.25)

monthly=[];summaries={};age_nodes=[]
for name,cfg in CONFIG.items():
    stock=Q0;L=sales['configs'][name]['L'];T=sales['configs'][name]['days'];b=sales['parameters']['baseline_total_units_per30']
    cpc=weighted_bid*cfg['cpc_factor'];rs=[]
    for mi in range(3):
        row=dict(scenario=name,month=mi+1,period=f'D{mi*30+1}—D{(mi+1)*30}',
          illustrative_start=str(START+timedelta(days=mi*30)),illustrative_end=str(START+timedelta(days=(mi+1)*30-1)),
          visible_word_count_goal=cfg['visible_word_goals'][mi],visible_word_goal_list=WORDS[:cfg['visible_word_goals'][mi]],
          core_natural_rank_goal=cfg['core_rank_goals'][mi],mid_natural_rank_goal=cfg['mid_rank_goals'][mi],
          big_natural_rank_goal=cfg['big_rank_goals'][mi],rank_status='人工期末目标，不是预测或完整收录数',
          ad_fraction_assumption=cfg['ad_fraction'][mi],order_cvr_assumption=cfg['cvr'],units_per_order_assumption=1.,
          cpc_assumption=cpc,suggested_bid_weighted_reference=weighted_bid,click_capacity=None,approved_budget=None,
          starting_stock=stock,dispatched_units=0.,ad_units=0.,non_ad_scenario_units=0.,required_clicks=0.,required_ad_spend=0.,
          net_sold_units=0.,ordinary_storage=0.,aged_storage_low=0.,aged_storage_high=0.)
        for di in range(30):
            day=mi*30+di;when=START+timedelta(days=day)
            q=(b+(L-b)*min((day+.5)/T,1.))/30
            dispatch=min(q,stock/(1-R));end_stock=stock-dispatch*(1-R)
            ad=dispatch*cfg['ad_fraction'][mi];other=dispatch-ad
            clicks=ad/cfg['cvr'] if ad else 0.;spend=clicks*cpc
            normal_rate=52.2 if when.month>=10 else 27.54
            row['ordinary_storage']+=(stock+end_stock)/2*V*normal_rate/monthrange(when.year,when.month)[1]
            if when.day==15:
                low_age=271+(when-AGE_ANCHOR).days;high_age=330+(when-AGE_ANCHOR).days
                low=stock*age_fee(low_age);high=stock*age_fee(high_age)
                row['aged_storage_low']+=low;row['aged_storage_high']+=high
                age_nodes.append(dict(scenario=name,date=str(when),opening_stock=stock,
                    low_age=low_age,high_age=high_age,fee_low=low,fee_high=high))
            row['dispatched_units']+=dispatch;row['ad_units']+=ad;row['non_ad_scenario_units']+=other
            row['required_clicks']+=clicks;row['required_ad_spend']+=spend;row['net_sold_units']+=dispatch*(1-R)
            stock=end_stock
        S=row['dispatched_units'];A=row['ad_units'];B=row['required_ad_spend']
        row.update(ending_stock=stock,gross_sales=S*P,after_refund_sales=S*(1-R)*P,
            pre_ad_sales_cash=S*M,ad_sales=A*P,acos=ratio_or_none(B,A*P),tacos=ratio_or_none(B,S*P),
            modeled_selling_cost=S*(P-M),net_cash_low=S*M-B-row['ordinary_storage']-row['aged_storage_high'],
            net_cash_high=S*M-B-row['ordinary_storage']-row['aged_storage_low'],
            all_ad_required_spend=S/cfg['cvr']*cpc if cfg['cvr'] else None,ad_cpa=ratio_or_none(B,A))
        row['total_modeled_future_cost_low']=row['modeled_selling_cost']+B+row['ordinary_storage']+row['aged_storage_low']
        row['total_modeled_future_cost_high']=row['modeled_selling_cost']+B+row['ordinary_storage']+row['aged_storage_high']
        rs.append(row);monthly.append(row)
    summed=['dispatched_units','ad_units','non_ad_scenario_units','required_clicks','required_ad_spend','net_sold_units',
      'gross_sales','after_refund_sales','pre_ad_sales_cash','ordinary_storage','aged_storage_low','aged_storage_high',
      'net_cash_low','net_cash_high','all_ad_required_spend','total_modeled_future_cost_low','total_modeled_future_cost_high']
    summary={k:sum(r[k] for r in rs) if all(r[k] is not None for r in rs) else None for k in summed};summary['ending_stock']=stock
    summary['acos']=ratio_or_none(summary['required_ad_spend'],summary['ad_units']*P)
    summary['tacos']=ratio_or_none(summary['required_ad_spend'],summary['gross_sales']);summaries[name]=summary
    assert abs(Q0-stock-summary['net_sold_units'])<1e-9
    # The historical result is a regression reference only for the same stock/return inputs.
    if Q0==sales['parameters']['initial_stock'] and R==sales['parameters']['refund_rate']:
        assert abs(summary['dispatched_units']-sales['summary'][name]['dispatched_units'])<1e-8
    assert summary['net_sold_units']<=Q0+1e-9
for r in monthly:
    assert abs(r['dispatched_units']-r['ad_units']-r['non_ad_scenario_units'])<1e-10
    assert abs(r['required_ad_spend']-r['required_clicks']*r['cpc_assumption'])<1e-9
    assert abs(r['gross_sales']-r['total_modeled_future_cost_low']-r['net_cash_high'])<1e-9
    assert abs(r['gross_sales']-r['total_modeled_future_cost_high']-r['net_cash_low'])<1e-9
    assert r['ending_stock']>=0 and r['net_cash_low']<=r['net_cash_high']
result=dict(status='conditional_90day_targets_and_required_spend_not_approved_or_validated',market='DE',asin='B0EXAMPLE1',
    parameters=dict(price=P,expected_pre_ad_cash_per_dispatch=M,refund_rate=R,volume=V,initial_stock=Q0,
      illustrative_start=str(START),age_anchor=str(AGE_ANCHOR),initial_age_scenarios=[271,330],
      click_mix_assumptions=mix,weighted_suggested_bid=weighted_bid,configs=CONFIG,units_per_order=1),
    sources=dict(sales='outputs/竞品组三个月预测_2026-10-20/三个月计算与竞品分层.json',
      bids='outputs/建议竞价实查_2026-10-20/SP建议竞价标准化.json',
      refunds='outputs/桌垫广告成本取数_2026-10-19/退货损失估算.json',
      storage='outputs/桌垫广告成本取数_2026-10-19/库龄推进广告预测.md',
      keywords='outputs/G3购买机会实测_2026-10-20/我方流量词与真实商品卡定位.md'),
    monthly=monthly,summary=summaries,fee_nodes=age_nodes,
    unknowns=['真实广告点击容量、实际CPC/CVR及广告份额','广告促进自然成交/收录/位置的增长函数',
      '实际逐批库龄与当前库存、2027费率及利用率/其他费用税','批准测试总额度、实际开始日、期末剩货处置净回收'],
    assumptions=['CPC=建议价加权参考×1/.75/.5，均不是当前实际CPC',
      '广告比例为人工目标拆分；非广告情景不是已验证自然增量',
      '自然位/可见词数为期末目标，不参与总销量公式；广告位置未知',
      '旧库存95及271/330年龄为独立场景，不称精确实时；2027暂沿用旧费率',
      '含税售价分母示例ACOS与源账户口径分开；未再次扣VAT/配送/退款',
      '研究花费需求不是批准预算，没有实际容量则不承诺能买到点击'])
(OUT/'参数与月度结果.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
with (OUT/'三个月广告费用销量收益.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(monthly[0]));w.writeheader()
    for r in monthly:w.writerow({k:(' | '.join(v) if isinstance(v,list) else v) for k,v in r.items()})
lines=['# 德国桌垫三个月广告综合预测','',
 '2026-10-20。DE B0EXAMPLE1。总销量沿竞品组13/18/34目标及90/60/30天人工爬坡，三个月20/36.33/85.17件。该表将目标销量反推为广告点击和花费需求，不是可达性已经证明的市场预测，也不授权连续90天投放。收录和自然位置只能列人工目标。','',
 '## 对标情景逐月','',
 '|窗口|可见词数目标|核心功能词自然位目标|广告/非广告情景件数|总件数|所需广告费|含税销售额|已计项目净回收|期末库存|',
 '|---|---:|---|---:|---:|---:|---:|---:|---:|']
for r in monthly:
    if r['scenario']=='对标':lines.append(f"|{r['period']}|{r['visible_word_count_goal']}|{r['core_natural_rank_goal']}|{r['ad_units']:.2f}/{r['non_ad_scenario_units']:.2f}|{r['dispatched_units']:.2f}|€{r['required_ad_spend']:.2f}|€{r['gross_sales']:.2f}|€{r['net_cash_low']:.2f}至{r['net_cash_high']:.2f}|{r['ending_stock']:.2f}|")
lines += ['', '可见词数不是完整收录数；排名是期末目标，不是计算得出的排名预测。无法保证达到目标，M1自然位目标含保留旧词而非全为新增。没有广告第几名保证。','',
 '## 三档累计','',
 '|情景|总件数|广告/非广告情景|点击需求|广告费需求|销售额|普通仓储|超龄费|已计项目净回收|期末库存|',
 '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
for n,s in summaries.items():
    lines.append(f"|{n}|{s['dispatched_units']:.2f}|{s['ad_units']:.2f}/{s['non_ad_scenario_units']:.2f}|{s['required_clicks']:.1f}|€{s['required_ad_spend']:.2f}|€{s['gross_sales']:.2f}|€{s['ordinary_storage']:.2f}|€{s['aged_storage_low']:.2f}—{s['aged_storage_high']:.2f}|€{s['net_cash_low']:.2f}至{s['net_cash_high']:.2f}|{s['ending_stock']:.2f}|")
lines += ['', '净回收为已计项目现金结果，不是完整会计利润或与立即弃置的增量比较；未计期末剩货处置回收及未核费用。负值含不开广告也可能产生的持有费，不能全部归因广告。','',
 '## 广告费如何得到','',
 '点击份额假设：tastenmeister mauspad deutsch40%、excel schreibtischunterlage deutsch30%、schreibtischunterlage excel deutsch20%、schreibtisch unterlage10%。用本次SP仅降低/固定精准建议价0.20/0.60/0.66/0.56加权得€0.448。权重是人工计划，不保证低价词有40%点击容量；历史主力exel spickzettel词尚无本次建议价，不混用其他词替代它。','',
 '|情景|预计实际CPC假设|订单CVR假设|每单件数|广告占总销量比例M1/M2/M3|','|---|---:|---:|---:|---|']
for n,c in CONFIG.items():lines.append(f"|{n}|€{weighted_bid*c['cpc_factor']:.3f}|{c['cvr']:.2%}|1|{'/'.join(f'{v:.0%}' for v in c['ad_fraction'])}|")
lines += ['',
 'CPC为建议价×100%/75%/50%的敏感性，不是建议价已经变为实际CPC；CVR3%/6%为人工值，67/765=8.758%只是历史有效入口参照，不保证未来。原每单81/67件未直接沿用，模型本轮统一每单1件。','',
 '`广告件数=总销量×广告比例；所需点击=广告件数/(订单CVR×每单件数)；广告费需求=所需点击×实际CPC假设`。没有对渠道重复使用旧δ扣减；总量已经包括广告，不再额外加广告。非广告情景量并不是广告造成的自然增量。','',
 '如果没有任何非广告成交、目标完全靠广告，三档同目标广告费需求分别为：'+ '；'.join(f"{n}€{s['all_ad_required_spend']:.2f}" if s['all_ad_required_spend'] is not None else f"{n}不可计算（CVR为0）" for n,s in summaries.items())+'。这也不是批准额度。取得批准额度/点击容量后按min函数限制可执行点击；不足则下调销量，不把非广告残差自动补足。','',
 '## 词集合与自然排名目标','',
 '已有历史观察3词：excel schreibtischunterlage deutsch自然31（昨日11:17）；exel spickzettel schreibtischunterlage49（10/17）；tastenmeister mauspad deutsch80（10/06）。其中第三词曾实际搜索第3页第4卡，不能用固定每页数换算统一名次。仅旧快照，不称本轮刷新。','',
 '候选顺序：'+' → '.join(WORDS)+'。各月目标按顺序取前N；扩展目标不是已收录。','',
 '|情景/月|可见词目标|核心功能词自然位目标|中词自然位目标|大词自然位目标|','|---|---:|---|---|---|']
for r in monthly:lines.append(f"|{r['scenario']}M{r['month']}|{r['visible_word_count_goal']}|{r['core_natural_rank_goal']}|{r['mid_natural_rank_goal']}|{r['big_natural_rank_goal']}|")
lines += ['',
 '功能词/历史长尾为WORDS前6，中词第7—9，大词第10—11。区间是目标池，不能理解为每个词都落在区间，也未用它反推销量。收录、实际曝光、点击、成交需分别复查。不得根据达成日期自动开中大词或增加预算。','',
 '## 收入与持有费用','',
 f'价格€6.05、退款率{R:.4%}、广告前每次发出净回收M=€{M:.6f}，来自既有配对退款和销售费用模型；M已含VAT、佣金、预计配送与退款净损失，不能重复扣。销售现金回收=S×M，净回收=S×M−广告−普通仓储−超龄费。完整销售费用代理和总费用见CSV。','',
 '示例费用日历从2026-10-21开始，只为映射收费节点，非实际起投日；D1—90止2027-01-18。库存沿用历史95、体积0.0017m³，95件全271或330日是独立年龄场景，锚点2026-10-19；真实库龄合计132差异未解决。月15日按当日开盘库存计超龄；普通仓储按日平均库存及自然月天数。退款可再售且同日回库是简化，损坏/延迟未建模。','',
 '费率沿用旧演算：10—12月52.20/m³/月，2027年1月暂沿用27.54；超龄241—270:47.99、271—300:125.16、301—330:129.92、331—365:135.98、366—455:max(227.63/m³,0.20/件)、456以上:max(261.97/m³,0.25/件)。边界和2027费率未本轮重新核验，利用率附加/费用税等未知未计，不称精确账单或完整成本。','',
 '## 使用与停止','',
 '广告费用是为完成假设目标所需的钱，不是最优预算，更不是已批准花费。按现价与旧净回收，三档均未显示已计项目现金转正；不能据未验证自然增长放宽原清货经济边界。没有实际点击容量，仍不能承诺这些目标成交。','',
 '首次测试仍需具体额度、实际配置、成熟归因及修复规格冲突；未取得授权不得上线。若花费到界、转化不支持或轨迹未达，减少并行入口、下调目标或转路，不默认持续投三个月。无改善时原90天仅1件也可能继续；目标表不是保底。','',
 '校验已执行：三档总销量与v0.2一致；广告+非广告=总量；点击×CPC=广告费；库存守恒；销售额−已计未来总成本=净回收；ACOS仅广告销售分母，TACOS总销售分母。人工参数仍待实测，不因机械校验通过宣称预测准确。','',
 '算法：01_目标与规则/三个月广告收录排名费用收益联算算法_v0.3.md。来源与全部参数见参数与月度结果.json，逐月CSV同目录；没有线上投放。']
(OUT/'三个月广告综合预测报告.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print(json.dumps(dict(weighted_bid=weighted_bid,summary=summaries,base=[{k:r[k] for k in ['month','visible_word_count_goal','dispatched_units','required_ad_spend','gross_sales','net_cash_low','net_cash_high']} for r in monthly if r['scenario']=='对标']),ensure_ascii=False,indent=2))

