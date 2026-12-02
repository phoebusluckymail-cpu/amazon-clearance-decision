"""Audit observed keyword shares; no fitted competitor growth or live execution."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'outputs/竞品销量模型核验_2026-10-20'
market = json.loads((ROOT/'outputs/目标自然流量词_2026-10-20/取数与情景结果.json').read_text(encoding='utf-8'))
core = next(r for r in market['results'] if r['term']=='excel schreibtischunterlage deutsch')
fresh = json.loads((OUT/'核心词周转化原始行.json').read_text(encoding='utf-8'))['rows'][0]['cells']
assert float(fresh[3]) == core['weekly_clicks'] == 240
assert float(fresh[4]) == core['weekly_purchases'] == 15
assert '47.83%' in fresh[13] and '6.52%' in fresh[13]
# The existing tail must conserve mass; this tests arithmetic, not its empirical shape.
alpha = core['alpha']
n = 10000
tail = core['top3_click_shares'][2]*3**alpha*(sum(r**(-alpha) for r in range(4,n+1))
    +n**(1-alpha)/(alpha-1)-.5*n**(-alpha)+alpha/12*n**(-alpha-1))
assert abs(sum(core['top3_click_shares'])+tail-1)<1e-8
purchase_shares = [.4615, .1538, .1538]
identities = [('B0EXAMPLE8','Pixiecube',524,7,'200+'),
              ('B0EXAMPLE7','EKOLE',255,6,None),
              ('B0EXAMPLE12','FASBET',291,1,'100+')]
rows=[]
for rank, (identity,p,q) in enumerate(zip(identities, core['top3_click_shares'], purchase_shares), 1):
    asin,brand,parent_sales,variants,badge=identity
    old = core['weekly_purchases']*30/7*p
    reference = core['weekly_purchases']*30/7*q
    rows.append(dict(asin=asin,brand=brand,click_rank=rank,click_share=p,purchase_share=q,
        relative_cvr_if_same_population=q/p,
        model_monthly_purchases_at_market_cvr=old,
        purchase_share_conditional_monthly_reference=reference,
        relative_difference_to_purchase_share_reference=old/reference-1,
        parent_sales_tool_estimate_30d=parent_sales,variants=variants,child_badge_raw=badge,
        exact_child_units_observed=False))

# A deliberate counterexample, not a valid forecast or accuracy score.
fasbet=rows[2]
counterexample=dict(asin='B0EXAMPLE12',observed_natural_rank=1,observed_click_rank=3,
    invalid_natural_rank_substitution_monthly=core['weekly_purchases']*30/7*core['top3_click_shares'][0],
    actual_click_rank_market_cvr_monthly=fasbet['model_monthly_purchases_at_market_cvr'],
    substitution_inflation=core['top3_click_shares'][0]/core['top3_click_shares'][2])
keyword_rows=json.loads((OUT/'FASBET反查原始行.json').read_text(encoding='utf-8'))['rows']
covered=[dict(term=r['links'][0],natural_rank_raw=r['cells'][5]) for r in keyword_rows
         if any('k='+x['term'].replace(' ','%20') == r['links'][0].split('?')[-1] for x in market['results'])]
result=dict(status='partial_structural_audit_not_full_sales_forecast_validation',captured_at='2026-10-20',market='DE',
    keyword=core['term'],weekly_period='2026第41周(10/04~10/10)',weekly_clicks=240,weekly_purchases=15,
    market_cvr=.0625,rows=rows,rank_counterexample=counterexample,
    arithmetic_checks=dict(input_matches_fresh_weekly_page=True,tail_mass_error=sum(core['top3_click_shares'])+tail-1),
    keyword_coverage=dict(fasbet_collected=50,fasbet_reported_total=76,huucozn_collected=17,huucozn_reported_total=17),
    limitations=['周购买为工具数据，不是竞品后台实绩；30/7仅稳定周量外推',
        '反查ABA最近一周与转化率W41是否同期尚未确认：份额q/p及数量为同总体条件诊断，不标实测ASIN CVR',
        '转化率页前三ASIN链接为undefined且弹层销量0，识别失效；身份只取反查页可见Amazon ASIN链接，未用这些0',
        '前三原值本来就是曲线输入，不能把前三份额重现称幂律尾部验证',
        '父体销量非子体销量，购买提示非精确件数；全入口30天销量非单词一周购买',
        '未获得第4名以后的真实点击份额或排名，无法判定尾部形状准确性',
        '缺少完整同月词内份额、商品CVR、广告自然拆分，不能报告全商品销量预测误差',
        '没有用竞品总销量反调系数后在同一竞品上宣称预测通过'])
assert all(r['relative_cvr_if_same_population']>0 for r in rows)
assert abs(rows[2]['relative_cvr_if_same_population']-2.3588957055214723)<1e-10
assert counterexample['substitution_inflation']>7
(OUT/'核验计算.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
lines=['# 竞品关键词与销量：模型核验','',
 '2026-10-20，德国站。实际查询RemoteSpace已登录卖家精灵，按现行模型反核。结论：计算公式可复算，但尚不能验收为准确的商品月销预测；发现自然排名代点击排名、平均CVR代商品CVR两项关键偏差。没有修改原预测系数来凑竞品销量。','',
 '## 核心词的直接对照','',
 '词：excel schreibtischunterlage deutsch。转化率页更新至2026第41周(10/04—10/10)：周搜索282、点击240、购买15，市场点击购买率6.25%。反查页最近一周ABA前三点击/购买份额及商品链接见原始行。两功能周期未独立确认一致，下表是“分母/期间一致时”的诊断，不是竞品真实CVR或已验证月销量。','',
 '|点击名次/商品|点击份额|购买份额|相对市场CVR条件比值|旧式月购买估计|购买份额月参考|相对偏差|',
 '|---|---:|---:|---:|---:|---:|---:|']
for r in rows:
    lines.append(f"|{r['click_rank']} {r['brand']} {r['asin']}|{r['click_share']:.2%}|{r['purchase_share']:.2%}|{r['relative_cvr_if_same_population']:.2f}倍|{r['model_monthly_purchases_at_market_cvr']:.2f}|{r['purchase_share_conditional_monthly_reference']:.2f}|{r['relative_difference_to_purchase_share_reference']:+.1%}|")
lines += ['', '公式：旧式=15×30/7×点击份额；购买份额参考=15×30/7×购买份额；条件相对CVR=购买份额÷点击份额。后者含已观察购买份额，只用于诊断；不是独立预测，也不是用真实商品件数测得的MAPE。周量较小且份额四舍五入，不能把2.36倍当永久修正系数。','',
 '## 排名映射的反例','',
 f"FASBET B0EXAMPLE12 在核心词自然第1，但点击排序是第3。错误套自然第1会算{counterexample['invalid_natural_rank_substitution_monthly']:.2f}次/月；按真实点击第3并保持市场CVR则为{counterexample['actual_click_rank_market_cvr_monthly']:.2f}次/月，相差{counterexample['substitution_inflation']:.2f}倍。差异来自入口名次定义，不是幂律数值求根错误。Huucozn自然第3，却不在点击前三；也不能套第三份额。",'',
 '## 总销量交叉核对','',
 '|商品|最近30天销量(父)估算|变体数|子体字段|可用性|',
 '|---|---:|---:|---|---|',
 '|Huucozn B0EXAMPLE6|13|1|缺失|可作单变体全入口估算参照|',
 '|FASBET B0EXAMPLE12|291|1|100+购买提示|单变体全入口估算；100+不等于100件|',
 '|Pixiecube B0EXAMPLE8|524|7|200+购买提示|524不可当本子体销量|',
 '|EKOLE B0EXAMPLE7|255|6|缺失|255不可当本子体销量|','',
 'FASBET已采50/76词，Huucozn17/17词；FASBET还存在大词schreibtischunterlage自然28、中词schreibtisch unterlage自然30等入口。单个精准词的9.89次/月条件参考与商品291件全入口估算不是同一目标，不能用两数之差判模型低估96.6%，也不能用它们的比值放大所有商品。反查估算流量占比不是销量占比，不拿71.48%直接分摊291件。','',
 '## 本次能判定与仍缺的验证','',
 '1. 数学换算正确：C×p×(B/C)=B×p；但默认每个商品v=B/C不符合观察到的购买份额分布。商品间转化差异必须单独设参数。','2. 自然位、广告位、点击量名次不能互换。已有文档已禁止互换，本次得到具体反例，不能把示例点击第10名当自然第10名预期。','3. 幂律尾部尚未验证：前三是输入，不能拿原样重现证明拟合好。需要第4名以后真实份额，或有独立验证的展示位到份额映射。','4. 总销量模型未通过准确性验收：缺同期间完整词覆盖、词内商品份额/CVR、其他入口及广告自然拆分；目前不具备给出可信总月销误差的条件。','5. 竞品查询不能验证广告起效周期：本次没有广告起投/投入及连续历史序列，原三档阶段日期仍为假设。','',
 '下一步优先补同周期、单变体商品的词内点击/购买份额；无法获得尾部份额时保留幂律为敏感性情景，改用可比单变体月销作规模参照，并用独立商品/后续月份验证。不得用同一商品总销量拟合又验收。原六个月预测及预算结论不据本轮自动上调。','',
 '## 证据文件','',
 '- 竞品销量页面原始行.json：4个查询ASIN展开为15子体行，父体去重后4组。','- Huucozn反查原始行.json：17词、词内自然位及前三商品链接。','- FASBET反查原始行.json：50词，非76词完整采集。','- 核心词周转化原始行.json：20词与页面周期；前三ASIN身份字段失效(链接undefined)，弹层0不可用。','- 核验计算.json和work/competitor_sales_model_audit.py：可复算，未访问隐藏接口。','',
 '来源：[核心词转化率](https://www.sellersprite.com/v3/keyword-conversion-rate?marketId=4&reverseType=W&keywordList=excel%20schreibtischunterlage%20deutsch)、[Huucozn反查](https://www.sellersprite.com/v3/keyword-reverse/?q=B0EXAMPLE6&marketId=4)、[FASBET反查](https://www.sellersprite.com/v3/keyword-reverse/?q=B0EXAMPLE12&marketId=4)。均通过用户授权远程平台界面读取。']
(OUT/'核验结论.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print(json.dumps(dict(rows=rows,counterexample=counterexample),ensure_ascii=False,indent=2))

