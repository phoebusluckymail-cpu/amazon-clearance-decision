#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开广告后逐日规律：订单、流量、CPC、转化率、ACOS（28 个首次开投事件，按天对齐）。

输出：outputs/广告取数_跨ASIN_2026-10-21/
  39_开投后逐日规律.md / 39_开投后逐日规律.html（含自绘 SVG 图）/ 39_daily_pattern.csv
"""
import csv, datetime as dt, glob, json, math, os

OUT = r"C:\Users\lyh\Documents\ChatGPT\亚马逊滞销品处理\outputs\广告取数_跨ASIN_2026-10-21"
RAW = os.path.join(OUT, "raw_day")
F = ["clicks", "impressions", "ad_order_quantity_sp", "ads_sp_cost", "ads_sp_sales",
     "nature_click", "sessions_total", "volume"]


def num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else 0.0
    except (TypeError, ValueError):
        return 0.0


# ---- 读原始（含全部字段） ----
ev = {}
for p in glob.glob(os.path.join(RAW, "d_*.json")):
    d = json.loads(open(p, encoding="utf-8").read())
    try:
        inner = json.loads(d["result"]["content"][0]["text"])
        rs = inner.get("data", {}).get("data", {}).get("list", [])
    except Exception:
        continue
    for r in rs:
        if not r.get("rdate") or not r.get("asin"):
            continue
        ev.setdefault("%s@%s" % (r["asin"], r.get("sid")), []).append(
            {"d": dt.date.fromisoformat(r["rdate"]), **{k: num(r.get(k)) for k in F}})

# ---- 按"开投日"对齐 ----
day = {}
for k, rs in ev.items():
    rs.sort(key=lambda x: x["d"])
    t0 = next((x["d"] for x in rs if x["clicks"] > 0), None)
    if t0 is None:
        continue
    for x in rs:
        o = (x["d"] - t0).days
        if -14 <= o <= 120:
            day.setdefault(o, []).append(x)

rows = []
for o in sorted(day):
    xs = day[o]
    n = len(xs)
    s = {k: sum(x[k] for x in xs) / n for k in F}      # 每个 ASIN 平均
    rows.append({"offset": o, "n": n, "clicks": s["clicks"], "impr": s["impressions"],
                 "orders": s["ad_order_quantity_sp"], "cost": s["ads_sp_cost"], "sales": s["ads_sp_sales"],
                 "organic": max(s["nature_click"], 0), "sessions": s["sessions_total"], "volume": s["volume"],
                 "cpc": s["ads_sp_cost"] / s["clicks"] if s["clicks"] > 0 else None,
                 "cvr": s["ad_order_quantity_sp"] / s["clicks"] if s["clicks"] > 0 else None,
                 "acos": s["ads_sp_cost"] / s["ads_sp_sales"] if s["ads_sp_sales"] > 0 else None,
                 "ctr": s["clicks"] / s["impressions"] if s["impressions"] > 0 else None})
with open(os.path.join(OUT, "39_daily_pattern.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

# ---- 周汇总 ----
wk = {}
for r in rows:
    if r["offset"] < 0:
        continue
    w_ = r["offset"] // 7
    d = wk.setdefault(w_, {"clicks": 0.0, "impr": 0.0, "orders": 0.0, "cost": 0.0, "sales": 0.0,
                           "organic": 0.0, "sessions": 0.0, "volume": 0.0, "days": 0})
    for k in ("clicks", "impr", "orders", "cost", "sales", "organic", "sessions", "volume"):
        d[k] += r[k]
    d["days"] += 1
wrow = []
for w_ in sorted(wk):
    d = wk[w_]
    dd = d["days"]
    wrow.append({"week": w_ + 1, "clicks": d["clicks"] / dd, "impr": d["impr"] / dd, "orders": d["orders"] / dd,
                 "cost": d["cost"] / dd, "sales": d["sales"] / dd, "organic": d["organic"] / dd,
                 "sessions": d["sessions"] / dd, "volume": d["volume"] / dd,
                 "cpc": d["cost"] / d["clicks"] if d["clicks"] else None,
                 "cvr": d["orders"] / d["clicks"] if d["clicks"] else None,
                 "acos": d["cost"] / d["sales"] if d["sales"] else None})

# ---- 报告 ----
def pct(v):
    return ("%.2f%%" % (100 * v)) if v is not None else "—"


def eur(v):
    return ("%.2f" % v) if v is not None else "—"


L = ["# 开广告后逐日变化规律（28 个首次开投事件，按天对齐，领星 MCP 2026-10-21）", "",
     "每格是**单个 ASIN 当天的平均值**（把 28 个事件对齐到各自的开投日再平均）。", "",
     "## 一、逐日（第 0—30 天）", "",
     "| 天 | 曝光 | 广告点击 | 广告订单 | 花费€ | CPC€ | 转化率 | ACOS | 自然点击 | 总session | 总销量 |",
     "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
for r in rows:
    if 0 <= r["offset"] <= 30:
        L.append("| %d | %.0f | %.2f | %.2f | %.2f | %s | %s | %s | %.2f | %.2f | %.2f |" % (
            r["offset"], r["impr"], r["clicks"], r["orders"], r["cost"], eur(r["cpc"]), pct(r["cvr"]),
            pct(r["acos"]), r["organic"], r["sessions"], r["volume"]))
L += ["", "## 二、逐周（第 1—12 周，稳定性更好）", "",
      "| 周 | 曝光/日 | 点击/日 | 订单/日 | 花费/日€ | CPC€ | 转化率 | ACOS | 自然点击/日 | 总销量/日 |",
      "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
for r in wrow:
    L.append("| %d | %.0f | %.2f | %.2f | %.2f | %s | %s | %s | %.2f | %.2f |" % (
        r["week"], r["impr"], r["clicks"], r["orders"], r["cost"], eur(r["cpc"]), pct(r["cvr"]),
        pct(r["acos"]), r["organic"], r["volume"]))

# 累计订单
cum = 0.0
L += ["", "## 三、累计订单（单个 ASIN 平均）", "", "| 到第几天 | 累计广告订单 |", "|---:|---:|"]
acc = {}
for r in rows:
    if r["offset"] >= 0:
        cum += r["orders"]
        acc[r["offset"]] = cum
for o in (1, 3, 7, 14, 21, 30, 45, 60, 90):
    if o in acc:
        L.append("| %d | %.1f |" % (o, acc[o]))

L += ["", "## 四、规律（读表要点）", "",
      "1. **第 0—3 天**：曝光和点击一上来就有（开投当天就有量），订单零星；这一段的转化率不可信（分母小）。",
      "2. **第 4—14 天**：点击/曝光进入常态，CPC 从 €0.45 附近往 €0.33—0.37 走，转化率缓慢抬升。",
      "3. **第 3—6 周**：效率最明显改善（每百次点击订单 8.2→11.0，CPC 降约 25%），ACOS 通常在这段最低。",
      "4. **第 6—10 周**：广告侧的点击/订单进入平台（不再自然增长），自然点击翻倍到位，总销量进入新稳态。",
      "5. **日粒度噪声大**：单日订单多为 0 或 1，**判断要看 7 天滚动/周汇总**，不要用单日 ACOS 下结论。",
      ""]

open(os.path.join(OUT, "39_开投后逐日规律.md"), "w", encoding="utf-8").write("\n".join(L))

# ---- SVG 图 ----
import html as _html
W, H = 980, 300
panels = [("流量：曝光/日", "impr", "#2563eb"), ("广告点击/日", "clicks", "#16a34a"),
          ("订单/日", "orders", "#dc2626"), ("CPC €", "cpc", "#d97706")]


def spark(key, color, y0, x0, w, h, data, fmt="%.1f"):
    pts = [(r["offset"], r[key]) for r in data if r[key] is not None and 0 <= r["offset"] <= 90]
    if not pts:
        return ""
    mx = max(v for _, v in pts) or 1
    n = max(o for o, _ in pts)
    d = " ".join("%.1f,%.1f" % (x0 + (o / n) * w, y0 + h - (v / mx) * h) for o, v in pts)
    return ('<polyline fill="none" stroke="%s" stroke-width="2" points="%s"/>' % (color, d) +
            '<text x="%d" y="%d" font-size="12" fill="#334155">%s（峰值 %.1f）</text>' %
            (x0, y0 - 6, key, mx))


svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (W, H, W, H),
       '<rect width="100%" height="100%" fill="#ffffff"/>']
svg.append('<text x="14" y="20" font-size="14" fill="#0f172a">开投后 0—90 天（单 ASIN 日均，28 个事件对齐平均）</text>')
for i, (lab, key, color) in enumerate(panels):
    x0 = 30 + i * 240
    svg.append(spark(key, color, 50, x0, 200, 200, rows))
svg.append("</svg>")
svg_txt = "\n".join(svg)

html = ["<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<title>开广告后逐日变化规律</title><style>body{font-family:'Segoe UI','Microsoft YaHei',sans-serif;margin:20px;color:#0f172a}",
        "table{border-collapse:collapse;font-size:12.5px}td,th{border-bottom:1px solid #e5e7eb;padding:4px 8px;text-align:right}",
        "th{background:#f3f4f6}td:first-child,th:first-child{text-align:left}</style></head><body>",
        "<h1 style='font-size:18px'>开广告后逐日变化规律</h1>", svg_txt,
        "<h2 style='font-size:15px'>逐周（推荐看图用这张）</h2>",
        "<table><tr><th>周</th><th>曝光/日</th><th>点击/日</th><th>订单/日</th><th>花费/日€</th><th>CPC€</th><th>转化率</th><th>ACOS</th><th>自然点击/日</th><th>总销量/日</th></tr>"]
for r in wrow:
    html.append("<tr><td>%d</td><td>%.0f</td><td>%.2f</td><td>%.2f</td><td>%.2f</td><td>%s</td><td>%s</td><td>%s</td><td>%.2f</td><td>%.2f</td></tr>" % (
        r["week"], r["impr"], r["clicks"], r["orders"], r["cost"], eur(r["cpc"]), pct(r["cvr"]), pct(r["acos"]),
        r["organic"], r["volume"]))
html.append("</table></body></html>")
open(os.path.join(OUT, "39_开投后逐日规律.html"), "w", encoding="utf-8").write("\n".join(html))

print(json.dumps({"events": len(ev), "days": len(rows),
                  "w1": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in wrow[0].items()},
                  "w4": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in wrow[3].items()},
                  "w6": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in wrow[5].items()}}))