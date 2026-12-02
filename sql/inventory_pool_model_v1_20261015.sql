-- User-confirmed identity model. No stock quantities inferred from marketplace availability.
CREATE TABLE inventory_networks (
 network_code VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 description VARCHAR(255) NOT NULL,
 PRIMARY KEY(network_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO inventory_networks VALUES ('UK','Physical UK inventory network; excludes remote destination availability'),('EU','Verified shared EU inventory network; marketplace membership alone is not evidence');
CREATE TABLE inventory_pools (
 seller_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 network_code VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 fnsku VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 verification_status ENUM('provisional','verified','disputed') NOT NULL DEFAULT 'provisional',
 verification_evidence TEXT NULL,
 verified_at DATETIME NULL,
 owner_role VARCHAR(120) NOT NULL DEFAULT 'Codex',
 next_action TEXT NOT NULL,
 review_condition TEXT NOT NULL,
 resolution_status ENUM('open','closed') NOT NULL DEFAULT 'open',
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(seller_id,network_code,fnsku),
 FOREIGN KEY(network_code) REFERENCES inventory_networks(network_code),
 CONSTRAINT chk_pool_identity CHECK(seller_id<>'' AND fnsku<>''),
 CONSTRAINT chk_pool_verified_evidence CHECK(verification_status<>'verified' OR (verification_evidence IS NOT NULL AND CHAR_LENGTH(verification_evidence)>0 AND verified_at IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='Clearance target identity: seller + actual physical inventory network + FNSKU';
CREATE TABLE inventory_pool_listing_links (
 seller_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 network_code VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 fnsku VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 marketplace_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 seller_sku VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin NOT NULL,
 link_status ENUM('provisional','verified','rejected') NOT NULL DEFAULT 'provisional',
 fulfillment_route ENUM('local','eu_cross_border','remote','unknown') NOT NULL DEFAULT 'unknown',
 evidence TEXT NULL,
 verified_at DATETIME NULL,
 selected_for_clearance BOOLEAN NOT NULL DEFAULT FALSE,
 selection_reason TEXT NULL,
 PRIMARY KEY(seller_id,network_code,fnsku,marketplace_id,seller_sku),
 FOREIGN KEY(seller_id,network_code,fnsku) REFERENCES inventory_pools(seller_id,network_code,fnsku),
 FOREIGN KEY(seller_id,marketplace_id,seller_sku) REFERENCES amazon_listings(seller_id,marketplace_id,seller_sku),
 CONSTRAINT chk_link_verified_evidence CHECK(link_status<>'verified' OR (evidence IS NOT NULL AND CHAR_LENGTH(evidence)>0 AND verified_at IS NOT NULL AND fulfillment_route<>'unknown')),
 CONSTRAINT chk_clearance_link_verified CHECK(selected_for_clearance=FALSE OR (link_status='verified' AND selection_reason IS NOT NULL AND CHAR_LENGTH(selection_reason)>0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='Sales routes for a pool; joins must not multiply pool quantities';
CREATE TABLE inventory_pool_snapshots (
 seller_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 network_code VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 fnsku VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 observed_at DATETIME(6) NOT NULL,
 source_system VARCHAR(40) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 source_record_key VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 fulfillable_quantity INT UNSIGNED NULL,
 reserved_quantity INT UNSIGNED NULL,
 unfulfillable_quantity INT UNSIGNED NULL,
 inbound_quantity INT UNSIGNED NULL,
 item_condition VARCHAR(40) NULL,
 quantity_scope ENUM('physical_pool_total','marketplace_availability','unknown') NOT NULL,
 verification_status ENUM('provisional','verified','disputed') NOT NULL DEFAULT 'provisional',
 evidence TEXT NOT NULL,
 collected_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(seller_id,network_code,fnsku,observed_at,source_system,source_record_key),
 FOREIGN KEY(seller_id,network_code,fnsku) REFERENCES inventory_pools(seller_id,network_code,fnsku),
 CONSTRAINT chk_snapshot_verified_scope CHECK(verification_status<>'verified' OR (quantity_scope='physical_pool_total' AND CHAR_LENGTH(evidence)>0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='Independent source observations; choose one reconciled snapshot, never sum competing sources';
CREATE TABLE inventory_model_rules (
 rule_key VARCHAR(80) NOT NULL PRIMARY KEY,
 accepted_on DATE NOT NULL,
 rule_payload JSON NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO inventory_model_rules VALUES('inventory_pool_identity_v1','2026-10-15',
JSON_OBJECT('unique_key',JSON_ARRAY('seller_id','network_code','fnsku'),'listing_key',JSON_ARRAY('seller_id','marketplace_id','seller_sku'),'clearance_target','inventory_pool','sales_action_target','listing','remote_fulfillment','link destination listing to physical source pool; no copied stock','pool_population_status','pending verification','legacy_269_groups','unverified source groups, not confirmed pool count'));
SELECT TABLE_NAME,INDEX_NAME,GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) index_columns FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('inventory_pools','inventory_pool_listing_links','inventory_pool_snapshots') AND INDEX_NAME='PRIMARY' GROUP BY TABLE_NAME,INDEX_NAME;
SELECT TABLE_NAME,CONSTRAINT_NAME,CONSTRAINT_TYPE FROM information_schema.TABLE_CONSTRAINTS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('inventory_pools','inventory_pool_listing_links','inventory_pool_snapshots') ORDER BY TABLE_NAME,CONSTRAINT_TYPE,CONSTRAINT_NAME;
SELECT COUNT(*) pools FROM inventory_pools;
SELECT COUNT(*) links FROM inventory_pool_listing_links;
SELECT COUNT(*) snapshots FROM inventory_pool_snapshots;
SELECT COUNT(*) rules FROM inventory_model_rules;

