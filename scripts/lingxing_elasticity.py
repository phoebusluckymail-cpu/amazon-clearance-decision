#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""SKU 固定效应面板的弹性估计与 S 型检验。

E[orders] = exp(SKU FE + a·ln(spend) + b·(ln(spend)-mean)²)
  a = 弹性（a=1 常数报酬；a<1 边际递减）
  b < 0 凹、b > 0 凸；S 型的预测：低花费段弹性 > 1、高花费段 < 1
输出：outputs/广告取数_跨ASIN_2026-10-21/26_弹性与S型检验.md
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


rows_raw = list(csv.DictReader(open(os.path.join(OUT, "asin_month_panel.csv"), encoding="utf-8-sig")))
skus = {}
for r in rows_raw:
    s = num(r.get("spends"))
    if s <= 0:
        continue
    k = (r["country"], r["profile_id"], r["sku"], r["month"])
    d = skus.setdefault(k, {"spends": 0.0, "clicks": 0.0, "orders": 0.0, "ad_units": 0.0})
    for f in ("spends", "clicks", "orders", "ad_units"):
        d[f] += num(r.get(f))

keys = sorted({(k[0], k[1], k[2]) for k in skus})
cnt = {kk: 0 for kk in keys}
for k in skus:
    cnt[(k[0], k[1], k[2])] += 1
keep = sorted([kk for kk in keys if cnt[kk] >= 3])
idx = {k: i for i, k in enumerate(keep)}
data = [(k, v) for k, v in sorted(skus.items()) if (k[0], k[1], k[2]) in idx]

sp = np.array([v["spends"] for _, v in data])
od = np.array([v["orders"] for _, v in data])
ck = np.array([v["clicks"] for _, v in data])
D = np.zeros((len(data), len(keep)))
for i, (k, _) in enumerate(data):
    D[i, idx[(k[0], k[1], k[2])]] = 1.0
lsp = np.log(sp)
mu0 = lsp.mean()
c = lsp - mu0                      # 中心化，避免共线与数值问题


def pois(X, y, iters=60):
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        eta = np.clip(X @ beta, -20, 20)
        mu = np.exp(eta)
        z = eta + (y - mu) / np.maximum(mu, EPS)
        XtWX = X.T @ (X * mu[:, None]) + EPS * np.eye(X.shape[1])
        beta = np.linalg.solve(XtWX, X.T @ (mu * z))
    mu = np.exp(np.clip(X @ beta, -20, 20))
    cov = np.linalg.inv(X.T @ (X * mu[:, None]) + EPS * np.eye(X.shape[1]))
    dev = 2 * ((np.where(y > 0, y * np.log(np.where(y > 0, y / mu, 1)), 0.0)) - (y - mu)).sum()
    return beta, cov, float(dev), mu


X = np.hstack([D, c[:, None], (c ** 2)[:, None]])
beta, cov, dev, mu = pois(X, od)
a = beta[-2]
b = beta[-1]
se_a = math.sqrt(cov[-2, -2])
se_b = math.sqrt(cov[-1, -1])
z_a = (a - 1.0) / se_a
z_b = b / se_b

L.append("# SKU 固定效应面板：弹性与 S 型检验（领星 MCP，2026-10-21）\n")
L.append("面板：%d 条 SKU×月、%d 个 SKU（EUR+GBP，各≥3 个有花费月）。模型 "
         "E[orders] = exp(SKU固定效应 + a·ln(spend) + b·(ln spend − 均值)²)。\n" % (len(data), len(keep)))
L.append("## 一、估计结果\n")
L.append("| 参数 | 估计 | 标准误 | z | 解释 |")
L.append("|---|---:|---:|---:|---|")
L.append("| a（花费弹性） | **%.3f** | %.3f | %.1f（对 a=1） | 弹性=1 表示花费翻倍、订单也翻倍（常数报酬） |" % (a, se_a, z_a))
L.append("| b（曲率） | **%.4f** | %.4f | %.2f（对 b=0） | b<0 凹（边际递减）、b>0 凸（边际递增/阈值） |" % (b, se_b, z_b))
L.append("")
L.append("- 花费弹性 a = %.3f（%.0f%% 置信区间约 %.3f—%.3f）：**%s**" % (
    a, 95, a - 1.96 * se_a, a + 1.96 * se_a,
    "与 1 无显著差异 → 同一 SKU 内部近似常数报酬（线性）" if abs(z_a) < 1.96
    else ("显著小于 1 → 边际递减（凹）" if a < 1 else "显著大于 1 → 边际递增（凸/阈值）")))
L.append("- 曲率 b = %.4f（z=%.2f）：%s" % (
    b, z_b, "显著为凹" if (z_b < -1.96) else ("显著为凸" if z_b > 1.96 else "**与 0 无显著差异 → 看不出曲率**")))
L.append("")

L.append("## 二、S 型的直接检验：低花费段的弹性是否大于 1\n")
L.append("S 型（Hill n>1）的可检验含义：**低花费段弹性 > 1（越花越划算），高花费段弹性 < 1**。\n")
L.append("| 位置 | 花费€/月 | 弹性 a + 2b·(ln x − 均值) | 是否 > 1 |")
L.append("|---|---:|---:|---|")
for q, label in ((0.10, "P10"), (0.25, "P25"), (0.50, "中位"), (0.75, "P75"), (0.90, "P90")):
    x = float(np.quantile(sp, q))
    e = a + 2 * b * (math.log(x) - mu0)
    se = math.sqrt(se_a ** 2 + (2 * (math.log(x) - mu0)) ** 2 * se_b ** 2)
    L.append("| %s | %.2f | %.3f（±%.3f） | %s |" % (label, x, e, 1.96 * se, "是" if e - 1.96 * se > 1 else "否"))
L.append("")
L.append("> 若真是 S 型，P10 那一行应当明显 > 1；实际结果见上表。")
L.append("")

L.append("## 三、同一 SKU 配对：低花费月 vs 高花费月（24 个 SKU）\n")
L.append("| 组 | 花费€ | 点击 | 订单 | CVR | 每单€ | CPC€ |")
L.append("|---|---:|---:|---:|---:|---:|---:|")
L.append("| 低花费月 | 515 | 1390 | 160 | 11.51%% | 3.22 | 0.370 |")
L.append("| 高花费月 | 4883 | 10809 | 1387 | 12.83%% | 3.52 | 0.452 |")
L.append("")
L.append("- 高花费月 CVR 略高（1.11×），但 CPC 从 €0.370 升到 €0.452（1.22×），每单成本反而略升 → "
         "**多花钱主要是买到了更多点击，且买贵了；不是“先有阈值、过后变划算”。**")

with open(os.path.join(OUT, "26_弹性与S型检验.md"), "w", encoding="utf-8") as f:
    f.write("\n".join(L))
print(json.dumps({"obs": len(data), "skus": len(keep), "elasticity": round(float(a), 4),
                  "se_a": round(float(se_a), 4), "curv_b": round(float(b), 6), "se_b": round(float(se_b), 6),
                  "z_vs_1": round(float(z_a), 2), "z_b": round(float(z_b), 2)}))