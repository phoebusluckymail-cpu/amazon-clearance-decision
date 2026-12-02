CREATE TABLE amazon_listings (
 seller_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 marketplace_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 seller_sku VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin NOT NULL,
 asin CHAR(10) NOT NULL,
 PRIMARY KEY(seller_id,marketplace_id,seller_sku),
 KEY idx_amazon_listing_asin(asin)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO amazon_listings SELECT JSON_UNQUOTE(JSON_EXTRACT(s.source_json,'$.seller_string_id')),JSON_UNQUOTE(JSON_EXTRACT(s.source_json,'$.marketplace_string_id')),l.msku,l.asin FROM listings l JOIN shops s ON s.sid=l.sid;
CREATE TABLE amazon_listing_sources (
 source_system VARCHAR(40) NOT NULL,
 source_listing_id BIGINT NOT NULL,
 seller_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 marketplace_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 seller_sku VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin NOT NULL,
 PRIMARY KEY(source_system,source_listing_id),
 FOREIGN KEY(seller_id,marketplace_id,seller_sku) REFERENCES amazon_listings(seller_id,marketplace_id,seller_sku),
 FOREIGN KEY(source_listing_id) REFERENCES listings(source_listing_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO amazon_listing_sources SELECT 'lingxing',l.source_listing_id,JSON_UNQUOTE(JSON_EXTRACT(s.source_json,'$.seller_string_id')),JSON_UNQUOTE(JSON_EXTRACT(s.source_json,'$.marketplace_string_id')),l.msku FROM listings l JOIN shops s ON s.sid=l.sid;
CREATE OR REPLACE VIEW v_amazon_listing_catalog AS SELECT k.seller_id,k.marketplace_id,k.seller_sku,c.* FROM amazon_listing_sources k JOIN v_listing_catalog c ON c.source_listing_id=k.source_listing_id WHERE k.source_system='lingxing';
CREATE OR REPLACE VIEW v_amazon_listing_records AS SELECT k.seller_id,k.marketplace_id,k.seller_sku,r.* FROM amazon_listing_sources k JOIN v_listing_records r ON r.source_listing_id=k.source_listing_id WHERE k.source_system='lingxing';
CREATE OR REPLACE VIEW v_amazon_listing_work_items AS SELECT k.seller_id,k.marketplace_id,k.seller_sku,t.* FROM amazon_listing_sources k JOIN listing_work_items t ON t.source_listing_id=k.source_listing_id WHERE k.source_system='lingxing';
CREATE OR REPLACE VIEW v_amazon_listing_observations AS SELECT k.seller_id,k.marketplace_id,k.seller_sku,t.* FROM amazon_listing_sources k JOIN listing_observations t ON t.source_listing_id=k.source_listing_id WHERE k.source_system='lingxing';
SELECT COUNT(*) canonical_listings FROM amazon_listings;
SELECT COUNT(*) source_mappings FROM amazon_listing_sources;
SELECT COUNT(*) orphan_listings FROM listings l LEFT JOIN amazon_listing_sources s ON s.source_system='lingxing' AND s.source_listing_id=l.source_listing_id WHERE s.source_listing_id IS NULL;
SELECT COUNT(*) mapped_records FROM v_amazon_listing_records;
