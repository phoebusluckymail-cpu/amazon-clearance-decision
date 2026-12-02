# amazon-clearance-decision

> 亚马逊滞销库存的清货决策模型：把「哪些货该清、怎么清、投多少钱」从经验判断变成**可复算的规则**。
> 数据层 → 模型层 → 决策层 → 验收，四段各有独立产物。

## 这个项目解决什么问题

滞销库存压的是真金白银，但实际操作里三件事都说不清：

1. **什么算滞销**——没有统一标准，不同人判断不一样
2. **该走哪条路**——修复、激活、清货、等待、退出，五条路径靠拍脑袋选
3. **投多少、降多少**——清货要花多少广告费、降到什么价、多久能清完，没有算式

结果就是：能清的没清完，不该投的投了钱，到了季度末还是一笔糊涂账。

## 项目结构

```
sql/       数据模型（DDL）：商品、Listing、库存快照、销售周期、广告活动、日销
scripts/   数据管道与模型
docs/      方法与判断标准
```

### 数据层

- `init_database.py`：完整建库 DDL。核心表：
  - `products` / `shops` / `listings`：商品与店铺身份
  - `inventory_snapshots`：库存快照（含 `shared_stock_verified` 标记共享库存是否已核验）
  - `sales_periods` / `sales_daily`：销售周期与日序列
  - `ad_campaign_snapshots` / `ad_campaign_periods`：广告活动与周期表现
  - `schema_versions` / `sync_runs`：**批次与迁移版本**——保证可追溯、可重跑
- `import_enrichment.py`：把 JSON 种子数据导入 MySQL（幂等，按主键覆盖）

### 模型层

- `clearance_decision_v04.py`：清货决策主模型（33 KB）——给定库存、库龄、近期销量与广告表现，输出处置路径与预期
- `ad_90day_integrated_forecast.py`：90 天广告整合预测（收录、排名、费用、收益联算）
- `monthly_ad_forecast.py`：月度广告费用与收益预测
- `competitor_group_90day_forecast.py`：竞品组 90 天销量预测（用于估算类目水位）
- `competitor_sales_model_audit.py`：竞品销量模型的审计脚本（验证假设是否成立）
- `lingxing_*.py`：领星 ERP 数据拉取与分析（拆解、弹性、滞后解释、日销周期等）

### 决策与验收

- `run_clearance_v04_20261021.py`：一次完整运行的编排脚本（拉数 → 建模 → 出结论）
- `ad_evidence_update_v04.py`：把执行后的证据回写，形成「决策 → 执行 → 证据」闭环

## 方法要点（详见 `docs/`）

| 文档 | 讲了什么 |
|---|---|
| `滞销判断标准_v0.3.md` | 什么算滞销：库存、库龄、销量、周转的组合判定 |
| `ASIN库存池Listing三级口径_v1.md` | 三级口径：ASIN 看商品、库存池设清货目标（共享库存去重）、Listing 选执行入口 |
| `广告清货准入核心算法_v0.1.md` | 什么条件下才允许花钱投广告清货 |
| `三个月广告清货决策与校准算法_v0.4.md` | 三个月窗口内的清货决策与偏差校准 |
| `全流程判断标准_初版.md` | G0–G4 五道闸：核范围 → 诊断选路 → 核授权 → 核执行 → 核库存去向 |
| `实验建设与最终验收.md` | 怎么验收：证据、口径、完成率的分母问题 |

**最重要的一条设计**：库存池层不能按「同 ASIN」自动认定共享库存——欧洲多站点共享库存时，逐案例相加会把同一个池算多次。所以库存池有独立 ID，汇总时遍历唯一池 ID。

## 运行

需要一张和 `sql/` 里 DDL 一致的表结构，以及你自己的 ERP / 广告数据。

```bash
# 1) 建库（会创建 lingxing_analytics 库与全部表）
MYSQL_BIN=mysql python scripts/init_database.py

# 2) 导入种子数据（JSON → MySQL）
python scripts/import_enrichment.py

# 3) 跑一次清货决策
python scripts/run_clearance_v04_20261021.py
```

> 脚本里的 MySQL 路径已改为读环境变量 `MYSQL_BIN`（默认 `mysql`），不再硬编码本机路径。

## 关于数据（请先读）

- **所有真实 ASIN 已替换为 `B0EXAMPLE*` 占位符**，真实店铺名、账号、经营数据一概不在本仓库
- 不含任何数据库密码、API key、token；连接信息请用环境变量
- `docs/` 里的规则文档保留了完整方法论，但删去了具体客户信息

本仓库为个人技术沉淀与工程实践演示，不构成任何投资或经营建议。

## License

MIT
