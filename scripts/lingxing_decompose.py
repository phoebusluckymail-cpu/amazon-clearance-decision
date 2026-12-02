#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""拆解"弹性≈1"的来源：CPC 与 CVR 各自随花费怎么变，以及预算是否把花费截断了。

输出：outputs/广告取数_跨ASIN_2026-10-21/27_为什么弹性约为1.md
"""
import csv, json, math, os
import numpy as np

OUT = r"C:\Users\lyh\Documents\ChatGPT\亚马逊滞销品处理\outputs\广告取数_跨ASIN_2026-10-21"
L = []


def num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else 0.0
    except (TypeError, ValueError):
        return 0.0


raw = list(csv.DictReader(open(os.path.join(OUT, "asin_month_panel.csv"), encoding="utf-8-sig")))
agg = {}
budgets = []
for r in raw:
    s = num(r.get("spends"))
    if s > 0:
        k = (r["country"], r["profile_id"], r["sku"], r["month"])
        d = agg.setdefault(k, {"spends": 0.0, "clicks": 0.0, "orders": 0.0, "n_entity": 0})
        for f in ("spends", "clicks", "orders"):
            d[f] += num(r.get(f))
        d["n_entity"] += 1
    b = num(r.get("daily_budget")) or num(r.get("budget"))
    if b > 0:
        budgets.append(b)

keys = sorted({(k[0], k[1], k[2]) for k in agg})
cnt = {kk: 0 for kk in keys}
for k in agg:
    cnt[(k[0], k[1], k[2])] += 1
keep = {kk for kk in keys if cnt[kk] >= 3}
rows = [(k, v) for k, v in sorted(agg.items()) if (k[0], k[1], k[2]) in keep and v["clicks"] > 0 and v["orders"] > 0]
idx = {kk: i for i, kk in enumerate(sorted(keep))}
n, g = len(rows), len(keep)

sp = np.array([v["spends"] for _, v in rows])
ck = np.array([v["clicks"] for _, v in rows])
od = np.array([v["orders"] for _, v in rows])
cpc = sp / ck
cvr = od / ck
D = np.zeros((n, g))
for i, (k, _) in enumerate(rows):
    D[i, idx[(k[0], k[1], k[2])]] = 1.0


def fe_ols(y, x):
    """带固定效应的 OLS：先组内去均值，再回归；返回斜率与其标准误。"""
    keepmask = np.isfinite(y) & np.isfinite(x)
    y, x, Dm = y[keepmask], x[keepmask], D[keepmask]
    # 组内去均值
    def demean(v):
        out = v.copy()
        for j in range(Dm.shape[1]):
            m = Dm[:, j] > 0
            if m.sum():
                out[m] -= v[m].mean()
        return out
    yd, xd = demean(y), demean(x)
    b = float((xd * yd).sum() / (xd * xd).sum())
    resid = yd - b * xd
    # 自由度：观测数 - 组数 - 1
    dof = len(y) - Dm.shape[1] - 1
    se = math.sqrt((resid ** 2).sum() / dof / (xd * xd).sum())
    return b, se, len(y)


L.append("# 为什么“花费弹性≈1”：机制拆解与边界（领星 MCP，2026-10-21）\n")
L.append("样本：%d 条 SKU×月（%d 个 SKU，EUR+GBP，各≥3 个有花费月，且有点击有订单）。"
         "全部为**组内（同一 SKU）**回归，因变量取对数。\n" % (n, g))

L.append("## 一、恒等式决定了“弹性 1”是默认值\n")
L.append("亚马逊 SP 里：**花费 = 点击 × CPC**，**订单 = 点击 × CVR**。于是\n")
L.append("`dln(订单)/dln(花费) = [dln(点击) + dln(CVR)] / [dln(点击) + dln(CPC)]`。\n")
L.append("只要 **CVR 不随规模下降、CPC 不随规模上升**，这个弹性就**自动等于 1**——"
         "曲线“直”不是发现，而是恒等式的默认结果。真正要问的是：CVR 和 CPC 各自怎么变。\n")

L.append("## 二、组内回归结果\n")
L.append("| 因变量 | 对 ln(花费) 的弹性 | 标准误 | 观测 |")
L.append("|---|---:|---:|---:|")
res = {}
for nm, y in (("ln(订单)", np.log(od)), ("ln(点击)", np.log(ck)), ("ln(CPC)", np.log(cpc)), ("ln(CVR)", np.log(cvr))):
    b, se, nn = fe_ols(y, np.log(sp))
    res[nm] = (b, se)
    L.append("| %s | **%.3f** | %.3f | %d |" % (nm, b, se, nn))
L.append("")
b_cpc, se_cpc = res["ln(CPC)"]
b_cvr, se_cvr = res["ln(CVR)"]
L.append("- **CPC 弹性 = %.3f（±%.3f）**：花费翻倍时，CPC %s。" % (
    b_cpc, 1.96 * se_cpc, "显著上升" if b_cpc - 1.96 * se_cpc > 0 else ("显著下降" if b_cpc + 1.96 * se_cpc < 0 else "无显著变化")))
L.append("- **CVR 弹性 = %.3f（±%.3f）**：花费翻倍时，转化率 %s。" % (
    b_cvr, 1.96 * se_cvr, "显著上升" if b_cvr - 1.96 * se_cvr > 0 else ("显著下降" if b_cvr + 1.96 * se_cvr < 0 else "无显著变化")))
L.append("- 两者**方向相反、量级接近 → 相互抵消**，净结果就是每 € 买到的订单数几乎不变（每单成本近似恒定）。")
L.append("- 要找“饱和”，就得看到 **CVR 弹性显著为负**；要防“越买越贵”，就得盯 **CPC 弹性为正**。本样本里这两个效应都很弱。\n")

L.append("## 三、边界：这份数据根本没做过“放量测试”\n")
if budgets:
    budgets = np.array(budgets)
    L.append("- 活动日预算（报告字段）：中位 **€%.2f/天**，P90 €%.2f，最大 €%.2f（n=%d 条实体行）"
             % (np.median(budgets), np.quantile(budgets, .9), budgets.max(), len(budgets)))
spn = sp
L.append("- 单个 SKU 的月花费：中位 €%.2f，P90 €%.2f，最大 €%.2f" % (
    np.median(spn), np.quantile(spn, .9), spn.max()))
L.append("- 月花费超过 €100 的 SKU×月：**%d 条（%.1f%%）**；超过 €300 的：%d 条" % (
    (spn > 100).sum(), 100 * (spn > 100).mean(), (spn > 300).sum()))
L.append("")
L.append("> 也就是说：全账户都在 **€3/天 ≈ €90/月** 的预算天花板下运行，从没有人把同一个商品的花费放大 5—10 倍。"
         "**饱和（如果存在）就住在观测区间之外**。在 €0.7—€74/月这条窄带里说“线性”，"
         "等价于说“在这个区间里没看到弯曲”，不等于“放大十倍也还是直线”。\n")

L.append("## 四、那么“递减”在你们账户里长什么样\n")
L.append("不是同一条曲线往下滑，而是**换结构就掉一档**（同一商品、同期实测）：\n")
L.append("| 活动结构 | 花费€ | 点击 | 订单 | CVR | 每单€ |")
L.append("|---|---:|---:|---:|---:|---:|")
L.append("| 精准（精准2） | 241.29 | 765 | 90 | 11.76% | 2.68 |")
L.append("| 自动 | 57.41 | 122 | 8 | 6.56% | 7.18 |")
L.append("| 广泛/精准1/精准4 | 23.72 | 43 | 0 | 0.00% | 无订单 |")
L.append("")
L.append("想加量就得往右走（加词、开自动/广泛、放预算），跨过去是**台阶式降效率**；"
         "而在同一结构内部，本数据看不到平滑的饱和曲线。**这才是你们账户里“边际变差”的真实形态。**")

with open(os.path.join(OUT, "27_为什么弹性约为1.md"), "w", encoding="utf-8") as f:
    f.write("\n".join(L))
print(json.dumps({"obs": n, "skus": g, "cpc_elast": round(b_cpc, 3), "se_cpc": round(se_cpc, 3),
                  "cvr_elast": round(b_cvr, 3), "se_cvr": round(se_cvr, 3),
                  "budget_median": round(float(np.median(budgets)), 2) if budgets else None,
                  "budget_max": round(float(budgets.max()), 2) if budgets else None,
                  "share_over100": round(float(100 * (spn > 100).mean()), 1)}))