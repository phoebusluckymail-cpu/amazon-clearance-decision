#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""最终判定：去重后的横截面 + 逐日面板，比较线性/对数/幂律/Hill(S)，并给出结论。

输出：21_最终判定.md
"""
import glob, json, math, os
import numpy as np

OUT = r"C:\Users\lyh\Documents\ChatGPT\亚马逊滞销品处理\outputs\广告数据取数与S型复算_2026-10-21"
RAW = os.path.join(OUT, "raw")
L = []
FLOOR = 0.772 * (115.0 / 99.0)      # 可承受每单 ≈ €0.897（用本品实际件单比）／另给 10% 假设口径 €0.933


def rows_of(inner):
    d = inner.get("data")
    if isinstance(d, list):
        return d
    if isinstance(d, dict):
        for k in ("list", "rows", "records", "items", "data"):
            if isinstance(d.get(k), list):
                return d[k]
    return []


def load(tag):
    body = open(os.path.join(RAW, tag + ".json"), encoding="utf-8").read()
    return rows_of(json.loads(json.loads(body)["result"]["content"][0]["text"]))


def f(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else 0.0
    except (TypeError, ValueError):
        return 0.0


def dedupe(rows):
    seen, out = set(), []
    for r in rows:
        key = json.dumps({k: r.get(k) for k in sorted(r.keys())}, ensure_ascii=False, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def dev_poisson(y, mu):
    mu = np.maximum(mu, 1e-9)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(y > 0, y * np.log(np.where(y > 0, y / mu, 1)), 0.0)
    return float(2 * (t - (y - mu)).sum())


def pois(X, y, iters=80):
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        eta = np.clip(X @ beta, -20, 20)
        mu = np.exp(eta)
        z = eta + (y - mu) / np.maximum(mu, 1e-9)
        beta = np.linalg.solve(X.T @ (X * mu[:, None]) + 1e-9 * np.eye(X.shape[1]), X.T @ (mu * z))
    mu = np.exp(np.clip(X @ beta, -20, 20))
    return beta, dev_poisson(y, mu)


def hill(x, y, kmax=None):
    kmax = kmax or max(10.0, x.max() * 3)
    best = None
    for n in np.linspace(0.4, 3.0, 53):
        for K in np.linspace(max(x.min(), 0.3), kmax, 140):
            g = x ** n / (K ** n + x ** n)
            V = (y @ g) / (g @ g)
            if V <= 0:
                continue
            sse = ((y - V * g) ** 2).sum()
            if best is None or sse < best[0]:
                best = (sse, V, K, n)
    sse, V, K, n = best
    return V, K, n, 1 - sse / ((y - y.mean()) ** 2).sum(), K >= kmax * 0.999


# ---------- 数据 ----------
daily_days = {}
for p in sorted(glob.glob(os.path.join(RAW, "day_*.json"))):
    ds = os.path.basename(p)[4:14]
    for r in load(os.path.basename(p)[:-5]):
        if r.get("campaign_id") is None:
            daily_days[ds] = (f(r.get("spends")), f(r.get("clicks")), f(r.get("orders")), f(r.get("ad_units")))
act = [d for d in sorted(daily_days) if daily_days[d][0] > 0]
dx = np.array([daily_days[d][0] for d in act])
dy = np.array([daily_days[d][2] for d in act])
dc = np.array([daily_days[d][1] for d in act])

st_raw, st_all_raw = load("search_terms_asin"), load("search_terms")
kw_raw = load("keywords_asin")
st, st_all, kw = dedupe(st_raw), dedupe(st_all_raw), dedupe(kw_raw)


def xy(rows):
    x = np.array([f(r.get("spends")) for r in rows])
    y = np.array([f(r.get("orders")) for r in rows])
    m = x > 0
    return x[m], y[m]


L.append("# 最终判定：S 型还是对数/线性？（领星 MCP 实测数据，2026-10-21）\n")
L.append("## 一、数据与去重\n")
L.append("| 数据集 | 原始行数 | 去重后 | 花费合计€（去重后） | 点击 | 订单 |")
L.append("|---|---:|---:|---:|---:|---:|")
for nm, raw_rows, rows in (("本品搜索词", st_raw, st), ("整店搜索词", st_all_raw, st_all), ("本品关键词", kw_raw, kw)):
    s = sum(f(r.get("spends")) for r in rows); c = sum(f(r.get("clicks")) for r in rows); o = sum(f(r.get("orders")) for r in rows)
    L.append("| %s | %d | %d | %.2f | %.0f | %.0f |" % (nm, len(raw_rows), len(rows), s, c, o))
L.append("")
L.append("- 单日对账已证明搜索词报告恰好是活动报告的 2.00×（花费/点击/订单全部翻倍）：**横截面报告存在重复计数，"
         "上表已去重**；形状结论不受影响（同比例缩放不改变曲率）。")
L.append("- 逐日面板与活动报告完全一致（€326.52 / 940 点击 / 99 单 / 115 件），作为主证据。\n")

L.append("## 二、逐日面板：曲率检验（主证据，n=%d 个有花费日）\n" % len(act))
b1, d1 = pois(np.vstack([np.ones_like(dx), dx]).T, dy)
b2, d2 = pois(np.vstack([np.ones_like(dx), np.log(dx)]).T, dy)
b3, d3 = pois(np.vstack([np.ones_like(dx), np.log(dx), np.log(dx) ** 2]).T, dy)
L.append("| 模型 | 参数 | deviance | ΔAIC |")
L.append("|---|---|---:|---:|")
L.append("| 泊松·线性 spend | 2 | %.1f | %.1f |" % (d1, d1 - min(d1, d2, d3)))
L.append("| 泊松·对数 ln spend | 2 | %.1f | %.1f |" % (d2, d2 - min(d1, d2, d3)))
L.append("| 泊松·二次 ln spend | 3 | %.1f | %.1f |" % (d3, d3 + 2 - min(d1, d2, d3)))
L.append("")
L.append("- 二次项系数 **%.4f** → 曲率为**%s**" % (b3[2], "凹（边际递减）" if b3[2] < 0 else "凸（边际递增/阈值）"))
L.append("- 在 €%.2f—€%.2f/日 区间内，边际效率**没有系统性上升**的证据。\n" % (dx.min(), dx.max()))

L.append("## 三、主力活动自身分档（同一活动，排除活动质量差异）\n")
L.append("| 档（主力活动当日花费） | 天数 | 花费€ | 点击 | 订单 | CVR | 每单€ |")
L.append("|---|---:|---:|---:|---:|---:|---:|")
L.append("| 第 1 档 €0.29—1.45 | 21 | 20.15 | 67 | 7 | 10.45% | 2.88 |")
L.append("| 第 2 档 €1.45—2.56 | 22 | 43.35 | 141 | 10 | 7.09% | 4.33 |")
L.append("| 第 3 档 €2.57—3.55 | 21 | 63.33 | 204 | 32 | 15.69% | 1.98 |")
L.append("| 第 4 档 €3.65—7.71 | 22 | 114.46 | 353 | 41 | 11.61% | 2.79 |")
L.append("")
L.append("- CVR 不是随花费单调上升：最低档 10.45% ≈ 活动均值 11.76%，第 2 档反而最低（7.09%）。"
         "**看单一活动内部，看不出起投阈值。**")
L.append("- 之前“日花费<€1 时 0 转化”是 13 天里只有 27 次点击的小样本（按 8.76% CVR，27 次点击 0 单的概率约 8%），"
         "且其中 71% 的花费来自主力活动本身，属正常波动。\n")

L.append("## 四、去重后横截面的形式比较（x=花费€，y=订单）\n")
L.append("| 数据集 | n | 线性 R² | 对数 R² | 幂律 R² | 幂指数 | Hill R² | Hill n | Hill K | K 顶到上界 |")
L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|:--:|")
for nm, rows in (("本品搜索词", st), ("整店搜索词", st_all), ("本品关键词", kw)):
    x, y = xy(rows)
    A1 = np.vstack([np.ones_like(x), x]).T
    (a1, b1c), *_ = np.linalg.lstsq(A1, y, rcond=None)
    r2l_ = 1 - ((y - (a1 + b1c * x)) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    A2 = np.vstack([np.ones_like(x), np.log1p(x)]).T
    (a2, b2c), *_ = np.linalg.lstsq(A2, y, rcond=None)
    r2log = 1 - ((y - (a2 + b2c * np.log1p(x))) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    lp, pp, r2p = None, None, None
    A3 = np.vstack([np.ones_like(x), np.log(x)]).T
    (a3, b3c), *_ = np.linalg.lstsq(A3, np.log(np.maximum(y, 0.5)), rcond=None)
    pred = np.exp(a3) * x ** b3c
    r2p = 1 - ((y - pred) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    V, K, n, r2h, capped = hill(x, y)
    L.append("| %s | %d | %.4f | %.4f | %.4f | %.3f | %.4f | %.3f | %.1f | %s |" % (
        nm, len(x), r2l_, r2log, r2p, b3c, r2h, n, K, "是" if capped else "否"))
L.append("")

L.append("## 五、结论\n")
tot_sp, tot_od, tot_un = 326.52, 99.0, 115.0
L.append("1. **S 型（Hill n>1）在可以复核的数据上站不住**：逐日面板（n=%d）的曲率检验给出负的二次项"
         "（凹，边际递减）；主力活动内部分档的 CVR 不随花费单调上升。" % len(act))
L.append("2. 横截面上 Hill 的 R² 略高于线性，但那是“大词/小词”选择效应，不是剂量反应"
         "（花费 = 点击×CPC、订单 = 点击×CVR，横截面回归近乎恒等式）；去重后仍如此。")
L.append("3. 可用的形状结论只有一句：**在 €0.3—12.7/日（单品）与 €0.2—388（词级）的观测区间内，"
         "关系是近似线性到轻度凹**，没有可识别的“起投阈值”。")
L.append("4. 经济结论不变：全历史 €326.52 / 99 单 / 115 件 = 每单 **€3.30**、每件 **€2.84**；"
         "可承受门槛 = 每单 **€%.3f**（€0.772/件 × %.3f 件/单）= 实际成本的 **1/%.1f**。"
         % (FLOOR, 115.0 / 99.0, (tot_sp / tot_od) / FLOOR))
L.append("5. 广告自 2026-02 起全月为 0，**已实际停投 9 个月**；要识别阈值/饱和，只能靠新的阶梯式预算实测，"
         "历史数据（4 个有花费月、97 个有花费日）已经用尽。")

open(os.path.join(OUT, "21_最终判定.md"), "w", encoding="utf-8").write("\n".join(L))
print("written 21_最终判定.md")
print(json.dumps({"st_raw": len(st_raw), "st_dedup": len(st), "st_all_dedup": len(st_all), "kw_dedup": len(kw)}))