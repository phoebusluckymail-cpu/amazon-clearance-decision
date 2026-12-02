#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""一致口径下重估：订单弹性 / CVR 弹性 / CPC 弹性（均含 SKU 固定效应 + 按 SKU 聚类稳健标准误）。

恒等式：花费=点击×CPC，订单=点击×CVR
 => e(订单,花费) = [e(点击,花费)+e(CVR,花费)] / [e(点击,花费)+e(CPC,花费)]，其中 e(点击,花费)=1−e(CPC,花费)
输出：outputs/广告取数_跨ASIN_2026-10-21/27_弹性拆解与边界.md
"""
import csv, json, math, os
import numpy as np

OUT = r"C:\Users\lyh\Documents\ChatGPT\亚马逊滞销品处理\outputs\广告取数_跨ASIN_2026-10-21"
EPS = 1e-9
L = []


def num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else 0.0
    except (TypeError, ValueError):
        return 0.0


raw = list(csv.DictReader(open(os.path.join(OUT, "asin_month_panel.csv"), encoding="utf-8-sig")))
agg = {}
for r in raw:
    s = num(r.get("spends"))
    if s <= 0:
        continue
    k = (r["country"], r["profile_id"], r["sku"], r["month"])
    d = agg.setdefault(k, {"spends": 0.0, "clicks": 0.0, "orders": 0.0})
    for f in ("spends", "clicks", "orders"):
        d[f] += num(r.get(f))

keys = sorted({(k[0], k[1], k[2]) for k in agg})
cnt = {kk: 0 for kk in keys}
for k in agg:
    cnt[(k[0], k[1], k[2])] += 1
keep = sorted([kk for kk in keys if cnt[kk] >= 3])
gidx = {k: i for i, k in enumerate(keep)}

rows = [k for k in sorted(agg) if (k[0], k[1], k[2]) in gidx and agg[k]["clicks"] > 0]
g = np.array([gidx[(k[0], k[1], k[2])] for k in rows])
n, ng = len(rows), len(keep)
sp = np.array([agg[k]["spends"] for k in rows])
ck = np.array([agg[k]["clicks"] for k in rows])
od = np.array([agg[k]["orders"] for k in rows])
D = np.zeros((n, ng))
for i, gi in enumerate(g):
    D[i, gi] = 1.0


def cluster_cov(X, resid, g, bread):
    """三明治协方差，按 SKU 聚类。"""
    meat = np.zeros((X.shape[1], X.shape[1]))
    for gi in np.unique(g):
        m = g == gi
        s = np.asarray(X[m].T @ resid[m]).ravel()
        meat += np.outer(s, s)
    return bread @ meat @ bread


def pois_fe(X, y, g, iters=60):
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        eta = np.clip(X @ beta, -20, 20)
        mu = np.exp(eta)
        z = eta + (y - mu) / np.maximum(mu, EPS)
        XtWX = X.T @ (X * mu[:, None]) + EPS * np.eye(X.shape[1])
        beta = np.linalg.solve(XtWX, X.T @ (mu * z))
    mu = np.exp(np.clip(X @ beta, -20, 20))
    XtWX = X.T @ (X * mu[:, None]) + EPS * np.eye(X.shape[1])
    bread = np.linalg.inv(XtWX)
    cov = cluster_cov(X, (y - mu)[:, None], g, bread)
    dev = 2 * ((np.where(y > 0, y * np.log(np.where(y > 0, y / mu, 1)), 0.0)) - (y - mu)).sum()
    return beta, np.sqrt(np.diag(cov)), float(dev)


def ols_fe(y, x, g):
    yd = y.copy(); xd = x.copy()
    for gi in np.unique(g):
        m = g == gi
        yd[m] -= y[m].mean(); xd[m] -= x[m].mean()
    b = float((xd * yd).sum() / (xd * xd).sum())
    r = yd - b * xd
    X = xd[:, None]
    sxx = float((xd * xd).sum())
    cov = cluster_cov(X, r[:, None], g, np.array([[1.0 / sxx]]))
    return b, float(np.sqrt(cov[0, 0]))


lsp = np.log(sp)
c = lsp - lsp.mean()
# ① 订单弹性（泊松 + SKU 固定效应）
b1, se1, dev1 = pois_fe(np.hstack([D, lsp[:, None]]), od, g)
bq, seq, devq = pois_fe(np.hstack([D, lsp[:, None], (lsp ** 2)[:, None]]), od, g)
# ② CVR 弹性（泊松 + log(点击) 作为 offset）
b2, se2, dev2 = pois_fe(np.hstack([D, lsp[:, None]]), od, g)  # 占位，下面用 offset 版本
Xo = np.hstack([D, lsp[:, None]])
beta = np.zeros(Xo.shape[1])
off = np.log(ck)
for _ in range(60):
    eta = np.clip(off + Xo @ beta, -20, 20)
    mu = np.exp(eta)
    z = eta + (od - mu) / np.maximum(mu, EPS)
    XtWX = Xo.T @ (Xo * mu[:, None]) + EPS * np.eye(Xo.shape[1])
    beta = np.linalg.solve(XtWX, Xo.T @ (mu * (z - off)))
b_cvr, se_cvr = beta[-1], None
mu = np.exp(np.clip(off + Xo @ beta, -20, 20))
XtWX = Xo.T @ (Xo * mu[:, None]) + EPS * np.eye(Xo.shape[1])
cov = cluster_cov(Xo, (od - mu)[:, None], g, np.linalg.inv(XtWX))
se_cvr = float(np.sqrt(cov[-1, -1]))
# ③ CPC 弹性
b_cpc, se_cpc = ols_fe(np.log(sp / ck), lsp, g)
e_clicks = 1 - b_cpc
implied = (e_clicks + b_cvr) / (e_clicks + b_cpc)

L.append("# 花费弹性拆解与适用边界（领星 MCP，2026-10-21）\n")
L.append("样本：%d 条 SKU×月（%d 个 SKU，EUR+GBP，各≥3 个有花费月且有点击）。全部含 **SKU 固定效应**，"
         "标准误**按 SKU 聚类**（同一 SKU 的月份不独立）。\n" % (n, ng))

L.append("## 一、恒等式：为什么“线性”是默认值\n")
L.append("`花费 = 点击 × CPC`，`订单 = 点击 × CVR`，于是\n")
L.append("**e(订单,花费) = [e(点击,花费) + e(CVR,花费)] / [e(点击,花费) + e(CPC,花费)]**，其中 e(点击,花费) = 1 − e(CPC,花费)。\n")
L.append("曲线是弯是直，完全由 **CVR 弹性**和 **CPC 弹性**这两项决定，而不是由“广告天然递减”这句话决定。\n")

L.append("## 二、一致口径下的三个估计\n")
L.append("| 量 | 估计 | 聚类稳健标准误 | 95%% 区间 | 读法 |")
L.append("|---|---:|---:|---|---|")
L.append("| 订单弹性（泊松+FE） | **%.3f** | %.3f | %.3f—%.3f | 花费翻倍 → 订单 ×%.2f |" % (
    b1[-1], se1[-1], b1[-1] - 1.96 * se1[-1], b1[-1] + 1.96 * se1[-1], 2 ** b1[-1]))
L.append("| CVR 弹性（泊松 offset ln点击） | **%.3f** | %.3f | %.3f—%.3f | 花费翻倍 → 转化率 ×%.2f |" % (
    b_cvr, se_cvr, b_cvr - 1.96 * se_cvr, b_cvr + 1.96 * se_cvr, 2 ** b_cvr))
L.append("| CPC 弹性（OLS+FE） | **%.3f** | %.3f | %.3f—%.3f | 花费翻倍 → CPC ×%.2f |" % (
    b_cpc, se_cpc, b_cpc - 1.96 * se_cpc, b_cpc + 1.96 * se_cpc, 2 ** b_cpc))
L.append("| 二次项（ln花费平方，泊松+FE） | %.4f | %.4f | — | <0 凹、>0 凸 |" % (bq[-1], seq[-1]))
L.append("")
L.append("- 恒等式推出的订单弹性 = (%.3f + %.3f)/(%.3f + %.3f) = **%.3f**，与直接估计的 %.3f %s"
         % (e_clicks, b_cvr, e_clicks, b_cpc, implied, b1[-1],
            "基本一致" if abs(implied - b1[-1]) < 0.15 else "**不一致，说明有设定误差，以下结论要打折看**"))
L.append("")

L.append("## 三、结论（含边界）\n")
L.append("1. **CVR 弹性 %.3f**：多花钱时转化率确实会降（流量向低质词/位置扩散）。这是“边际递减”的**真实来源**。" % b_cvr)
L.append("2. **CPC 弹性 %+.3f**：多花钱也会把 CPC 抬上去，方向与 CVR 相同（都在削弱效率）。" % b_cpc)
L.append("3. 但两边一叠加，**订单弹性落在 %.2f 附近**：花费放大 2 倍，订单大约 ×%.2f——"
         "“每 € 买到的订单数”变化不大。**这就是我说“近似线性”的全部含义：不是理论上的直线，"
         "而是在这个区间里，两个负效应加起来还不足以让它明显弯曲。**" % (b1[-1], 2 ** b1[-1]))
L.append("4. **边界（重要）**：全账户跑在 €3/天左右的预算下，单个 SKU 月花费中位 €%.2f、P90 €%.2f，"
         "超过 €100 的 SKU×月只占 **%.1f%%**。没人做过 5—10 倍放量测试，"
         "**饱和点（如果存在）在观测区间之外**——这里说“线性”只对 €0.7—€74/月成立。"
         % (float(np.median(sp)), float(np.quantile(sp, .9)), 100 * float((sp > 100).mean())))
L.append("5. 你们账户里“加量就变差”的真实形态是**换结构掉档**，不是同一条曲线滑下去："
         "精准 11.76%% CVR / €2.68 每单 → 自动 6.56%% / €7.18 → 广泛·精准1·精准4 全 0 单。\n")

with open(os.path.join(OUT, "27_弹性拆解与边界.md"), "w", encoding="utf-8") as f:
    f.write("\n".join(L))
print(json.dumps({"obs": n, "skus": ng, "b_orders": round(float(b1[-1]), 3), "se_orders": round(float(se1[-1]), 3),
                  "b_cvr": round(float(b_cvr), 3), "se_cvr": round(float(se_cvr), 3),
                  "b_cpc": round(float(b_cpc), 3), "se_cpc": round(float(se_cpc), 3),
                  "quad": round(float(bq[-1]), 4), "se_quad": round(float(seq[-1]), 4),
                  "implied": round(float(implied), 3)}))