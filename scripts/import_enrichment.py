import pathlib,json,hashlib,subprocess,os,collections,datetime
root=pathlib.Path(__file__).resolve().parent.parent
seed=json.loads((root/'work/database-seed.json').read_text('utf-8'))
scope={x['asin'] for x in seed['classified'] if x['stock']>=30 and x['units']<=3 and x.get('created','9999')<'2026-09-14'}
jobs=[]
for file in ['fill-basic.json','fill-extended.json','fill-final.json','fill-pagination.json']:
    jobs+=json.loads((root/'work'/file).read_text('utf-8'))
for file in sorted((root/'work').glob('daily-*.json')):
    x=json.loads(file.read_text('utf-8'));jobs.append({**x,'response':{'success':True,'data':{'data':{'total':x['total'],'list':x['rows']}}}})
def quote(v):
    if v is None:return 'NULL'
    return "CONVERT(0x"+str(v).encode().hex()+" USING utf8mb4)" if str(v) else "''"
def j(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
def h(v):return hashlib.sha256(j(v).encode()).hexdigest()
def rows(x):
    d=x.get('response',{}).get('data',{});p=d.get('data',d)
    return p if isinstance(p,list) else (p.get('records') or p.get('list') or [])
def n(v):
    if v is None or v=='':return None
    try:return float(v)
    except:return None
def dates(p):
    if 'report_date' in p:return p['report_date'].split(' - ')
    return [p.get('start_date',p.get('startDate',p.get('startTime'))),p.get('end_date',p.get('endDate',p.get('endTime')))]
ddl='''USE lingxing_analytics;
CREATE TABLE IF NOT EXISTS mcp_queries(query_hash CHAR(64) PRIMARY KEY, batch_id BIGINT NOT NULL, source_tool VARCHAR(100), data_kind VARCHAR(40), query_start DATE NULL, query_end DATE NULL, requested_asin CHAR(10) NULL, requested_sid BIGINT NULL, status VARCHAR(30), returned_rows INT, reported_total INT NULL, query_params JSON NOT NULL, retrieved_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS mcp_records(query_hash CHAR(64) NOT NULL, row_key CHAR(64) NOT NULL, data_kind VARCHAR(40) NOT NULL, asin CHAR(10) NULL, sid BIGINT NULL, profile_id VARCHAR(40), campaign_id VARCHAR(40), entity_id VARCHAR(100), msku VARCHAR(255), query_start DATE NULL, query_end DATE NULL, report_date DATE NULL, currency CHAR(3), units DECIMAL(18,4), orders DECIMAL(18,4), impressions BIGINT NULL, clicks BIGINT NULL, spend DECIMAL(18,4), sales DECIMAL(18,4), source_json JSON NOT NULL, PRIMARY KEY(query_hash,row_key), INDEX(data_kind,asin), INDEX(sid,asin,report_date), FOREIGN KEY(query_hash) REFERENCES mcp_queries(query_hash));
CREATE TABLE IF NOT EXISTS data_quality_issues(issue_key CHAR(64) PRIMARY KEY, batch_id BIGINT NOT NULL, asin CHAR(10), issue_type VARCHAR(80), detail TEXT, resolved BOOLEAN DEFAULT FALSE);
CREATE OR REPLACE VIEW v_enriched_sales_daily AS SELECT asin,sid,report_date,currency,units,orders,sales,JSON_EXTRACT(source_json,'$.sessions_total') sessions_total,JSON_EXTRACT(source_json,'$.buy_box_percentage') buy_box_percentage,JSON_EXTRACT(source_json,'$.cvr') conversion_rate,source_json FROM mcp_records WHERE data_kind='sales_daily';
CREATE OR REPLACE VIEW v_inventory_age_details AS SELECT asin,sid,entity_id,msku,JSON_EXTRACT(source_json,'$.fnsku') fnsku,JSON_EXTRACT(source_json,'$.group_by_sid') stock_group,JSON_EXTRACT(source_json,'$.seller_group_id') shared_sids,JSON_EXTRACT(source_json,'$.afn_fulfillable_quantity') sellable,JSON_EXTRACT(source_json,'$.inv_age_365_plus_days') age_365_plus,JSON_EXTRACT(source_json,'$.cg_price') purchase_cost,JSON_EXTRACT(source_json,'$.estimated_storage_cost_next_month') estimated_storage_cost_next_month,source_json FROM mcp_records WHERE data_kind='inventory';
CREATE OR REPLACE VIEW v_profit_cost_details AS SELECT asin,sid,msku,query_start,query_end,currency,units,sales,JSON_EXTRACT(source_json,'$.cgUnitPrice') purchase_unit_cost,JSON_EXTRACT(source_json,'$.cgTransportUnitCosts') inbound_unit_cost,JSON_EXTRACT(source_json,'$.totalFbaDeliveryFee') fba_fee,JSON_EXTRACT(source_json,'$.platformFee') platform_fee,JSON_EXTRACT(source_json,'$.totalAdsCost') ad_cost,JSON_EXTRACT(source_json,'$.totalStorageFee') storage_fee,JSON_EXTRACT(source_json,'$.grossProfit') reported_profit,source_json FROM mcp_records WHERE data_kind='profit';
CREATE OR REPLACE VIEW v_enriched_ad_products AS SELECT * FROM mcp_records WHERE data_kind='ad_products';
CREATE OR REPLACE VIEW v_enriched_keywords AS SELECT * FROM mcp_records WHERE data_kind='keywords';
CREATE OR REPLACE VIEW v_enriched_targets AS SELECT * FROM mcp_records WHERE data_kind='targets';
CREATE OR REPLACE VIEW v_enriched_search_terms AS SELECT * FROM mcp_records WHERE data_kind='search_terms';
CREATE OR REPLACE VIEW v_enriched_returns AS SELECT * FROM mcp_records WHERE data_kind='returns';
'''
(root/'outputs/补齐数据表结构.sql').write_text(ddl,encoding='utf-8')
mysql=[os.environ.get("MYSQL_BIN", "mysql"),'--host=127.0.0.1','--user=root','--default-character-set=utf8mb4','--batch','--skip-column-names']
init=subprocess.run(mysql,input=ddl+"INSERT INTO sync_runs(source,status,note) VALUES('mcp_enrichment_37_asins','running','37款；90天销售日数据及区间广告；保留空值与共享库存异常'); SELECT LAST_INSERT_ID();",text=True,encoding='utf-8',capture_output=True)
if init.returncode:raise RuntimeError(init.stderr)
batch=int(init.stdout.strip().splitlines()[-1]);issues=[];counts=collections.Counter();kept=[];coverage={a:collections.Counter() for a in scope}
def upsert(table,fields,vals):return 'INSERT INTO '+table+'('+','.join(fields)+') VALUES('+','.join(quote(v) for v in vals)+') ON DUPLICATE KEY UPDATE '+','.join(f+'=VALUES('+f+')' for f in fields)+';\n'
sqlpath=root/'work/enrichment-import.sql'
with sqlpath.open('w',encoding='utf-8') as sql:
    sql.write('USE lingxing_analytics; START TRANSACTION;\n')
    for x in jobs:
        if x.get('error') or x.get('response',{}).get('success') is False:continue
        kind=x['kind'];p=x['params'];rs=rows(x);q=h([x['toolId'],p]);start,end=dates(p);d=x['response'].get('data',{});nested=d.get('data',{})
        total=d.get('recordsFiltered',nested.get('total') if isinstance(nested,dict) else d.get('total'))
        if total is None:total=d.get('total')
        requested=p.get('asin',p.get('search_text') if kind=='ad_products' else p.get('search_value') if kind=='inventory' else None)
        sql.write(upsert('mcp_queries',['query_hash','batch_id','source_tool','data_kind','query_start','query_end','requested_asin','requested_sid','status','returned_rows','reported_total','query_params'],[q,batch,x['toolId'],kind,start,end,requested,p.get('sids'),'complete' if rs else 'no_records',len(rs),total,j(p)]))
        for r in rs:
            if kind=='ad_products' and not r.get('ad_id'):continue
            if kind=='search_terms' and r.get('query') is None:continue
            if kind=='keywords' and not r.get('keyword_id'):continue
            if kind=='targets' and not (r.get('target_id') or r.get('record_id') or r.get('key')):continue
            asin=r.get('asin');sid=r.get('sid');entity=r.get('ad_id') or r.get('keyword_id') or r.get('target_id') or r.get('record_id') or r.get('unique_id') or r.get('key')
            if kind=='inventory':asin=r.get('asin') or requested
            if kind in ['performance','sales_daily']:
                sid=int(p['sids'])
                if asin not in scope:continue
                if r.get('sids') and set(map(int,r['sids']))!={sid}:issues.append((asin,'sales_scope_mismatch',str(r.get('sids'))));continue
            if kind=='profit' and asin not in scope:continue
            if kind=='ad_products' and asin not in scope:continue
            if kind=='search_terms':asin=p.get('asin')
            if kind=='returns':
                found=[a.get('asin') for a in r.get('asinsList',[]) if a.get('asin') in scope];asin=found[0] if len(found)==1 else None
            currency=r.get('currency_code') or r.get('currencyCode')
            if not currency and kind in ['ad_products','search_terms','keywords','targets']:
                prof=next((z for z in seed['profiles'] if str(z['profile_id'])==str(r.get('profile_id'))),None)
                currency={'UK':'GBP','SE':'SEK','PL':'PLN'}.get(prof['country'],'EUR') if prof else None
            msku=r.get('msku') or r.get('sku') if kind in ['ad_products'] else r.get('msku') or r.get('seller_sku')
            units=r.get('volume') if kind in ['performance','sales_daily'] else r.get('totalSalesQuantity') if kind=='profit' else r.get('ad_units')
            orders=r.get('order_items') if kind in ['performance','sales_daily'] else r.get('orders')
            sales=r.get('net_amount') if kind in ['performance','sales_daily'] else r.get('totalSalesAmount') if kind=='profit' else r.get('sales')
            sql.write(upsert('mcp_records',['query_hash','row_key','data_kind','asin','sid','profile_id','campaign_id','entity_id','msku','query_start','query_end','report_date','currency','units','orders','impressions','clicks','spend','sales','source_json'],[q,h(r),kind,asin,sid,r.get('profile_id'),r.get('campaign_id'),entity,msku,start,end,r.get('rdate') if kind=='sales_daily' else None,currency,n(units),n(orders),r.get('impressions'),r.get('clicks'),n(r.get('spends')),n(sales),j(r)]))
            counts[kind]+=1;kept.append((kind,asin,r,p))
            if asin in coverage:coverage[asin][kind]+=1
            if kind=='inventory':
                age=sum(float(r.get(k) or 0) for k in ['inv_age_0_to_90_days','inv_age_91_to_180_days','inv_age_181_to_270_days','inv_age_271_to_365_days','inv_age_365_plus_days'])
                if age!=float(r.get('total') or 0):issues.append((asin,'inventory_age_scope','库龄分段合计'+str(age)+'；当前总库存'+str(r.get('total'))+'；库存组'+str(r.get('group_by_sid'))+'；FNSKU '+str(r.get('fnsku'))))
                if not n(r.get('cg_price')):issues.append((asin,'purchase_cost_unverified','库存采购成本为零/空，需核查真实成本与匹配'))
            if kind=='profit' and float(r.get('totalSalesQuantity') or 0)>0:
                if not n(r.get('cgUnitPrice')):issues.append((asin,'profit_purchase_cost_zero','有销量利润记录采购单价为零；MSKU '+str(msku)))
                if not n(r.get('cgTransportUnitCosts')):issues.append((asin,'profit_inbound_cost_zero','有销量利润记录头程单价为零；MSKU '+str(msku)))
    for asin in scope:
        if not coverage[asin]['profit']:issues.append((asin,'profit_no_records','所查三个区间未返回该ASIN利润记录；不代表零成本或零费用'))
        if not coverage[asin]['ad_products']:issues.append((asin,'ad_products_no_records','三个区间未返回该ASIN广告商品记录；不能断言从未投放'))
    for asin,typ,detail in sorted(set(issues)):
        sql.write(upsert('data_quality_issues',['issue_key','batch_id','asin','issue_type','detail'],[h([asin,typ,detail]),batch,asin,typ,detail]))
    sql.write("UPDATE sync_runs SET status='completed',completed_at=CURRENT_TIMESTAMP WHERE id="+str(batch)+'; COMMIT;\n')
with sqlpath.open('r',encoding='utf-8') as inp:
    result=subprocess.run(mysql,stdin=inp,stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding='utf-8')
if result.returncode:raise RuntimeError(result.stderr)
summary={'batch_id':batch,'counts':dict(counts),'queries':len(jobs),'scope':len(scope),'coverage':{a:dict(v) for a,v in coverage.items()},'issues':[{'asin':a,'type':t,'detail':d} for a,t,d in sorted(set(issues))]}
(root/'work/enrichment-summary.json').write_text(j(summary),encoding='utf-8')
lines=['# 37款滞销候选数据补齐结果','', '查询日期：2026-10-14。销售日数据及历史查询范围：2026-07-16～2026-10-13；当前配置仅代表查询时快照。数据已写入lingxing_analytics。','', '## 获取情况','', '| 数据 | 入库记录数 |','|---|---:|']
lines += ['| '+k+' | '+str(v)+' |' for k,v in counts.items()]
lines += ['', '库存以共享仓组/FNSKU管理，不按站点重复累计；库龄与库存口径冲突已标记。销售接口即使请求MSKU汇总，也实际返回ASIN汇总，因此日数据保存在v_enriched_sales_daily，未伪造MSKU分摊。广告商品为三个区间表现；关键词/商品投放属于关联活动，可能包含其他商品，不能全部归属单个ASIN。空值保留，未返回记录不视为零。', '', '促销、买家之声和竞品监控此次未返回记录；不代表没有促销、投诉或竞品。尚未获取完整差评正文、真实首次可售/入仓日期、实时配送承诺及完整历史广告修改日志。', '', '## 每款覆盖及需要核实的项目', '', '| ASIN | 商品 | 库存行 | 90天日数据行 | 利润行 | 广告商品行 | 待核实项目 |','|---|---|---:|---:|---:|---:|']
for x in seed['classified']:
    a=x['asin']
    if a not in scope:continue
    c=coverage[a];types={t for aa,t,_ in issues if aa==a};notes=[]
    if 'inventory_age_scope' in types:notes.append('库龄与当前库存口径冲突')
    if 'purchase_cost_unverified' in types or 'profit_purchase_cost_zero' in types:notes.append('采购成本零/空')
    if 'profit_inbound_cost_zero' in types:notes.append('头程成本零')
    if 'profit_no_records' in types:notes.append('利润记录未返回')
    if 'ad_products_no_records' in types:notes.append('广告商品记录未返回')
    lines.append('| '+a+' | '+(x.get('name') or '').replace('|',' ')+' | '+str(c['inventory'])+' | '+str(c['sales_daily'])+' | '+str(c['profit'])+' | '+str(c['ad_products'])+' | '+'；'.join(notes)+' |')
lines+=['','## 需要你协助的资料','','1. 对照上表补真实采购单价、头程单价和币种；有成本资料但ERP显示零的，请确认本地SKU配对及成本核算配置。','2. 对库龄冲突款，导出同一日期Amazon FBA库存库龄/库存报告，保留MSKU、FNSKU、仓库/国家及报告日期。','3. 提供两款上衣B0EXAMPLE20、B0EXAMPLE21的近期差评正文；无人机配件补型号兼容说明与退货原因详情。','4. 说明清货期限、允许测试损失总额、是否继续补货，以及优先保利润还是现金回收。','5. 若已有促销或竞品监控但本次无记录，请提供后台对应记录，便于核查接口关联。','','## 数据库查询入口','','- v_inventory_age_details：库存、共享组、库龄、成本原值。','- v_enriched_sales_daily：分站点ASIN日销量、流量和购物车占比。','- v_profit_cost_details：费用和成本，保留查询区间与原始月度字段。','- v_enriched_ad_products / v_enriched_keywords / v_enriched_targets / v_enriched_search_terms：广告明细。','- v_enriched_returns：退货数量、主要原因保存在source_json。','- mcp_queries：每次请求范围、返回数量、空结果。','- data_quality_issues：每条待核实问题。','','本次仅补充数据，没有修改广告、售价、库存或建立定时同步。']
(root/'outputs/37款数据补齐与协助清单.md').write_text('\n'.join(lines),encoding='utf-8')
print(j({'batch':batch,'counts':dict(counts),'issues':len(set(issues)),'asins_cost_zero':len({a for a,t,d in issues if 'cost' in t}),'age_conflict_asins':len({a for a,t,d in issues if t=='inventory_age_scope'})}))
