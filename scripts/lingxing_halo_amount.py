#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""广告带动了多少自然流量、怎么带的：量级拆解 + 滞后结构 + 自然转化率变化。

输出：outputs/广告取数_跨ASIN_2026-10-21/35_带动多少与怎么带动.md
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


rows = [r for r in csv.DictReader(open(os.path.join(OUT, "asin_month_traffic.csv"), encoding="utf-8-sig"))
        if r.get("rdate") and r.get("asin")]
for r in rows:
    r["mkey"] = int(r["rdate"][:4]) * 12 + int(r["rdate"][5:7])

by_asin = {}
for r in rows:
    by_asin.setdefault(r["asin"], []).append(r)

# ---------- 停投事件：拆出"广告点击 / 广告订单 / 自然点击 / 自然订单" ----------
ev = []
for a, rs in by_asin.items():
    rs = sorted(rs, key=lambda x: x["mkey"])
    flags = [1 if num(x.get("clicks")) > 0 else 0 for x in rs]
    last = max((i for i, f in enumerate(flags) if f == 1), default=None)
    if last is None or last < 3 or last + 3 >= len(rs):
        continue
    t0 = rs[last]["mkey"]
    for x in rs:
        tau = x["mkey"] - t0
        if -3 <= tau <= 6:
            ev.append((tau, x))

L.append("# 广告带动了多少自然流量、怎么带的（领星 MCP，2026-10-21）\n")
L.append("## 一、停投前后：把每个月的量拆开（%d 个 ASIN 的停投事件，均值/月）\n" % len({x['asin'] for _, x in ev}))
L.append("| 相对月 | 广告点击 | 广告订单 | 自然点击 | 总销量 | **自然订单** | 自然转化率 |")
L.append("|---|---:|---:|---:|---:|---:|---:|")
for tau in range(-3, 7):
    xs = [x for t, x in ev if t == tau]
    if not xs:
        continue
    ad_clk = np.mean([num(x.get("clicks")) for x in xs])
    ad_ord = np.mean([num(x.get("ad_order_quantity_sp")) for x in xs])
    org = np.mean([max(num(x.get("nature_click")), 0) for x in xs])
    vol = np.mean([num(x.get("volume")) for x in xs])
    org_ord = max(vol - ad_ord, 0)
    L.append("| %+d | %.1f | %.2f | %.1f | %.2f | **%.2f** | %.2f%% |" % (
        tau, ad_clk, ad_ord, org, vol, org_ord, 100 * org_ord / org if org > 0 else 0))
L.append("")

# ---------- 滞后结构：广告点击 t / t-1 / t-2 对自然点击 ----------
data = [r for r in rows if r["asin"] in {x["asin"] for _, x in ev}]
data.sort(key=lambda r: (r["asin"], r["mkey"]))
recs = []
for i, r in enumerate(data):
    a = r["asin"]
    idx = {x["mkey"]: x for x in by_asin[a]}
    if r["mkey"] - 1 in idx and r["mkey"] - 2 in idx:
        recs.append((a, r["mkey"],
                     math.log1p(max(num(r.get("nature_click")), 0)),
                     math.log1p(num(r.get("clicks"))),
                     math.log1p(num(idx[r["mkey"] - 1].get("clicks"))),
                     math.log1p(num(idx[r["mkey"] - 2].get("clicks")))))
asins = sorted({r[0] for r in recs}); months = sorted({r[1] for r in recs})
ai = np.array([asins.index(r[0]) for r in recs]); mi = np.array([months.index(r[1]) for r in recs])
Y = np.array([r[2] for r in recs])
X = np.column_stack([[r[3] for r in recs], [r[4] for r in recs], [r[5] for r in recs]])


def demean(v, idx, ng, iters=4):
    out = v.astype(float).copy()
    for _ in range(iters):
        s = np.zeros(ng); c = np.zeros(ng)
        np.add.at(s, idx, out); np.add.at(c, idx, 1.0)
        out -= (s / np.maximum(c, 1))[idx]
    return out


Yd = demean(Y, ai, len(asins))
for _ in range(3):
    Yd = demean(Yd, mi, len(months))
Xd = X.copy()
for j in range(X.shape[1]):
    col = demean(X[:, j], ai, len(asins))
    for _ in range(3):
        col = demean(col, mi, len(months))
    Xd[:, j] = col
beta, *_ = np.linalg.lstsq(Xd, Yd, rcond=None)
resid = Yd - Xd @ beta
L.append("## 二、滞后结构：广告点击的影响会留多久\n")
L.append("模型：ln(1+自然点击)ₜ ~ 广告点击ₜ + 广告点击ₜ₋₁ + 广告点击ₜ₋₂（含 ASIN 与月份固定效应，n=%d）\n" % len(recs))
L.append("| 项 | 弹性 | 标准误 | 95% 区间 |")
L.append("|---|---:|---:|---|")
for j, nm in enumerate(("当月广告点击", "上月广告点击", "前两月广告点击")):
    xd = Xd[:, j]
    meat = 0.0
    for a in np.unique(ai):
        m = ai == a
        meat += float((xd[m] * resid[m]).sum()) ** 2
    se = math.sqrt(meat) / float((xd * xd).sum())
    L.append("| %s | %+.3f | %.3f | %+.3f — %+.3f |" % (nm, beta[j], se, beta[j] - 1.96 * se, beta[j] + 1.96 * se))
L.append("")
L.append("> 当月项大 = 同期就多流量；上月/前两月项仍为正 = 有**跨月延续**（排名/评论这类飞轮效应）；")
L.append("> 若只有当月项 = 广告停了流量就立刻没了，不带遗留。\n")

# ---------- 自然转化率：广告期 vs 非广告期 ----------
pairs = []
for a, rs in by_asin.items():
    ad_m = [r for r in rs if num(r.get("clicks")) > 0 and max(num(r.get("nature_click")), 0) > 0]
    no_m = [r for r in rs if num(r.get("clicks")) == 0 and max(num(r.get("nature_click")), 0) > 0]
    if ad_m and no_m:
        for grp, tag in ((ad_m, "ad"), (no_m, "no")):
            org = sum(max(num(r.get("nature_click")), 0) for r in grp)
            vol = sum(num(r.get("volume")) for r in grp)
            ad_ord = sum(num(r.get("ad_order_quantity_sp")) for r in grp)
            pairs.append((tag, org, max(vol - ad_ord, 0)))
agg = {}
for tag, org, org_ord in pairs:
    d = agg.setdefault(tag, [0.0, 0.0]); d[0] += org; d[1] += org_ord
L.append("## 三、自然流量的「转化率」有没有被广告带起来\n")
L.append("| 期间 | 自然点击 | 自然订单 | 自然转化率 |")
L.append("|---|---:|---:|---:|")
for tag, lab in (("ad", "有广告的月份"), ("no", "无广告的月份")):
    if tag in agg:
        org, org_ord = agg[tag]
        L.append("| %s | %.0f | %.0f | %.2f%% |" % (lab, org, org_ord, 100 * org_ord / org if org else 0))
L.append("")
if "ad" in agg and "no" in agg:
    ra = agg["ad"][1] / agg["ad"][0]; rn = agg["no"][1] / agg["no"][0]
    L.append("- 有广告月的自然转化率是无广告月的 **%.2f 倍**（%s）" % (
        ra / rn if rn else float("nan"),
        "说明广告期间自然流量的成交效率也更高（可能是评论/排名的累积效应）" if ra > rn else "说明广告期间自然流量更「泛」，成交效率反而低（更像纯粹的曝光增加）"))

open(os.path.join(OUT, "35_带动多少与怎么带动.md"), "w", encoding="utf-8").write("\n".join(L))
print(json.dumps({"events": len({x['asin'] for _, x in ev}), "lag_rows": len(recs),
                  "beta_cur": round(float(beta[0]), 3), "beta_lag1": round(float(beta[1]), 3),
                  "beta_lag2": round(float(beta[2]), 3)}))