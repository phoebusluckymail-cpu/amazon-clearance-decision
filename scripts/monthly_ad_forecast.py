"""Six 30-day conditional scenarios; no fitted growth, no live execution."""
from pathlib import Path
from datetime import date,timedelta
from calendar import monthrange
import json,csv,math
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/广告月度预测_2026-10-20'
OUT.mkdir(exist_ok=True)
source=json.loads((ROOT/'outputs/目标自然流量词_2026-10-20/多词周期与销量情景.json').read_text(encoding='utf-8'))
refund=json.loads((ROOT/'outputs/桌垫广告成本取数_2026-10-19/退货损失估算.json').read_text(encoding='utf-8'))
P=6.05; VAT=.19; M=refund['expected_pre_ad_recovery']; rr=refund['refund_ratio_proxy']
START=date(2026,10,21); AGE_DATE=date(2026,10,19); Q0=95.; VOL=.0017
# Explicit sensitivity assumptions. CPCs are not suggested bids.
CONFIG={
 '乐观':{'clicks':[100,150,180,150,100,60],'cpc':.22,'ad_order_cvr':67/765,'index_counts':[6,11,16,20,20,20],
         'rank_bands':[['5-20','待测','待测'],['5-20','10-30','待测'],['5-20','10-30','20-60']]},
 '对标':{'clicks':[60,90,100,80,60,40],'cpc':241.29/765,'ad_order_cvr':.06,'index_counts':[4,6,9,12,15,18],
         'rank_bands':[['20-60','待测','待测'],['10-30','待测','待测'],['10-30','20-60','待测'],['10-30','20-60','待测'],['10-30','20-60','待测'],['10-30','20-60','50-120']]},
 '悲观':{'clicks':[30,30,20,0,0,0],'cpc':116.07/272,'ad_order_cvr':.03,'index_counts':[3,4,4,4,4,4],
         'rank_bands':[['30-100','未达','未达'],['30-100','未达','未达'],['20-60','未达','未达'],['20-60','未达','未达'],['20-60','未达','未达'],['20-60','50-100','未达']]}}
PARAMS=dict(start=str(START),period_days=30,period_count=6,price=P,vat=VAT,initial_stock=Q0,stock_assumption='93可售+2调仓假设可用；非实时库存',refund_rate=rr,
 pre_ad_cash_per_dispatch=M,units_per_order=1.,natural_baseline_per30=1/3,
 cross_word_retention=.7,natural_fraction_of_mixed_market=.5,ad_natural_overlap=.5,
 product_cost_basis_per_net_unit=P*.2,volume=VOL,initial_age_scenarios=[271,330],age_anchor=str(AGE_DATE),configs=CONFIG,
 limitations=['周期、广告点击计划、优化CPC/CVR、收录数量、自然排名区间、跨词折扣、自然份额、广告自然重叠均为人工情景参数，不是市场实测/拟合/批准预算',
 '自然排名区间与点击份额名次分开设定，不存在本模型已证实的映射',
 '基础库龄132与库存95冲突，95件统一271或330日独立假设；365/455边界仅代码互斥约定',
 '2027年临时沿用已归档2026费率；未核利用率附加/其他费税/不可售退款；净回收不是完整会计利润',
 '月度为滚动30天并非自然月，不线性外推过去竞品排名增长',
 '各情景依赖条件可失败，计算通过不代表预测准确；不能以此自动放宽原广告经济边界'])

def natural_daily_level(name,day):
    sc=source['scenarios'][name]; stages=sc['stages']; days=sc['config']['days']
    prev=0.; total=0.; lastsum=0.
    for s,end in zip(stages,days):
        if end is None:continue
        increment=s['monthly_gross_sum']-lastsum
        progress=max(0.,min(1.,(day-prev)/(end-prev)))
        total+=increment*progress
        lastsum=s['monthly_gross_sum'];prev=end
    # Mixed-market to natural conversion is a sensitivity assumption, not evidence.
    return max(PARAMS['natural_baseline_per30'],total*PARAMS['cross_word_retention']*PARAMS['natural_fraction_of_mixed_market'])/30

def age_unit_fee(age):
    if age<241:return 0.
    if age<=270:return VOL*47.99
    if age<=300:return VOL*125.16
    if age<=330:return VOL*129.92
    if age<=365:return VOL*135.98
    if age<=455:return max(VOL*227.63,.20)
    return max(VOL*261.97,.25)

allrows=[]; summaries={}
for name,cfg in CONFIG.items():
    stock=Q0;rows=[]
    for month in range(6):
        row=dict(scenario=name,month=month+1,start=str(START+timedelta(days=month*30)),end=str(START+timedelta(days=(month+1)*30-1)),
          indexed_keyword_count_assumption=cfg['index_counts'][month],natural_rank_bands_assumption=cfg['rank_bands'][min(month,len(cfg['rank_bands'])-1)],
          starting_stock=stock,clicks=0.,ad_spend=0.,ad_dispatch_units=0.,natural_candidate_units=0.,overlap_units=0.,dispatch_units=0.,net_sold_units=0.,ordinary_storage=0.,aged_storage_low=0.,aged_storage_high=0.,no_overlap_units=0.,full_overlap_units=0.)
        for d in range(30):
            n=month*30+d; when=START+timedelta(days=n)
            clicks=cfg['clicks'][month]/30; a=clicks*cfg['ad_order_cvr']; natural=natural_daily_level(name,n+.5)
            overlap=PARAMS['ad_natural_overlap']*min(a,natural)
            attempts=a+natural-overlap
            scale=min(1.,stock/(attempts*(1-rr))) if attempts>0 else 1.
            clicks*=scale;a*=scale;natural*=scale;overlap*=scale;attempts*=scale
            net=attempts*(1-rr);endstock=max(0.,stock-net)
            rate=52.20 if when.month>=10 else 27.54
            row['ordinary_storage']+=(stock+endstock)/2*VOL*rate/monthrange(when.year,when.month)[1]
            # Evaluate at opening of 15th, before same-day modeled sales.
            if when.day==15:
                delta=(when-AGE_DATE).days
                row['aged_storage_low']+=stock*age_unit_fee(271+delta)
                row['aged_storage_high']+=stock*age_unit_fee(330+delta)
            row['clicks']+=clicks;row['ad_spend']+=clicks*cfg['cpc'];row['ad_dispatch_units']+=a
            row['natural_candidate_units']+=natural;row['overlap_units']+=overlap;row['dispatch_units']+=attempts;row['net_sold_units']+=net
            row['full_overlap_units']+=max(a,natural);row['no_overlap_units']+=a+natural
            stock=endstock
        row['ending_stock']=stock
        row['gross_sales']=row['dispatch_units']*P
        row['expected_refunded_sales']=row['gross_sales']*rr
        row['sales_after_refunds']=row['gross_sales']*(1-rr)
        row['sales_ex_vat_after_refunds']=row['sales_after_refunds']/(1+VAT)
        row['ad_sales']=row['ad_dispatch_units']*P
        row['acos']=row['ad_spend']/row['ad_sales'] if row['ad_sales'] else None
        row['tacos']=row['ad_spend']/row['gross_sales'] if row['gross_sales'] else None
        row['pre_ad_cash_recovery']=row['dispatch_units']*M
        row['net_cash_low']=row['pre_ad_cash_recovery']-row['ad_spend']-row['ordinary_storage']-row['aged_storage_high']
        row['net_cash_high']=row['pre_ad_cash_recovery']-row['ad_spend']-row['ordinary_storage']-row['aged_storage_low']
        row['profit_proxy_low']=row['net_cash_low']-row['net_sold_units']*PARAMS['product_cost_basis_per_net_unit']
        row['profit_proxy_high']=row['net_cash_high']-row['net_sold_units']*PARAMS['product_cost_basis_per_net_unit']
        row['total_future_cost_low']=row['gross_sales']-row['pre_ad_cash_recovery']+row['ad_spend']+row['ordinary_storage']+row['aged_storage_low']
        row['total_future_cost_high']=row['gross_sales']-row['pre_ad_cash_recovery']+row['ad_spend']+row['ordinary_storage']+row['aged_storage_high']
        rows.append(row)
    keys=['ad_spend','dispatch_units','net_sold_units','gross_sales','sales_after_refunds','ordinary_storage','aged_storage_low','aged_storage_high','net_cash_low','net_cash_high','profit_proxy_low','profit_proxy_high']
    summaries[name]={k:sum(r[k] for r in rows) for k in keys};summaries[name]['ending_stock']=stock
    allrows+=rows

# Quality checks verify mechanics, not assumptions or effectiveness.
for name in CONFIG:
    rows=[r for r in allrows if r['scenario']==name]
    assert abs(Q0-rows[-1]['ending_stock']-sum(r['net_sold_units'] for r in rows))<1e-8
    for r in rows:
        assert r['ending_stock']>=-1e-9
        assert r['full_overlap_units']-1e-9<=r['dispatch_units']<=r['no_overlap_units']+1e-9
        assert r['net_cash_low']<=r['net_cash_high']+1e-9
        assert abs(r['gross_sales']-r['total_future_cost_low']-r['net_cash_high'])<1e-8
        if r['ad_sales']:assert abs(r['acos']-CONFIG[name]['cpc']/(CONFIG[name]['ad_order_cvr']*P))<1e-8
out=dict(status='six_month_conditional_sensitivity_forecast_no_execution_or_approved_budget',parameters=PARAMS,monthly=allrows,summary=summaries)
(OUT/'输入与结果.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
fields=list(allrows[0])
with (OUT/'月度预测.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
    for r in allrows:
        writer.writerow({k:('/'.join(r[k]) if isinstance(r[k],list) else round(r[k],5) if isinstance(r[k],float) else r[k]) for k in fields})
lines=['# 德国桌垫：未来六个30天周期广告条件预测','',
'2026-10-20编制。对象DE B0EXAMPLE1。假设测试从10/21开始，非已批准日期；没有实际执行。价格固定EUR6.05，库存95件独立情景；三档非统计置信区间。','',
'## 结论与适用范围','',
'本算法连接广告点击与成交、多词自然容量情景、重叠、退货、库存和仓储费用。周期、收录及自然排名为显式人工参数，不是从竞品历史拟合所得；未核CPC可达流量，也未获得建议竞价。六个月结果展示假设持续投入的后果，不代表应该持续投放。收入按未来净回收定义，含费用但不重复扣历史货本；全成本利润另列暂估。','',
'## 六个月汇总（EUR；销量为发出件数）','',
'|情景|广告费|发出件数|退货后净售|含税销售额|未来净回收|期末库存|','|---|---:|---:|---:|---:|---:|---:|']
for n,s in summaries.items():lines.append(f"|{n}|{s['ad_spend']:.2f}|{s['dispatch_units']:.2f}|{s['net_sold_units']:.2f}|{s['gross_sales']:.2f}|{s['net_cash_low']:.2f}至{s['net_cash_high']:.2f}|{s['ending_stock']:.2f}|")
lines+=['', '所有情景仍有剩货；期末剩余库存的资产/清货回收没有计入本表，尚非与立即退出的完整比较。净回收为负表示本段销售回收不足支付广告及持有费，不等于所有损失都是广告造成：不开广告也可能产生仓储费，增量评价仍需同期限退出/自然基线。','',
'## 基准逐月预测','',
'|周期|收录词数假设|功能/中/大自然位置假设|广告费|发出件数|含税销售额|未来净回收|期末库存|','|---|---:|---|---:|---:|---:|---:|---:|']
for r in allrows:
    if r['scenario']=='对标':lines.append(f"|M{r['month']} {r['start']}至{r['end']}|{r['indexed_keyword_count_assumption']}|{' / '.join(r['natural_rank_bands_assumption'])}|{r['ad_spend']:.2f}|{r['dispatch_units']:.2f}|{r['gross_sales']:.2f}|{r['net_cash_low']:.2f}至{r['net_cash_high']:.2f}|{r['ending_stock']:.2f}|")
lines+=['','这些词数和自然位置只是情景输入，不能从广告点击量直接推导，也不是每个词都处于该位置；点击份额曲线名次与自然位置互不替代。收录词可能无曝光/成交，未知额外词不乘平均单量。','',
'## 三档逐月明细','', '|情景/月|广告点击|广告件数|自然候选量|重叠扣减|总发出|净售|普通仓储|超龄费|净回收|','|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
for r in allrows:lines.append(f"|{r['scenario']}M{r['month']}|{r['clicks']:.1f}|{r['ad_dispatch_units']:.2f}|{r['natural_candidate_units']:.2f}|{r['overlap_units']:.2f}|{r['dispatch_units']:.2f}|{r['net_sold_units']:.2f}|{r['ordinary_storage']:.2f}|{r['aged_storage_low']:.2f}至{r['aged_storage_high']:.2f}|{r['net_cash_low']:.2f}至{r['net_cash_high']:.2f}|")
lines+=['','## 关键输入与边界','',
'广告点击计划（每月）：乐观100/150/180/150/100/60；基准60/90/100/80/60/40；悲观30/30/20/0/0/0，悲观M4起假设停广告但库存继续持有。均是容量/投入参数，没有当前出价弹性证明。CPC分别0.22、历史主力241.29/765、历史全广告116.07/272；订单CVR分别历史主力67/765、假设6%、假设3%，每单1件。乐观0.22是优化目标，不是建议竞价或实测。','',
'收录假设：乐观6/11/16/20/20/20，基准4/6/9/12/15/18，悲观3/4/4/4/4/4；初始3来自工具返回样本，非完整收录总数。只对有输入7词计算容量，另11长尾不编份额或追加销量。','',
'自然容量沿用三档功能/中/大目标份额及周期，在各阶段起点到终点逐日线性爬坡；非月末达位整月计满。跨词留存0.7、混合市场到自然0.5均为敏感性系数，并非已核查数据。自然基线暂用近90天1件÷3月，只有1件且未排除其他入口，不能称已证实自然基线。广告与自然候选取T=A+N−0.5×min(A,N)，同时保存极限max(A,N)至A+N；0.5是重叠参数，不是识别出的自然订单归因。','',
'退款率用已配对样本15/194≈7.732%，区别于先前未配对13/192；M≈0.76707/发出件已包含退货、销售VAT、佣金及配送等旧模型，不能再从M重复扣这些费用。退回可再售，库存减少为发出×(1−退款率)，损坏/丢失/退款回库时滞未建模。','',
'普通仓储按每日平均库存×体积×所在自然月费率/月天数；超龄在每月15日开盘剩余数量及推进年龄收费。95件全按初始271或330日是独立年龄场景，不缩放132条库龄。代码边界暂用331至365、366至455、456以上互斥约定；真实边界待核，不能称精确账单。2027年费率暂沿用2026标准，利用率附加及其他未核费用不计，净回收可能更低。','',
'售价20%货本用于附加全成本利润代理（按净售扣EUR1.21/件），不混入未来净回收。本表未计期末剩货处置净回收；不能拿六个月净回收单独与立即弃置比较。','',
'## 校验与后续','',
'已检查库存守恒、销量不超过可净消化库存、广告与自然重叠上下界、销售额减未来费用等于净回收、ACOS与CPA分母一致。输入参数来自历史/假设，机械校验不能证明未来效果。三档全部CSV及JSON可复算。原真实广告经济性不准入结论保留，不自动授权首测、扩大预算、长期持有或补货。']
(OUT/'月度预测报告.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print(json.dumps({n:{k:round(v,2) for k,v in s.items()} for n,s in summaries.items()},ensure_ascii=False))
