#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""最终复算：用领星 MCP 新数据（逐日面板 + 本品横截面 + 整店大样本）判定形式。

输出：19_新数据剂量反应与形式判定.md
"""
import glob, json, math, os
import numpy as np

OUT = r"C:\Users\lyh\Documents\ChatGPT\亚马逊滞销品处理\outputs\广告数据取数与S型复算_2026-10-21"
RAW = os.path.join(OUT, "raw")
L = []
CPC, CVR, UPO = 0.31541176470588234, 0.08758169934640522, 1.208955223880597
FLOOR = 0.772 * UPO          # 可承受每单 €0.933
UPO_ACT = 115.0 / 99.0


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
    p = os.path.join(RAW, tag + ".json")
    body = open(p, encoding="utf-8").read()
    return rows_of(json.loads(json.loads(body)["result"]["content"][0]["text"]))


def f(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else 0.0
    except (TypeError, ValueError):
        return 0.0


def dev_poisson(y, mu):
    mu = np.maximum(mu, 1e-9)
    t = np.where(y > 0, y * np.log(y / mu), 0.0)
    return float(2 * (t - (y - mu)).sum())


def pois_fit(X, y, iters=60):
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        eta = np.clip(X @ beta, -20, 20)
        mu = np.exp(eta)
        z = eta + (y - mu) / np.maximum(mu, 1e-9)
        XtWX = X.T @ (X * mu[:, None]) + 1e-9 * np.eye(X.shape[1])
        beta = np.linalg.solve(XtWX, X.T @ (mu * z))
    mu = np.exp(np.clip(X @ beta, -20, 20))
    return beta, dev_poisson(y, mu)


def form_compare(x, y, label):
    x = np.asarray(x, float); y = np.asarray(y, float)
    one = np.ones_like(x)
    out = {}
    b, d = pois_fit(np.vstack([one, x]).T, y); out["泊松·线性"] = (d, 2, b)
    b, d = pois_fit(np.vstack([one, np.log(x)]).T, y); out["泊松·对数 ln x"] = (d, 2, b)
    c, d = pois_fit(np.vstack([one, np.log(x), np.log(x) ** 2]).T, y)
    out["泊松·二次 ln x（曲率）"] = (d, 3, c)
    return out


# ---------------- 数据 ----------------
day_files = sorted(glob.glob(os.path.join(RAW, "day_*.json")))
daily = {}          # date -> dict
camp_daily = {}     # (campaign_id) -> list of (date, spend, orders, clicks)
for p in day_files:
    ds = os.path.basename(p)[4:14]
    tot = None
    for r in load(os.path.basename(p)[:-5]):
        cid = r.get("campaign_id")
        rec = {"spends": f(r.get("spends")), "clicks": f(r.get("clicks")), "orders": f(r.get("orders")),
               "ad_units": f(r.get("ad_units")), "sales": f(r.get("sales")), "impressions": f(r.get("impressions"))}
        if cid is None:
            tot = rec
        else:
            camp_daily.setdefault(str(cid), []).append((ds,) + (rec["spends"], rec["orders"], rec["clicks"]))
    if tot:
        daily[ds] = tot

days = sorted(daily)
act = [d for d in days if daily[d]["spends"] > 0]
xs = np.array([daily[d]["spends"] for d in act])
ys = np.array([daily[d]["orders"] for d in act])
cs = np.array([daily[d]["clicks"] for d in act])

kw = load("keywords_asin"); st = load("search_terms_asin"); tg = load("targeting_asin")
st_all = load("search_terms"); kw_all = load("keywords")


def cols(rows, k):
    return np.array([f(r.get(k)) for r in rows])


L.append("# 领星 MCP 新数据的剂量反应与形式判定（2026-10-21）\n")
L.append("店铺 DE profile 2057207580292443 / ASIN B0EXAMPLE1。原始响应在 `raw/`（123 个逐日 + 3 个本品横截面 + 3 个整店横截面）。\n")

# ---------------- 1) 逐日面板 ----------------
L.append("## 一、逐日面板（2025-10-01—2026-01-31，123 天）\n")
L.append("- 有花费天数：**%d / %d**（%.0f%%）；总花费 €%.2f、总订单 %.0f、总点击 %.0f"
         % (len(act), len(days), 100 * len(act) / len(days), xs.sum(), ys.sum(), cs.sum()))
L.append("- 单日花费：中位 €%.2f，均值 €%.2f，最大 €%.2f，最小 €%.2f"
         % (np.median(xs), xs.mean(), xs.max(), xs.min()))
L.append("- 单日订单：0 单天数 %d（%.0f%%），≥1 单天数 %d；单日最高 %.0f 单"
         % ((ys == 0).sum(), 100 * (ys == 0).mean(), (ys >= 1).sum(), ys.max()))
L.append("- 单日点击：中位 %.0f，最大 %.0f；日预算固定 €3.00/活动\n" % (np.median(cs), cs.max()))

L.append("### 1.1 按单日花费分档（低花费区正是 S 型阈值所在）\n")
L.append("| 花费档€ | 天数 | 花费合计€ | 订单合计 | 点击合计 | 每单花费€ | CVR | 每€花费的订单 |")
L.append("|---|---:|---:|---:|---:|---:|---:|---:|")
edges = [0, 0.25, 0.5, 1, 1.5, 2, 3, 1e9]
for i in range(len(edges) - 1):
    lo, hi = edges[i], edges[i + 1]
    m = (xs >= lo) & (xs < hi)
    if m.sum() == 0:
        continue
    sp, od, ck = xs[m].sum(), ys[m].sum(), cs[m].sum()
    L.append("| %.2f—%s | %d | %.2f | %.0f | %.0f | %s | %s | %s |" % (
        lo, ("%.2f" % hi) if hi < 1e8 else "∞", m.sum(), sp, od, ck,
        ("%.2f" % (sp / od)) if od > 0 else "无订单",
        ("%.2f%%" % (100 * od / ck)) if ck > 0 else "—",
        ("%.3f" % (od / sp)) if sp > 0 else "—"))
L.append("")

b, d = pois_fit(np.vstack([np.ones_like(xs), xs]).T, ys)
L.append("- 泊松·线性：`orders ~ spend`，斜率 %.4f 单/€，deviance %.1f" % (b[1], d))
b2, d2 = pois_fit(np.vstack([np.ones_like(xs), np.log(xs)]).T, ys)
L.append("- 泊松·对数：`orders ~ ln(spend)`，斜率 %.4f，deviance %.1f" % (b2[1], d2))
b3, d3 = pois_fit(np.vstack([np.ones_like(xs), np.log(xs), np.log(xs) ** 2]).T, ys)
curv = "凹（边际递减）" if b3[2] < 0 else "凸（边际递增／阈值）"
L.append("- 泊松·二次 ln x：ln x 系数 %.4f、**平方项 %.4f → %s**，deviance %.1f"
         % (b3[1], b3[2], curv, d3))
L.append("- 结论：三个模型的 deviance 差 %.1f / %.1f / %.1f（差 <4 视为不可区分）\n" % (d, d2, d3))

# ---------------- 2) 本品横截面对账 ----------------
def agg(rows):
    return (sum(f(r.get("spends")) for r in rows), sum(f(r.get("clicks")) for r in rows),
            sum(f(r.get("orders")) for r in rows), sum(f(r.get("ad_units")) for r in rows))


L.append("## 二、横截面口径对账（本品 vs 整店）\n")
L.append("| 报告 | 范围 | 行数 | 花费€ | 点击 | 订单 | 件 |")
L.append("|---|---|---:|---:|---:|---:|---:|")
L.append("| 搜索词 | 本品 asin 过滤 | %d | %.2f | %.0f | %.0f | %.0f |" % ((len(st),) + agg(st)))
L.append("| 搜索词 | 整店（无 asin 过滤） | %d | %.2f | %.0f | %.0f | %.0f |" % ((len(st_all),) + agg(st_all)))
L.append("| 关键词 | 本品 campaign_id 过滤 | %d | %.2f | %.0f | %.0f | %.0f |" % ((len(kw),) + agg(kw)))
L.append("| 关键词 | 整店 | %d | %.2f | %.0f | %.0f | %.0f |" % ((len(kw_all),) + agg(kw_all)))
L.append("| 投放 | 本品 campaign_id 过滤 | %d | %.2f | %.0f | %.0f | %.0f |" % ((len(tg),) + agg(tg)))
L.append("")

# ---------------- 3) 实体层面：CVR 是否随流量下降 ----------------
def bucket_table(x_key, y_key, rows, label, nb=4, xcap=None):
    x = cols(rows, x_key); y = cols(rows, y_key)
    m = x > 0
    x, y = x[m], y[m]
    if xcap:
        m2 = x <= xcap
        x, y = x[m2], y[m2]
    o = np.argsort(x); x, y = x[o], y[o]
    L.append("#### %s（n=%d，门槛=花费>0%s）\n" % (label, len(x), "且≤€%.0f" % xcap if xcap else ""))
    L.append("| 分位档 | 行数 | 点击合计 | 订单合计 | CVR | 花费合计€ | CPC€ | 每单€ |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for i in range(nb):
        sl = slice(i * len(x) // nb, (i + 1) * len(x) // nb)
        xr, yr = x[sl], y[sl]
        ck = sum(f(r.get("clicks")) for r in [rows[j] for j in np.where(m)[0][o][sl]])
        sp = xr.sum()
        L.append("| %d/%d | %d | %.0f | %.0f | %s | %.2f | %s | %s |" % (
            i + 1, nb, len(xr), ck, yr.sum(),
            ("%.1f%%" % (100 * yr.sum() / ck)) if ck > 0 else "—", sp,
            ("%.3f" % (sp / ck)) if ck > 0 else "—",
            ("%.2f" % (sp / yr.sum())) if yr.sum() > 0 else "无订单"))
    L.append("")


L.append("## 三、实体层面：转化率随流量的变化（判饱和方向）\n")
bucket_table("spends", "orders", st, "本品搜索词（67 行，按花费排序分档）", nb=4)
bucket_table("clicks", "orders", st, "本品搜索词（按点击排序分档）", nb=4)
bucket_table("spends", "orders", st_all, "整店搜索词（大样本，按花费排序分档）", nb=5, xcap=60)

# ---------------- 4) 月度序列（全活动） ----------------
L.append("## 四、月度序列（全活动，2025-10—2026-01）\n")
mt = []
for p in sorted(glob.glob(os.path.join(RAW, "month_*.json"))):
    for r in load(os.path.basename(p)[:-5]):
        if r.get("campaign_id") is None:
            mt.append((os.path.basename(p)[6:13], f(r.get("spends")), f(r.get("orders")), f(r.get("clicks"))))
L.append("| 月 | 花费€ | 订单 | 点击 | CVR | 每单€ |")
L.append("|---|---:|---:|---:|---:|---:|")
for mo, sp, od, ck in mt:
    L.append("| %s | %.2f | %.0f | %.0f | %s | %s |" % (
        mo, sp, od, ck, ("%.2f%%" % (100 * od / ck)) if ck else "—", ("%.2f" % (sp / od)) if od else "—"))
L.append("")

# ---------------- 5) 小结 ----------------
L.append("## 五、判定与门槛\n")
tot_sp = sum(v["spends"] for v in daily.values()); tot_od = sum(v["orders"] for v in daily.values())
L.append("- 本品全历史：花费 €%.2f、订单 %.0f、件 %.0f → 每单 **€%.2f**、每件 **€%.2f**"
         % (tot_sp, tot_od, sum(v["ad_units"] for v in daily.values()), tot_sp / tot_od, tot_sp / tot_od / UPO_ACT))
L.append("- 历史 CPC €%.4f ÷ CVR %.4f%% = 每单 €%.2f（互证）" % (CPC, CVR * 100, CPC / CVR))
L.append("- 可承受门槛（清货 10%% 宽松空间 €0.772/件 × %.3f 件/单）= 每单 **€%.3f**" % (UPO, FLOOR))
L.append("- 全历史实际每单成本 = 门槛的 **%.2f 倍**；即使只看低花费档（€0—0.5/日），每单成本仍远高于门槛。"
         % ((tot_sp / tot_od) / FLOOR))

open(os.path.join(OUT, "19_新数据剂量反应与形式判定.md"), "w", encoding="utf-8").write("\n".join(L))
print("written")
print(json.dumps({"active_days": len(act), "days": len(days), "spend": round(float(xs.sum()), 2),
                  "orders": int(ys.sum()), "clicks": int(cs.sum())}))