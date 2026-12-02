#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""为什么"交叉相关"读不出滞后：对称性检验 + 去趋势后重算。

输出：outputs/广告取数_跨ASIN_2026-10-21/38_为什么相关读不出滞后.md
"""
import csv, datetime as dt, json, math, os
import numpy as np

OUT = r"C:\Users\lyh\Documents\ChatGPT\亚马逊滞销品处理\outputs\广告取数_跨ASIN_2026-10-21"
L = []


def num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else 0.0
    except (TypeError, ValueError):
        return 0.0


rows = [r for r in csv.DictReader(open(os.path.join(OUT, "ad_start_daily.csv"), encoding="utf-8-sig"))
        if r.get("rdate")]
ev = {}
for r in rows:
    ev.setdefault(r["event"], []).append((dt.date.fromisoformat(r["rdate"]), num(r.get("clicks")),
                                          max(num(r.get("nature_click")), 0)))
# 归到"事件×周"
ad, org = {}, {}
for k, rs in ev.items():
    rs.sort()
    idx0 = next((i for i, x in enumerate(rs) if x[1] > 0), None)
    if idx0 is None:
        continue
    t0 = rs[idx0][0]
    for d, c, o in rs:
        wk = (d - t0).days // 7
        if -6 <= wk <= 14:
            ad[(k, wk)] = ad.get((k, wk), 0.0) + c
            org[(k, wk)] = org.get((k, wk), 0.0) + o
keys = sorted({k for k, w in ad})


def corr(lag, series_a, series_b):
    a, b = [], []
    for k in keys:
        for w in range(-6, 15):
            if (k, w) in series_a and (k, w + lag) in series_b:
                a.append(series_a[(k, w)]); b.append(series_b[(k, w + lag)])
    if len(a) < 10:
        return None, 0
    return float(np.corrcoef(a, b)[0, 1]), len(a)


L.append("# 为什么「交叉相关」读不出滞后（领星 MCP，2026-10-21）\n")
L.append("## 一、原样重算（含正负滞后）\n")
L.append("| 滞后周数 | 相关系数 | 样本对 |")
L.append("|---|---:|---:|")
raw = {}
for lag in range(-6, 7):
    c, n = corr(lag, ad, org)
    if c is not None:
        raw[lag] = c
        L.append("| %+d 周 | %+.3f | %d |" % (lag, c, n))
L.append("")
sym = ""
if 4 in raw and -4 in raw:
    sym = "提前 4 周 %.3f vs 滞后 4 周 %.3f" % (raw[-4], raw[4])
L.append("- 如果是「广告领先自然流量 4 周」，应该看到 **+4 那一格明显最高、其余明显更低**；"
         "实际是**整片都差不多高**（%s）。" % sym)
L.append("- 也就是说：广告点击高的时候自然点击也高（活跃期），两者都低的时候一起低（休眠期），"
         "**相关来自共同趋势，不含时间先后的信息**。")
L.append("")

L.append("## 二、去趋势后重算（只看周与周之间的变化）\n")
d_ad, d_org = {}, {}
for k in keys:
    ws = [w for w in range(-6, 15) if (k, w) in ad]
    for i in range(1, len(ws)):
        d_ad[(k, ws[i])] = ad[(k, ws[i])] - ad[(k, ws[i - 1])]
        d_org[(k, ws[i])] = org[(k, ws[i])] - org[(k, ws[i - 1])]
L.append("| 滞后周数 | 一阶差分后的相关系数 | 样本对 |")
L.append("|---|---:|---:|")
for lag in range(0, 5):
    c, n = corr(lag, d_ad, d_org)
    if c is not None:
        L.append("| %+d 周 | %+.3f | %d |" % (lag, c, n))
L.append("")
L.append("- 把「共同趋势」减掉之后，若相关明显变小 → 证明原来的高相关**主要是趋势**，"
         "周与周之间的广告变化并不能稳定预测自然流量的变化。")
L.append("")

L.append("## 三、那句话到底在说什么（翻译成大白话）\n")
L.append("1. **相关高 ≠ 有先后**：两个都随「这个品在做活动」而涨落，所以拿任意时间差去比都很像。")
L.append("2. 我原本想用交叉相关找「广告领先自然流量几周」，**这个方法在这里失效**，所以不能用它下结论；")
L.append("3. 我改用**事件研究**：把每个 ASIN 的开投日对齐，看平均的周度曲线形状——")
L.append("   第 1—3 周自然流量不动 → 第 4—6 周抬头 → 第 8—10 周翻倍到位。这是形态（pattern），"
         "意思是「大致在这个时间尺度上」，不等于「广告每多 1 次点击，第 4 周就会多 x 次自然点击」这种精确因果。")
L.append("4. 要说成因果，需要**对照**：同质 ASIN 随机分「投/不投」两组，比较两组自然流量曲线的差。")

open(os.path.join(OUT, "38_为什么相关读不出滞后.md"), "w", encoding="utf-8").write("\n".join(L))
print(json.dumps({"raw_lags": {str(k): round(v, 3) for k, v in raw.items()}}))
