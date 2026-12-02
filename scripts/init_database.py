import json, pathlib, subprocess, os
root=pathlib.Path(__file__).resolve().parent.parent
data=json.loads((root/'work/database-seed.json').read_text(encoding='utf-8'))
def text(v):
    if v is None:return 'NULL'
    return "CONVERT(0x"+str(v).encode('utf-8').hex()+" USING utf8mb4)" if str(v) else "''"
def js(v):return text(json.dumps(v,ensure_ascii=False))
ddl='''CREATE DATABASE IF NOT EXISTS lingxing_analytics CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE lingxing_analytics;
CREATE TABLE IF NOT EXISTS schema_versions(version INT PRIMARY KEY, applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS sync_runs(id BIGINT AUTO_INCREMENT PRIMARY KEY, source VARCHAR(80) NOT NULL, status VARCHAR(30) NOT NULL, started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, completed_at TIMESTAMP NULL, note TEXT);
CREATE TABLE IF NOT EXISTS categories(id INT AUTO_INCREMENT PRIMARY KEY, category_name VARCHAR(80) NOT NULL, subcategory_name VARCHAR(100) NOT NULL, UNIQUE KEY(category_name,subcategory_name));
CREATE TABLE IF NOT EXISTS products(asin CHAR(10) PRIMARY KEY, product_name TEXT, category_id INT, original_type TEXT, classification_basis VARCHAR(100), source_json JSON NOT NULL, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, FOREIGN KEY(category_id) REFERENCES categories(id));
CREATE TABLE IF NOT EXISTS shops(sid BIGINT PRIMARY KEY, shop_name VARCHAR(120) NOT NULL, country_code VARCHAR(10), profile_id VARCHAR(40), source_json JSON NOT NULL);
CREATE TABLE IF NOT EXISTS listings(source_listing_id BIGINT PRIMARY KEY, sid BIGINT NOT NULL, asin CHAR(10) NOT NULL, msku VARCHAR(255) NOT NULL, currency CHAR(3), listed_price DECIMAL(18,4), status_text VARCHAR(40), fulfillment VARCHAR(20), snapshot_date DATE NOT NULL, source_json JSON NOT NULL, INDEX(sid,asin), INDEX(asin), FOREIGN KEY(sid) REFERENCES shops(sid), FOREIGN KEY(asin) REFERENCES products(asin));
CREATE TABLE IF NOT EXISTS inventory_snapshots(asin CHAR(10) NOT NULL, snapshot_date DATE NOT NULL, scope VARCHAR(50) NOT NULL, fba_sellable INT, shared_stock_verified BOOLEAN NOT NULL DEFAULT FALSE, source_json JSON NOT NULL, PRIMARY KEY(asin,snapshot_date,scope), FOREIGN KEY(asin) REFERENCES products(asin));
CREATE TABLE IF NOT EXISTS sales_periods(asin CHAR(10) NOT NULL, period_start DATE NOT NULL, period_end DATE NOT NULL, scope VARCHAR(50) NOT NULL, currency CHAR(3) NOT NULL, units INT, orders INT, net_sales DECIMAL(18,4), source_json JSON NOT NULL, PRIMARY KEY(asin,period_start,period_end,scope,currency), FOREIGN KEY(asin) REFERENCES products(asin));
CREATE TABLE IF NOT EXISTS ad_campaign_snapshots(profile_id VARCHAR(40) NOT NULL, campaign_id VARCHAR(40) NOT NULL, snapshot_date DATE NOT NULL, campaign_name VARCHAR(255), state VARCHAR(30), budget DECIMAL(18,4), country_code VARCHAR(10), source_json JSON NOT NULL, PRIMARY KEY(profile_id,campaign_id,snapshot_date));
CREATE TABLE IF NOT EXISTS ad_campaign_periods(profile_id VARCHAR(40) NOT NULL, campaign_id VARCHAR(40) NOT NULL, period_start DATE NOT NULL, period_end DATE NOT NULL, filter_asin CHAR(10) NOT NULL, impressions BIGINT, clicks BIGINT, spend DECIMAL(18,4), sales DECIMAL(18,4), orders INT, currency CHAR(3), source_json JSON NOT NULL, PRIMARY KEY(profile_id,campaign_id,period_start,period_end,filter_asin), FOREIGN KEY(filter_asin) REFERENCES products(asin));
CREATE TABLE IF NOT EXISTS sales_daily(sid BIGINT NOT NULL, asin CHAR(10) NOT NULL, msku VARCHAR(255) NOT NULL, report_date DATE NOT NULL, currency CHAR(3) NOT NULL, units INT, orders INT, net_sales DECIMAL(18,4), source_json JSON NOT NULL, PRIMARY KEY(sid,asin,msku,report_date,currency));
CREATE TABLE IF NOT EXISTS ad_product_daily(profile_id VARCHAR(40) NOT NULL, ad_id VARCHAR(40) NOT NULL, report_date DATE NOT NULL, asin CHAR(10), msku VARCHAR(255), campaign_id VARCHAR(40), impressions BIGINT, clicks BIGINT, spend DECIMAL(18,4), sales DECIMAL(18,4), orders INT, currency CHAR(3), source_json JSON NOT NULL, PRIMARY KEY(profile_id,ad_id,report_date));
CREATE TABLE IF NOT EXISTS ad_search_term_daily(profile_id VARCHAR(40) NOT NULL, record_id VARCHAR(80) NOT NULL, report_date DATE NOT NULL, campaign_id VARCHAR(40), query_text TEXT, impressions BIGINT, clicks BIGINT, spend DECIMAL(18,4), sales DECIMAL(18,4), orders INT, currency CHAR(3), source_json JSON NOT NULL, PRIMARY KEY(profile_id,record_id,report_date));
CREATE OR REPLACE VIEW v_product_catalog AS SELECT p.asin,p.product_name,c.category_name,c.subcategory_name,p.original_type,p.classification_basis FROM products p LEFT JOIN categories c ON p.category_id=c.id;
CREATE OR REPLACE VIEW v_slow_stock AS SELECT p.asin,p.product_name,c.category_name,c.subcategory_name,i.fba_sellable,s.units,s.orders,s.net_sales,s.currency,i.snapshot_date,s.period_start,s.period_end FROM products p JOIN categories c ON p.category_id=c.id JOIN inventory_snapshots i ON p.asin=i.asin JOIN sales_periods s ON p.asin=s.asin AND s.scope=i.scope WHERE i.fba_sellable>=30 AND s.units<=3 AND JSON_UNQUOTE(JSON_EXTRACT(p.source_json,'$.created')) < '2026-09-14';
'''
(root/'outputs/领星数据库结构.sql').write_text(ddl,encoding='utf-8')
sql=[ddl,"START TRANSACTION;","INSERT INTO sync_runs(source,status,note) VALUES ('cached_lingxing_mcp','running','2026-10-14查询快照；非实时刷新；历史配置不可还原');","SET @run_id=LAST_INSERT_ID();"]
def upsert(table,cols,vals):
    sql.append('INSERT INTO '+table+' ('+','.join(cols)+') VALUES ('+','.join(vals)+') ON DUPLICATE KEY UPDATE '+','.join(c+'=VALUES('+c+')' for c in cols)+';')
for c,sub in sorted(set((x['category'],x['sub']) for x in data['classified'])):
    upsert('categories',['category_name','subcategory_name'],[text(c),text(sub)])
for x in data['classified']:
    cat='(SELECT id FROM categories WHERE category_name='+text(x['category'])+' AND subcategory_name='+text(x['sub'])+')'
    upsert('products',['asin','product_name','category_id','original_type','classification_basis','source_json'],[text(x['asin']),text(x.get('name')),cat,text(x['type']),text('按名称与用途分类' if x.get('name') else '名称缺失待核实'),js(x)])
for x in data['profiles']:
    upsert('shops',['sid','shop_name','country_code','profile_id','source_json'],[str(x['sid']),text(x['alias']),text(x['country']),text(x['profile_id']),js(x)])
for x in data['listings']:
    upsert('listings',['source_listing_id','sid','asin','msku','currency','listed_price','status_text','fulfillment','snapshot_date','source_json'],[str(x['id']),str(x['store_id']),text(x['asin']),text(x['msku']),text(x.get('currency_symbol')),text(x.get('price')),text(x.get('status_text')),text(x.get('fulfillment_channel_type')),text('2026-10-14'),js(x)])
for x in data['perf']:
    upsert('inventory_snapshots',['asin','snapshot_date','scope','fba_sellable','source_json'],[text(x['asin']),text('2026-10-14'),text('ASIN_ALL_SHOPS'),text(x.get('afn_fulfillable_quantity')),js(x)])
    upsert('sales_periods',['asin','period_start','period_end','scope','currency','units','orders','net_sales','source_json'],[text(x['asin']),text('2026-09-14'),text('2026-10-13'),text('ASIN_ALL_SHOPS'),text('CNY'),text(x.get('volume')),text(x.get('order_items')),text(x.get('net_amount')),js(x)])
for report in data['ads']:
    start,end=report['date'].split(' - ')
    for x in report.get('data',{}).get('data',[]):
        if not x.get('campaign_id'):continue
        currency={'UK':'GBP','SE':'SEK','PL':'PLN'}.get(x.get('store_country'),'EUR')
        upsert('ad_campaign_periods',['profile_id','campaign_id','period_start','period_end','filter_asin','impressions','clicks','spend','sales','orders','currency','source_json'],[text(x['profile_id']),text(x['campaign_id']),text(start),text(end),text(report['asin']),text(x.get('impressions')),text(x.get('clicks')),text(x.get('spends')),text(x.get('sales')),text(x.get('orders')),text(currency),js(x)])
        upsert('ad_campaign_snapshots',['profile_id','campaign_id','snapshot_date','campaign_name','state','budget','country_code','source_json'],[text(x['profile_id']),text(x['campaign_id']),text('2026-10-14'),text(x.get('name')),text(x.get('state')),text(x.get('budget')),text(x.get('store_country')),js(x)])
sql+=['INSERT IGNORE INTO schema_versions(version) VALUES (1);',"UPDATE sync_runs SET status='completed',completed_at=CURRENT_TIMESTAMP WHERE id=@run_id;",'COMMIT;']
query='\n'.join(sql)
result=subprocess.run([os.environ.get("MYSQL_BIN", "mysql"),'--host=127.0.0.1','--port=3306','--user=root','--default-character-set=utf8mb4','--batch'],input=query,text=True,encoding='utf-8',capture_output=True)
print(result.stdout);print(result.stderr);raise SystemExit(result.returncode)
