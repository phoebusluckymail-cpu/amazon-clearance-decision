#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""跨 ASIN/SKU 的剂量反应分析：曲率到底朝哪边。

主证据：ASIN×月面板 + SKU 固定效应（排除商品质量差异）
输出：outputs/广告取数_跨ASIN_2026-10-21/25_跨ASIN剂量反应.md
"""
import csv, json, math, os
import numpy as np

OUT = r"C:\Users\lyh\Documents\ChatGPT\亚马逊滞销品处理\outputs\广告取数_跨ASIN_2026-10-21"
L = []
EPS = 1e-9


def num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else 0.0
    except (TypeError, ValueError):
        return 0.0


def load(name):
    with open(os.path.join(OUT, name), encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def agg(rows, keys):
    out = {}
    for r in rows:
        k = tuple(r[x] for x in keys)
        d = out.setdefault(k, {"spends": 0.0, "clicks": 0.0, "orders": 0.0, "direct_orders": 0.0,
                               "ad_units": 0.0, "sales": 0.0, "currency": r.get("currency"),
                               "country": r.get("country"), "store_alias": r.get("store_alias")})
        for f in ("spends", "clicks", "orders", "direct_orders", "ad_units", "sales"):
            d[f] += num(r.get(f))
    return out


def dev_poisson(y, mu):
    mu = np.maximum(mu, EPS)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(y > 0, y * np.log(np.where(y > 0, y / mu, 1.0)), 0.0)
    return float(2 * (t - (y - mu)).sum())


def pois(X, y, iters=40):
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        eta = np.clip(X @ beta, -20, 20)
        mu = np.exp(eta)
        z = eta + (y - mu) / np.maximum(mu, EPS)
        XtWX = X.T @ (X * mu[:, None]) + EPS * np.eye(X.shape[1])
        beta = np.linalg.solve(XtWX, X.T @ (mu * z))
    mu = np.exp(np.clip(X @ beta, -20, 20))
    return beta, dev_poisson(y, mu)


def r2(y, pred):
    y = np.asarray(y, float)
    return 1 - ((y - np.asarray(pred, float)) ** 2).sum() / ((y - y.mean()) ** 2).sum()


def hill(x, y, kmax=None):
    kmax = kmax or max(10.0, float(x.max()))
    best = None
    for n in np.linspace(0.3, 3.0, 55):
        for K in np.linspace(max(float(x.min()), 0.2), kmax, 130):
            g = x ** n / (K ** n + x ** n)
            V = (y @ g) / (g @ g)
            if V <= 0:
                continue
            sse = ((y - V * g) ** 2).sum()
            if best is None or sse < best[0]:
                best = (sse, V, K, n)
    sse, V, K, n = best
    return V, K, n, 1 - sse / ((y - y.mean()) ** 2).sum()


cross_raw = load("asin_cross_section.csv")
panel_raw = load("asin_month_panel.csv")
sku = agg(cross_raw, ("currency", "country", "profile_id", "sku"))
pan = agg([r for r in panel_raw if num(r.get("spends")) > 0],
          ("currency", "country", "profile_id", "sku", "month"))

L.append("# 跨 ASIN/SKU 剂量反应：曲率朝哪边（领星 MCP 实测 2026-10-21）\n")
L.append("数据：广告商品报告（SKU 级）。全窗口 2023-01-01—2026-10-21 共 **%d 个有广告的 SKU**；"
         "逐月面板 2024-10—2026-10 共 **%d 条 SKU×月**（花费>0）。6 家店：DE×5 + UK×1。\n"
         % (len(sku), len(pan)))

eur = {k: v for k, v in sku.items() if v["currency"] == "EUR" and v["spends"] > 0}
gbp = {k: v for k, v in sku.items() if v["currency"] == "GBP" and v["spends"] > 0}
L.append("## 一、总览（SKU 去向）\n")
L.append("| 币种 | SKU 数 | 花费合计 | 点击 | 订单 | 件 | 每单成本 | CVR |")
L.append("|---|---:|---:|---:|---:|---:|---:|---:|")
for nm, dd in (("EUR（DE×5）", eur), ("GBP（UK×1）", gbp)):
    s = sum(v["spends"] for v in dd.values()); c = sum(v["clicks"] for v in dd.values())
    o = sum(v["orders"] for v in dd.values()); u = sum(v["ad_units"] for v in dd.values())
    L.append("| %s | %d | %.0f | %.0f | %.0f | %.0f | %.2f | %.2f%% |" % (
        nm, len(dd), s, c, o, u, s / o if o else 0, 100 * o / c if c else 0))
L.append("")
costs = sorted(v["spends"] / v["orders"] for v in eur.values() if v["orders"] > 0)
if costs:
    L.append("- EUR 每单成本分位：P10 €%.2f、中位 €%.2f、P90 €%.2f（n=%d 个有单 SKU）"
             % (costs[int(.1 * len(costs))], costs[len(costs) // 2], costs[int(.9 * len(costs))], len(costs)))

# ---------- 二、横截面拟合 ----------
L.append("\n## 二、横截面（SKU 全窗口合计，EUR）\n")
xs = np.array([v["spends"] for v in eur.values()])
ys = np.array([v["orders"] for v in eur.values()])
m = xs > 0
xs, ys = xs[m], ys[m]
A1 = np.vstack([np.ones_like(xs), xs]).T
(a1, b1), *_ = np.linalg.lstsq(A1, ys, rcond=None)
A2 = np.vstack([np.ones_like(xs), np.log1p(xs)]).T
(a2, b2), *_ = np.linalg.lstsq(A2, ys, rcond=None)
A3 = np.vstack([np.ones_like(xs), np.log(xs)]).T
(a3, p3), *_ = np.linalg.lstsq(A3, np.log(np.maximum(ys, 0.5)), rcond=None)
V, K, n, r2h = hill(xs, ys)
L.append("| 形式 | R² | 关键参数 |")
L.append("|---|---:|---|")
L.append("| 线性 orders = %.2f + %.4f·spend | %.4f | — |" % (a1, b1, r2(ys, a1 + b1 * xs)))
L.append("| 对数 orders = %.2f + %.2f·ln(1+spend) | %.4f | — |" % (a2, b2, r2(ys, a2 + b2 * np.log1p(xs))))
L.append("| 幂律 orders = %.4f·spend^%.3f | %.4f | 指数 %.3f（<1 凹） |" % (
    math.exp(a3), p3, r2(ys, math.exp(a3) * xs ** p3), p3))
L.append("| Hill(S) Vmax=%.0f, K=%.1f, n=%.2f | %.4f | n>1 才叫 S |" % (V, K, n, r2h))
L.append("")
L.append("> 横截面**不能**当剂量反应用：花费=点击×CPC、订单=点击×CVR，大 SKU 同时高花费高订单，属选择效应。")

# ---------- 三、SKU 固定效应面板（主证据） ----------
L.append("\n## 三、SKU 固定效应面板（主证据：同一 SKU 内部的花费变化）\n")
rows = []
for (cur, country, pid, skuname, month), v in pan.items():
    if cur != "EUR" or v["spends"] <= 0:
        continue
    rows.append((pid + "|" + skuname, v["spends"], v["orders"], v["clicks"], v["ad_units"]))
ids = sorted({r[0] for r in rows})
cnt = {i: 0 for i in ids}
for r in rows:
    cnt[r[0]] += 1
keep = {i for i in ids if cnt[i] >= 3}          # 至少 3 个有花费月
data = [r for r in rows if r[0] in keep]
keys = sorted(keep)
idx = {k: i for i, k in enumerate(keys)}
sp = np.array([r[1] for r in data]); od = np.array([r[2] for r in data])
ck = np.array([r[3] for r in data])
D = np.zeros((len(data), len(keys)))
for i, r in enumerate(data):
    D[i, idx[r[0]]] = 1.0
lsp = np.log(sp)
L.append("面板规模：%d 条 SKU×月，%d 个 SKU（各≥3 个有花费月）\n" % (len(data), len(keys)))
X_lin = np.hstack([D, sp[:, None]])
X_log = np.hstack([D, lsp[:, None]])
X_quad = np.hstack([D, lsp[:, None], (lsp ** 2)[:, None]])
d_lin = pois(X_lin, od)[1]
d_log = pois(X_log, od)[1]
bq, d_quad = pois(X_quad, od)
L.append("| 模型（均含 SKU 固定效应） | 参数数 | deviance | ΔAIC |")
L.append("|---|---:|---:|---:|")
best = min(d_lin + 2 * X_lin.shape[1], d_log + 2 * X_log.shape[1], d_quad + 2 * X_quad.shape[1])
L.append("| 线性 spend | %d | %.1f | %.1f |" % (X_lin.shape[1], d_lin, d_lin + 2 * X_lin.shape[1] - best))
L.append("| 对数 ln spend | %d | %.1f | %.1f |" % (X_log.shape[1], d_log, d_log + 2 * X_log.shape[1] - best))
L.append("| 二次 ln spend | %d | %.1f | %.1f |" % (X_quad.shape[1], d_quad, d_quad + 2 * X_quad.shape[1] - best))
L.append("")
quad = bq[-1]
sp_lin = bq[-2]
L.append("- **二次项系数 = %.4f → 同一 SKU 内部曲率为%s**" % (quad, "凹（边际递减）" if quad < 0 else "凸（边际递增/阈值）"))
inf = None
if quad < 0:
    inf = math.exp(-sp_lin / (2 * quad))
    L.append("- 由该二次式推出的顶点在 €%.2f/月（超过它边际效率转负）" % inf)
L.append("")

# ---------- 四、SKU 内配对检验 ----------
L.append("## 四、SKU 内配对检验（同一 SKU 的低花费月 vs 高花费月）\n")
bysku = {}
for (cur, country, pid, skuname, month), v in pan.items():
    if cur != "EUR" or v["spends"] <= 0 or v["clicks"] <= 0:
        continue
    bysku.setdefault(pid + "|" + skuname, []).append((v["spends"], v["clicks"], v["orders"]))
lo_sp = hi_sp = lo_ck = hi_ck = lo_od = hi_od = 0
n_use = 0
for k, arr in bysku.items():
    if len(arr) < 4:
        continue
    arr = sorted(arr)
    half = len(arr) // 2
    lo, hi = arr[:half], arr[half:]
    n_use += 1
    lo_sp += sum(a[0] for a in lo); lo_ck += sum(a[1] for a in lo); lo_od += sum(a[2] for a in lo)
    hi_sp += sum(a[0] for a in hi); hi_ck += sum(a[1] for a in hi); hi_od += sum(a[2] for a in hi)
L.append("参与配对：%d 个 SKU（各≥4 个有花费且有点击的月）\n" % n_use)
L.append("| 组 | 花费€ | 点击 | 订单 | CVR | 每单€ |")
L.append("|---|---:|---:|---:|---:|---:|")
L.append("| 各 SKU 的**低花费月** | %.0f | %.0f | %.0f | %.2f%% | %.2f |" % (
    lo_sp, lo_ck, lo_od, 100 * lo_od / lo_ck if lo_ck else 0, lo_sp / lo_od if lo_od else 0))
L.append("| 各 SKU 的**高花费月** | %.0f | %.0f | %.0f | %.2f%% | %.2f |" % (
    hi_sp, hi_ck, hi_od, 100 * hi_od / hi_ck if hi_ck else 0, hi_sp / hi_od if hi_od else 0))
L.append("")
if lo_ck and hi_ck:
    L.append("- 高花费月的 CVR 是低花费月的 **%.2f 倍**（%s）；每单成本 %.2f → %.2f（%s）" % (
        (hi_od / hi_ck) / (lo_od / lo_ck),
        "说明多花钱没换来更高转化，反而略降" if (hi_od / hi_ck) < (lo_od / lo_ck) else "说明多花钱时转化略升",
        lo_sp / lo_od, hi_sp / hi_od,
        "成本上升" if (hi_sp / hi_od) > (lo_sp / lo_od) else "成本下降"))

open(os.path.join(OUT, "25_跨ASIN剂量反应.md"), "w", encoding="utf-8").write("\n".join(L))
print("written")
print(json.dumps({"sku_total": len(sku), "eur_sku": len(eur), "panel_rows": len(pan),
                  "fe_rows": len(data), "fe_skus": len(keys), "quad": round(float(quad), 4)}))