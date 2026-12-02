SET SESSION TRANSACTION READ ONLY;
START TRANSACTION WITH CONSISTENT SNAPSHOT;
SELECT 'server' AS section;
SELECT DATABASE() AS db,VERSION() AS version,NOW() AS server_now,UTC_TIMESTAMP() AS utc_now,TIMESTAMPDIFF(MINUTE,UTC_TIMESTAMP(),NOW()) AS utc_offset_minutes,@@session.time_zone AS session_tz;
SELECT 'table_sizes_estimates' AS section;
SELECT TABLE_NAME,TABLE_TYPE,ENGINE,TABLE_ROWS AS estimated_rows,DATA_LENGTH,INDEX_LENGTH FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_TYPE,TABLE_NAME;
SELECT 'exact_counts' AS section;
SELECT 'ad_campaign_periods' AS table_name,COUNT(*) AS exact_rows FROM ad_campaign_periods
UNION ALL
SELECT 'ad_campaign_snapshots' AS table_name,COUNT(*) AS exact_rows FROM ad_campaign_snapshots
UNION ALL
SELECT 'ad_product_daily' AS table_name,COUNT(*) AS exact_rows FROM ad_product_daily
UNION ALL
SELECT 'ad_search_term_daily' AS table_name,COUNT(*) AS exact_rows FROM ad_search_term_daily
UNION ALL
SELECT 'categories' AS table_name,COUNT(*) AS exact_rows FROM categories
UNION ALL
SELECT 'data_quality_issues' AS table_name,COUNT(*) AS exact_rows FROM data_quality_issues
UNION ALL
SELECT 'inventory_snapshots' AS table_name,COUNT(*) AS exact_rows FROM inventory_snapshots
UNION ALL
SELECT 'listings' AS table_name,COUNT(*) AS exact_rows FROM listings
UNION ALL
SELECT 'mcp_queries' AS table_name,COUNT(*) AS exact_rows FROM mcp_queries
UNION ALL
SELECT 'mcp_records' AS table_name,COUNT(*) AS exact_rows FROM mcp_records
UNION ALL
SELECT 'products' AS table_name,COUNT(*) AS exact_rows FROM products
UNION ALL
SELECT 'sales_daily' AS table_name,COUNT(*) AS exact_rows FROM sales_daily
UNION ALL
SELECT 'sales_periods' AS table_name,COUNT(*) AS exact_rows FROM sales_periods
UNION ALL
SELECT 'schema_versions' AS table_name,COUNT(*) AS exact_rows FROM schema_versions
UNION ALL
SELECT 'shops' AS table_name,COUNT(*) AS exact_rows FROM shops
UNION ALL
SELECT 'sync_runs' AS table_name,COUNT(*) AS exact_rows FROM sync_runs
UNION ALL
SELECT 'v_enriched_ad_products' AS table_name,COUNT(*) AS exact_rows FROM v_enriched_ad_products
UNION ALL
SELECT 'v_enriched_keywords' AS table_name,COUNT(*) AS exact_rows FROM v_enriched_keywords
UNION ALL
SELECT 'v_enriched_returns' AS table_name,COUNT(*) AS exact_rows FROM v_enriched_returns
UNION ALL
SELECT 'v_enriched_sales_daily' AS table_name,COUNT(*) AS exact_rows FROM v_enriched_sales_daily
UNION ALL
SELECT 'v_enriched_search_terms' AS table_name,COUNT(*) AS exact_rows FROM v_enriched_search_terms
UNION ALL
SELECT 'v_enriched_targets' AS table_name,COUNT(*) AS exact_rows FROM v_enriched_targets
UNION ALL
SELECT 'v_inventory_age_details' AS table_name,COUNT(*) AS exact_rows FROM v_inventory_age_details
UNION ALL
SELECT 'v_product_catalog' AS table_name,COUNT(*) AS exact_rows FROM v_product_catalog
UNION ALL
SELECT 'v_profit_cost_details' AS table_name,COUNT(*) AS exact_rows FROM v_profit_cost_details
UNION ALL
SELECT 'v_slow_stock' AS table_name,COUNT(*) AS exact_rows FROM v_slow_stock;
SELECT 'sync_runs' AS section;
SELECT id,source,status,started_at,completed_at FROM sync_runs ORDER BY id DESC LIMIT 20;
SELECT 'schema_versions' AS section;
SELECT version,applied_at FROM schema_versions;
SELECT 'query_coverage' AS section;
SELECT data_kind,status,COUNT(*) AS queries,COUNT(DISTINCT requested_asin) AS requested_asins,COUNT(DISTINCT requested_sid) AS requested_shops,MIN(query_start) AS start_date,MAX(query_end) AS end_date,SUM(returned_rows) AS returned_rows,MIN(retrieved_at) AS first_retrieved,MAX(retrieved_at) AS last_retrieved,SUM(CASE WHEN reported_total>returned_rows THEN 1 ELSE 0 END) AS queries_total_exceeds_returned FROM mcp_queries GROUP BY data_kind,status ORDER BY data_kind,status;
SELECT 'record_coverage' AS section;
SELECT data_kind,COUNT(*) AS rows_count,COUNT(DISTINCT asin) AS asins,COUNT(DISTINCT sid) AS shops,COUNT(DISTINCT profile_id) AS profiles,MIN(query_start) AS start_date,MAX(query_end) AS end_date,MIN(report_date) AS first_report,MAX(report_date) AS last_report,COUNT(DISTINCT report_date) AS report_days,GROUP_CONCAT(DISTINCT currency ORDER BY currency) AS currencies,SUM(asin IS NULL) AS null_asin_rows,SUM(currency IS NULL) AS null_currency_rows FROM mcp_records GROUP BY data_kind ORDER BY data_kind;
SELECT 'snapshots_periods' AS section;
SELECT 'listings' AS source,COUNT(*) AS rows_count,COUNT(DISTINCT asin) AS asins,MIN(snapshot_date) AS first_date,MAX(snapshot_date) AS last_date FROM listings
UNION ALL SELECT 'inventory_snapshots',COUNT(*),COUNT(DISTINCT asin),MIN(snapshot_date),MAX(snapshot_date) FROM inventory_snapshots
UNION ALL SELECT 'sales_periods',COUNT(*),COUNT(DISTINCT asin),MIN(period_start),MAX(period_end) FROM sales_periods
UNION ALL SELECT 'ad_campaign_periods',COUNT(*),COUNT(DISTINCT filter_asin),MIN(period_start),MAX(period_end) FROM ad_campaign_periods
UNION ALL SELECT 'ad_campaign_snapshots',COUNT(*),NULL,MIN(snapshot_date),MAX(snapshot_date) FROM ad_campaign_snapshots;
SELECT 'shops_by_country' AS section;
SELECT s.country_code,COUNT(DISTINCT s.sid) AS registered_shops,COUNT(DISTINCT l.sid) AS shops_with_listings,COUNT(l.source_listing_id) AS listings,COUNT(DISTINCT l.asin) AS asins,GROUP_CONCAT(DISTINCT l.currency ORDER BY l.currency) AS currencies FROM shops s LEFT JOIN listings l ON s.sid=l.sid GROUP BY s.country_code ORDER BY s.country_code;
SELECT 'quality_issues' AS section;
SELECT issue_type,resolved,COUNT(*) AS issues,COUNT(DISTINCT asin) AS asins FROM data_quality_issues GROUP BY issue_type,resolved;
SELECT 'integrity' AS section;
SELECT 'listing_missing_shop' AS check_name,COUNT(*) AS rows_count FROM listings l LEFT JOIN shops s ON l.sid=s.sid WHERE s.sid IS NULL
UNION ALL SELECT 'listing_missing_product',COUNT(*) FROM listings l LEFT JOIN products p ON l.asin=p.asin WHERE p.asin IS NULL
UNION ALL SELECT 'product_missing_category',COUNT(*) FROM products p LEFT JOIN categories c ON p.category_id=c.id WHERE c.id IS NULL
UNION ALL SELECT 'record_missing_query',COUNT(*) FROM mcp_records r LEFT JOIN mcp_queries q ON r.query_hash=q.query_hash WHERE q.query_hash IS NULL
UNION ALL SELECT 'inventory_shared_stock_unverified',COUNT(*) FROM inventory_snapshots WHERE shared_stock_verified=0
UNION ALL SELECT 'inventory_null_quantity',COUNT(*) FROM inventory_snapshots WHERE fba_sellable IS NULL;
SELECT 'listing_duplicates' AS section;
SELECT COUNT(*) AS duplicate_identity_groups FROM (SELECT sid,asin,msku,COUNT(*) AS n FROM listings GROUP BY sid,asin,msku HAVING COUNT(*)>1) d;
SELECT 'inventory_scope' AS section;
SELECT scope,snapshot_date,shared_stock_verified,COUNT(*) AS rows_count,COUNT(DISTINCT asin) AS asins FROM inventory_snapshots GROUP BY scope,snapshot_date,shared_stock_verified;
SELECT 'sales_period_scope' AS section;
SELECT scope,period_start,period_end,currency,COUNT(*) AS rows_count FROM sales_periods GROUP BY scope,period_start,period_end,currency;
SELECT 'view_definitions' AS section;
SELECT TABLE_NAME,VIEW_DEFINITION FROM information_schema.VIEWS WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_NAME;
COMMIT;
