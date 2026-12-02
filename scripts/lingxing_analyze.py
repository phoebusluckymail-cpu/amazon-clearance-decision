#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用领星 MCP 新拉的数据复算：对账 + 线性/对数/幂律/Hill(S) 拟合 + 分档剂量反应。

输入：outputs/广告数据取数与S型复算_2026-10-21/raw/*.json
输出：18_形式复算与剂量反应.md
"""
import glob, json, math, os
import numpy as np

OUT = r"C:\Users\lyh\Documents\ChatGPT\亚马逊滞销品处理\outputs\广告数据取数与S型复算_2026-10-21"
RAW = os.path.join(OUT, "raw")
L = []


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


def r2(y, pred):
    y = np.asarray(y, float)
    return 1 - ((y - np.asarray(pred, float)) ** 2).sum() / ((y - y.mean()) ** 2).sum()


def ols(u, v):
    u = np.asarray(u, float); v = np.asarray(v, float)
    A = np.vstack([np.ones_like(u), u]).T
    (a, b), *_ = np.linalg.lstsq(A, v, rcond=None)
    return a, b, r2(v, a + b * u)


def hill_fit(x, y, kmax=2000.0):
    best = None
    for n in np.linspace(0.4, 3.5, 63):
        for K in np.linspace(max(x.max() / 50, 0.5), kmax, 160):
            g = x ** n / (K ** n + x ** n)
            V = (y @ g) / (g @ g)
            if V <= 0:
                continue
            sse = ((y - V * g) ** 2).sum()
            if best is None or sse < best[0]:
                best = (sse, V, K, n)
    sse, V, K, n = best
    return V, K, n, 1 - sse / ((y - y.mean()) ** 2).sum()


def moneyless(npv):
    return float(npv)


# ---------------- 1) 对账 ----------------
month_tags = sorted(glob.glob(os.path.join(RAW, "month_*.json")))
month_tot = {}
camp_tot = {}
for p in month_tags:
    mo = os.path.basename(p)[6:13]
    rows = load(os.path.basename(p)[:-5])
    for r in rows:
        cid = r.get("campaign_id")
        key = cid or "TOTAL"
        d = camp_tot.setdefault(str(key), {"name": r.get("name") or "(汇总)", "spends": 0.0, "clicks": 0.0,
                                           "orders": 0.0, "ad_units": 0.0, "sales": 0.0})
        for k in ("spends", "clicks", "orders", "ad_units", "sales"):
            d[k] += f(r.get(k))
        if key == "TOTAL":
            month_tot[mo] = {"spends": f(r.get("spends")), "clicks": f(r.get("clicks")),
                             "orders": f(r.get("orders")), "ad_units": f(r.get("ad_units")), "sales": f(r.get("sales"))}

kw = load("keywords")
st = load("search_terms")
tg = load("targeting")


def agg(rows, keys=("spends", "clicks", "orders", "ad_units", "sales")):
    return {k: sum(f(r.get(k)) for r in rows) for k in keys}


L.append("# 领星 MCP 新数据的对账与形式复算（2026-10-21）\n")
L.append("数据源：`ad_campaign_report`（13 个月逐月）+「关键词/搜索词/投放报告」（2025-10-01—2026-10-21 全窗口），"
         "店铺 DE profile 2057207580292443，ASIN B0EXAMPLE1，原始响应在 `raw/`。\n")

L.append("## 一、月度序列（全活动，含汇总行）\n")
L.append("| 月 | 花费€ | 点击 | 订单 | 件 | 销售额€ |")
L.append("|---|---:|---:|---:|---:|---:|")
for mo in sorted(month_tot):
    t = month_tot[mo]
    L.append("| %s | %.2f | %.0f | %.0f | %.0f | %.2f |" % (mo, t["spends"], t["clicks"], t["orders"], t["ad_units"], t["sales"]))
tot = {k: sum(v[k] for v in month_tot.values()) for k in ("spends", "clicks", "orders", "ad_units", "sales")}
L.append("| **合计** | **%.2f** | **%.0f** | **%.0f** | **%.0f** | **%.2f** |" % (
    tot["spends"], tot["clicks"], tot["orders"], tot["ad_units"], tot["sales"]))
L.append("")
L.append("- 有花费的月份只有 2025-10—2026-01（4 个月），**2026-02—2026-10 全月为 0**，广告实际早已停投。")
L.append("- 2025-10 合计 €116.07 = 主力活动 €30.84 + 其余 5 个活动 €85.23（项目原 4 个月数据只覆盖主力活动，"
         "所以“€241.29”是主力活动的 4 个月，不是全店全活动）。")

L.append("\n## 二、活动维度（全窗口）\n")
L.append("| campaign_id | 名称 | 花费€ | 点击 | 订单 | 件 | 销售额€ |")
L.append("|---|---|---:|---:|---:|---:|---:|")
for cid, d in sorted(camp_tot.items(), key=lambda kv: -kv[1]["spends"]):
    if cid == "TOTAL":
        continue
    L.append("| %s | %s | %.2f | %.0f | %.0f | %.0f | %.2f |" % (cid, d["name"], d["spends"], d["clicks"], d["orders"], d["ad_units"], d["sales"]))

kwa, sta, tga = agg(kw), agg(st), agg(tg)
L.append("\n## 三、横截面与活动汇总的对账\n")
L.append("| 口径 | 行数 | 花费€ | 点击 | 订单 | 件 |")
L.append("|---|---:|---:|---:|---:|---:|")
L.append("| 活动汇总（含全部 6 个活动） | 6 | %.2f | %.0f | %.0f | %.0f |" % (
    tot["spends"] - 0, tot["clicks"], tot["orders"], tot["ad_units"]))
L.append("| 搜索词报告 | %d | %.2f | %.0f | %.0f | %.0f |" % (len(st), sta["spends"], sta["clicks"], sta["orders"], sta["ad_units"]))
L.append("| 关键词报告 | %d | %.2f | %.0f | %.0f | %.0f |" % (len(kw), kwa["spends"], kwa["clicks"], kwa["orders"], kwa["ad_units"]))
L.append("| 投放报告 | %d | %.2f | %.0f | %.0f | %.0f |" % (len(tg), tga["spends"], tga["clicks"], tga["orders"], tga["ad_units"]))

# ---------------- 2) 拟合 ----------------
def build(rows, label, direct_key="direct_orders"):
    x, y, yd = [], [], []
    for r in rows:
        s = f(r.get("spends"))
        if s <= 0:
            continue
        x.append(s); y.append(f(r.get("orders"))); yd.append(f(r.get(direct_key)))
    return np.array(x), np.array(y), np.array(yd), label


sets = [build(st, "搜索词横截面"), build(tg, "投放横截面"), build(kw, "关键词横截面")]
mx = np.array([v["spends"] for v in month_tot.values() if v["spends"] > 0])
my = np.array([v["orders"] for v in month_tot.values() if v["spends"] > 0])
sets.append((mx, my, my, "月度序列（4 个有花费月）"))

L.append("\n## 四、形式复算（因变量＝订单；x＝花费€；只取花费>0 的行）\n")
L.append("| 数据集 | n | 花费区间€ | 订单范围 | 线性 R² | 对数 R² | 幂律 R² | 幂指数 | Hill R² | Hill n | Hill K |")
L.append("|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|")
detail = {}
for x, y, yd, label in sets:
    a1, b1, r1 = ols(x, y)
    a2, b2, r2l = ols(np.log1p(x), y)
    lp, pp, r2p = ols(np.log(x), np.log(np.maximum(y, 0.5)))
    A = math.exp(lp)
    V, K, n, r2h = hill_fit(x, y)
    detail[label] = dict(n=len(x), lin=(a1, b1, r1), log=(a2, b2, r2l), pow=(A, pp, r2p), hill=(V, K, n, r2h))
    L.append("| %s | %d | %.2f—%.2f | %.0f—%.0f | %.4f | %.4f | %.4f | %.3f | %.4f | %.3f | %.1f |" % (
        label, len(x), x.min(), x.max(), y.min(), y.max(), r1, r2l, r2p, pp, r2h, n, K))

L.append("\n> 说明：Hill 拟合的 K 若顶到网格上界（%s 系列）意味着“拐点被推到观测范围之外”，"
         "此时 S 型参数不可识别，只能说明幂律形状。" % "见下")

L.append("\n## 五、剂量反应分档（把实体按花费排序分档，看边际效率）\n")
for x, y, yd, label in sets:
    if len(x) < 12:
        continue
    order = np.argsort(x)
    xs, ys = x[order], y[order]
    q = 5
    L.append("### %s（n=%d，按花费升序分 %d 档）\n" % (label, len(x), q))
    L.append("| 档 | 行数 | 花费合计€ | 订单合计 | 每订单花费€ | 档内 x 均值€ |")
    L.append("|---|---:|---:|---:|---:|---:|")
    for i in range(q):
        sl = slice(i * len(xs) // q, (i + 1) * len(xs) // q)
        sx, sy = xs[sl], ys[sl]
        if len(sx) == 0:
            continue
        L.append("| 第 %d 档 | %d | %.2f | %.0f | %s | %.2f |" % (
            i + 1, len(sx), sx.sum(), sy.sum(),
            ("%.2f" % (sx.sum() / sy.sum())) if sy.sum() > 0 else "无订单", sx.mean()))
    L.append("")

# ---------------- 3) 可承受门槛 ----------------
CPC, CVR, UPO = 0.31541176470588234, 0.08758169934640522, 1.208955223880597
actual_cpa = tot["spends"] / tot["orders"] if tot["orders"] else float("nan")
L.append("## 六、与可承受门槛对比\n")
L.append("- 全窗口实际：花费 €%.2f / 订单 %.0f / 件 %.0f → **每单 %.2f€、每件 %.2f€**" % (
    tot["spends"], tot["orders"], tot["ad_units"], actual_cpa, actual_cpa / (tot["ad_units"] / tot["orders"] if tot["orders"] else 1)))
L.append("- 历史 CPC €%.4f ÷ 订单 CVR %.4f%% → 每单 %.2f€（与上面互证）" % (CPC, CVR * 100, CPC / CVR))
L.append("- 清货 10%% 宽松空间 €0.772/件 × %.3f 件/单 → 可承受 **每单 €%.3f**" % (UPO, 0.772 * UPO))
L.append("- 也就是说：全窗口实际每单成本是门槛的 **%.2f 倍**。" % (actual_cpa / (0.772 * UPO)))

open(os.path.join(OUT, "18_形式复算与剂量反应.md"), "w", encoding="utf-8").write("\n".join(L))
print("written 18_形式复算与剂量反应.md")
print(json.dumps({"month_total": tot, "kw_n": len(kw), "st_n": len(st), "tg_n": len(tg)}))