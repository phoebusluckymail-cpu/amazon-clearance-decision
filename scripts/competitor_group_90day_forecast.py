"""17 candidate queries; two close-condition sales anchors; conditional 90-day ramp."""
from pathlib import Path
import json,re,csv,statistics
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/竞品组三个月预测_2026-10-20'
requested=['B0EXAMPLE2','B0EXAMPLE3','B0EXAMPLE4','B0EXAMPLE5','B0EXAMPLE6','B0EXAMPLE7','B0EXAMPLE8','B0EXAMPLE9','B0EXAMPLE10','B0EXAMPLE11','B0EXAMPLE12','B0EXAMPLE13','B0EXAMPLE14','B0EXAMPLE15','B0EXAMPLE16','B0EXAMPLE17','B0EXAMPLE18']
def num(x):
    x=x.splitlines()[0].replace(',','').replace('€','').strip()
    return float(x) if re.fullmatch(r'\d+(\.\d+)?',x) else None
records={}
for fn in ['11款竞品最近30天原始行.json','补查6款竞品原始行.json']:
    for raw in json.loads((OUT/fn).read_text(encoding='utf-8'))['rows']:
        c=raw['cells'];m=re.search(r'ASIN:\s*([A-Z0-9]{10})\b',c[3]);asin=m[1]
        parent=re.search(r'父ASIN\s*:\s*([A-Z0-9]{10})',c[3])[1]
        variants=num(c[9]);sales=num(c[6])
        group='背景：多变体父体，不纳入单品销量分布' if variants!=1 else '扩展对照：规格/价格/评价差异'
        if sales is None:group='待核：销量缺失，不当0'
        if asin in ['B0EXAMPLE6','B0EXAMPLE13']:group='近条件：德语80×30、低评价、单变体'
        if asin=='B0EXAMPLE11':group='扩展：同尺寸低评价，但€4.99低价'
        records[asin]=dict(asin=asin,parent_asin=parent,title=c[3].split('\nASIN:')[0],brand=c[3].split('品牌:')[-1].strip(),
            monthly_sales=sales,variants=variants,price=num(c[10]),ratings=num(c[11]),stars=num(c[12]),
            child_sales_raw=c[8],listing_date_raw=c[14],sales_raw=c[6],group=group,source_file=fn)
candidates=[records[a] for a in requested]
near=[records[a] for a in ['B0EXAMPLE6','B0EXAMPLE13']]
assert len({r['parent_asin'] for r in near})==2 and all(r['variants']==1 for r in near)
assert [r['monthly_sales'] for r in near]==[13,34]
refund=json.loads((ROOT/'outputs/桌垫广告成本取数_2026-10-19/退货损失估算.json').read_text(encoding='utf-8'))
rr=refund['refund_ratio_proxy'];stock0=95.;price=6.05;b=1/3
# Goals from measured anchors; time-to-target is deliberately manual, not fit.
configs={'保守':dict(L=13.,days=90,anchor='Huucozn最近30天13'),
         '对标':dict(L=18.,days=60,anchor='两近条件竞品2026-09完整月13和23的均值18'),
         '乐观':dict(L=34.,days=30,anchor='YUFFQOPC最近30天34')}
allrows=[];summaries={}
for name,cfg in configs.items():
    stock=stock0;rows=[]
    for month in range(3):
        q=0.
        for day in range(month*30,(month+1)*30):
            # midpoint integration is exact for the piecewise linear curve here.
            progress=min((day+.5)/cfg['days'],1.)
            rate=b+(cfg['L']-b)*progress
            dispatch=min(rate/30,stock/(1-rr))
            q+=dispatch;stock-=dispatch*(1-rr)
        row=dict(scenario=name,month=month+1,period=f'D{month*30+1}—D{(month+1)*30}',
            dispatched_units=q,net_sold_units=q*(1-rr),gross_sales=q*price,ending_stock=stock,
            target_monthly_rate=cfg['L'],target_reached_day_assumption=cfg['days'],
            ad_units=None,non_ad_units=None,ad_spend=None)
        rows.append(row);allrows.append(row)
    summaries[name]=dict(dispatched_units=sum(r['dispatched_units'] for r in rows),
        net_sold_units=sum(r['net_sold_units'] for r in rows),gross_sales=sum(r['gross_sales'] for r in rows),
        ending_stock=stock,target_monthly_rate=cfg['L'],ramp_days_assumption=cfg['days'])
    assert abs(stock0-stock-summaries[name]['net_sold_units'])<1e-9
    assert summaries[name]['net_sold_units']<=stock0+1e-9
result=dict(status='two_anchor_conditional_90day_forecast_not_fitted_market_prediction',market='DE',own_asin='B0EXAMPLE1',
    collected_date='2026-10-20',candidate_count=17,raw_expanded_rows=48,unique_expanded_asins=len(records),
    near_condition_sample_count=2,independent_parent_count=2,
    recent_near_condition_sales=[13,34],recent_descriptive_midpoint=23.5,
    completed_month_reference={'period':'2026-09','B0EXAMPLE6':13,'B0EXAMPLE13':23,'midpoint':18},
    configs=configs,parameters=dict(initial_stock=stock0,stock_status='历史93可售+2调仓假设可用，未实时刷新',
        baseline_total_units_per30=b,baseline_source='此前近90天总销量1件；非已核自然基线',
        price=price,price_status='此前€6.05快照，非本轮刷新',refund_rate=rr,
        return_status='此前配对样本15/194，退货可再售简化',forecast_window_days=90,
        no_effect_total_units_90=1.,seasonality_factor=1.,seasonality_status='未拟合，设1仅条件假设'),
    monthly=allrows,summary=summaries,candidates=candidates,
    limitations=['近条件只有2款；三档不是分位数/市场均值/置信区间',
        '90/60/30天为人工达标速度，不是竞品广告起投后的市场平均周期',
        '竞品价格高于我方不自动证明我方能卖同样多，旧规格冲突仍需投放前修复',
        '两近条件竞品历史波动，缺失N/A和低于5不作0；2026-10未完结不当完整月',
        '总销量包含广告，不再加广告量；缺预算/点击/CVR支持，不输出伪精确广告占比和费用',
        '预测只按D1-D90，起投日期未知；失败分支仍可能仅1件/90天或更差',
        '13—34是样本目标水平，预测达成取决于需求、购买机会、流量和经营花费边界'])
(OUT/'三个月计算与竞品分层.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
with (OUT/'三个月销量预测.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(allrows[0]));w.writeheader();w.writerows(allrows)
with (OUT/'17款竞品分层.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(candidates[0]));w.writeheader();w.writerows(candidates)
lines=['# 德国桌垫：竞品组三个月销量预测','',
 '2026-10-20。对象B0EXAMPLE19。已改用竞品组，预测仅三个30天窗口D1—D90，不再六个月；尚无已批准投放日。实际查询17款既有候选，返回48条展开行（查询间/父子重复不当独立样本）。当前仅2款近条件且有可用单品销量，报告为条件预测，不称市场平均或已验证的广告效果。','',
 '## 样本与分层','',
 '|品牌/子ASIN|近30天销量工具值|变体数|价格|星级/评价数|用途|','|---|---:|---:|---:|---|---|']
for r in candidates:
    sales='缺失' if r['monthly_sales'] is None else f"{r['monthly_sales']:g}"
    lines.append(f"|{r['brand']} {r['asin']}|{sales}|{r['variants']:g}|€{r['price']:.2f}|{r['stars']:g}/{r['ratings']:g}|{r['group']}|")
lines += ['',
 '近条件组：Huucozn13件（€7.99、4.5/16）与YUFFQOPC34件（€7.49、4.3/6），均德语80×30、单变体。我方旧快照€6.05、4.5/8，价格评价不完全相同，不据此预设转化优势。Omtofo158件虽同尺寸低评价，但€4.99明显低价，保留扩展机会；FASBET291件是90×40且204评价，不进入近条件组。多变体父体不均分。','',
 '## 历史交叉检查','',
 '|商品|2026-07|2026-08|2026-09完整月|最近30天|','|---|---:|---:|---:|---:|',
 '|Huucozn|23|10|13|13|','|YUFFQOPC|24|<5|23|34|','',
 'YUFFQOPC历史表2026-01为<5、02为45、03为17、04/05为N/A、06为24；10月31是未完结月份。Huucozn历史2025-11为11、12为67，价格与季节不同；不能据首两月变化推出我方30天起量规律。缺失及<5不置零，不将当前价格套给旧月份。两款已实际打开历史销量面板并保存原文；没有广告起投日期/预算历史，不能拟合广告起效周期。','',
 '## 计算方法','',
 '全入口总销量目标L：保守13、对标18（两款最近完整9月13/23的均值）、乐观34（YUFFQOPC最近30天）。只有两款，均值仅这两款的描述值，不是市场平均。未采用最近30天两款均值23.5作为基准，以避免把近期上升直接整月外推。','',
 '我方初始总销量速率b暂沿用旧90天1件，折每30天1/3件。情景速率q(t)=b+(L−b)×min(t/T,1)，按日积分；T分别90、60、30天，是明确人工假设，不是已测竞品周期。三个月不默认每月都卖到L，也不把广告成交另加一次。未带来改善分支约1件/90天，仅旧基线参照，不是销量下限。','',
 '## 三个月逐月与累计','',
 '|情景|第1月|第2月|第3月|90天发出合计|退货后净售|期末库存|含税销售额|','|---|---:|---:|---:|---:|---:|---:|---:|']
for name,s in summaries.items():
    rs=[r for r in allrows if r['scenario']==name]
    lines.append(f"|{name}|{rs[0]['dispatched_units']:.2f}|{rs[1]['dispatched_units']:.2f}|{rs[2]['dispatched_units']:.2f}|{s['dispatched_units']:.2f}|{s['net_sold_units']:.2f}|{s['ending_stock']:.2f}|€{s['gross_sales']:.2f}|")
lines += ['',
 '数量为期望值，底层不四舍五入抹零。历史库存93可售+2调仓合计95假设可用于三个月，未实时刷新；退款率旧样本15/194≈7.732%，假设退回可再售，回库延迟/损坏未估，退货净售及余货仅辅助条件值。价格沿用€6.05，销售额不等于收入或利润。所有情景仍有剩货，不能称三个月售罄。','',
 '## 投放与决策限制','',
 '这三档要求能取得相应流量与转化，尚未用预算/CPC/CVR证明可达；广告销量占比、费用和自然增量仍未知。总销量已含广告，不能将它再加进来。首次测试仍绑定原经济边界，原价格下经济性未通过不因换模型自动解除；未获广告上线或预算授权。','',
 '按实际成熟数据复查轨迹和花费，未达到计划就下调目标或转其他清货方式，不自动续六个月。规格冲突在投放准备前仍需核实；本轮未修改Listing。尚未结案库存负责人Codex继续分析/运营待执行授权，复查条件为完整广告准备与批准花费或新实绩；剩货见表。','',
 '来源：[查竞品](https://www.sellersprite.com/v3/competitor-lookup)。原始证据：11款竞品最近30天原始行.json、补查6款竞品原始行.json、Huucozn月度历史.txt、YUFFQOPC月度历史.txt；计算、CSV及分层同目录。通过已登录内置浏览器读取，没有导出或保存凭据。']
(OUT/'三个月销量预测报告.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print(json.dumps(dict(samples=len(near),summary=summaries),ensure_ascii=False,indent=2))
