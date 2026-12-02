#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""广告是否带动自然流量：双重差分 + 事件研究（ASIN×月面板）。

口径：nature_click = sessions_total − clicks（自然点击是"总 session 减广告点击"的残差）
输出：outputs/广告取数_跨ASIN_2026-10-21/32_自然流量与广告.md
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


rows = list(csv.DictReader(open(os.path.join(OUT, "asin_month_traffic.csv"), encoding="utf-8-sig")))
data = []
for r in rows:
    if not r.get("rdate") or not r.get("asin"):
        continue
    data.append({"asin": r["asin"], "sid": r.get("sid"), "month": r["rdate"],
                 "ad_clicks": num(r.get("clicks")), "ad_impr": num(r.get("impressions")),
                 "ad_orders": num(r.get("ad_order_quantity_sp")),
                 "sessions": num(r.get("sessions_total")), "organic": num(r.get("nature_click")),
                 "volume": num(r.get("volume"))})

# 只保留"有意义"的 ASIN：曾经有广告点击 或 自然点击 ≥10
by_asin = {}
for d in data:
    by_asin.setdefault(d["asin"], []).append(d)
keep = {a for a, rs in by_asin.items()
        if sum(x["ad_clicks"] for x in rs) > 0 or sum(x["organic"] for x in rs) >= 10}
data = [d for d in data if d["asin"] in keep]
# 自然点击可能出现负数（广告点击 > 总 session）：先做诊断，再截断到 0 用于对数模型
neg_rows = [d for d in data if d["organic"] < 0]
neg_share = 100.0 * len(neg_rows) / max(len(data), 1)
neg_min = min([d["organic"] for d in data] or [0.0])
for d in data:
    d["organic_pos"] = max(d["organic"], 0.0)
asins = sorted(keep)
aidx = {a: i for i, a in enumerate(asins)}
months = sorted({d["month"] for d in data})
midx = {m: i for i, m in enumerate(months)}
L.append("# 广告是否带动自然流量（领星 MCP，2026-10-21）\n")
L.append("样本：6 家店（DE×5 + UK×1）、%d 个有意义的 ASIN、%d 个月（%s — %s）、%d 条 ASIN×月。\n"
         % (len(asins), len(months), months[0], months[-1], len(data)))
L.append("**口径提醒**：本报表里的 `nature_click` = `sessions_total` − `clicks`，也就是「总访问减广告点击」的**残差**，"
         "不是直接观测的自然搜索点击；它同时混了 Amazon 业务报告(session)与广告平台(点击)两个来源，必然带测量误差。\n")

n = len(data)
y = np.array([math.log1p(d["organic_pos"]) for d in data])
ad = np.array([1.0 if d["ad_clicks"] > 0 else 0.0 for d in data])
adclk = np.array([d["ad_clicks"] for d in data])
ai = np.array([aidx[d["asin"]] for d in data])
mi = np.array([midx[d["month"]] for d in data])
vol = np.array([math.log1p(d["volume"]) for d in data])


def twoway_demean(v, ai, mi, iters=4):
    """双向（ASIN×月）去均值，处理非平衡面板用交替投影。"""
    out = v.astype(float).copy()
    for _ in range(iters):
        for idx, ngroups in ((ai, len(asins)), (mi, len(months))):
            s = np.zeros(ngroups); c = np.zeros(ngroups)
            np.add.at(s, idx, out); np.add.at(c, idx, 1.0)
            out -= (s / np.maximum(c, 1))[idx]
    return out


def cluster_se(xd, resid, groups):
    sxx = float((xd * xd).sum())
    meat = 0.0
    for gi in np.unique(groups):
        m = groups == gi
        meat += float((xd[m] * resid[m]).sum()) ** 2
    return math.sqrt(meat) / sxx


yd = twoway_demean(y, ai, mi)
add = twoway_demean(ad, ai, mi)
b = float((add * yd).sum() / (add * add).sum())
resid = yd - b * add
se = cluster_se(add, resid, ai)
L.append("### 数据质量诊断（先说清楚）\n")
L.append("- `nature_click` 出现**负数**的行：**%d / %d（%.1f%%）**，最小值 %.0f —— 意味着广告点击有时大于当月总 session，"
         "说明这两个数来自不同来源（广告平台 vs 业务报告）且口径/时区不完全对齐。" % (len(neg_rows), len(data), neg_share, neg_min))
L.append("- 因此下面所有对数模型把自然点击截断到 ≥0；另外单独给一个**水平值**版本（保留负值）。\n")
L.append("## 一、双重差分：同一 ASIN，投广告月 vs 不投广告月\n")
L.append("模型：ln(1+自然点击) ~ 广告有无 + ASIN固定效应 + 月份固定效应（月份固定效应吸收了季节性）\n")
L.append("| 量 | 估计 | 聚类稳健标准误 | 95% 区间 |")
L.append("|---|---:|---:|---|")
L.append("| 广告月的自然点击变化 | **%+.3f**（≈ %+.1f%%） | %.3f | %+.3f — %+.3f |" % (
    b, 100 * (math.exp(b) - 1), se, b - 1.96 * se, b + 1.96 * se))
L.append("")
L.append("- 解释：%s" % (
    "投广告的月份，同一 ASIN 的自然点击**显著更高**（存在关联）" if b - 1.96 * se > 0 else
    ("投广告的月份自然点击**显著更低**" if b + 1.96 * se < 0 else
     "**没有显著差异**——即在这份数据里看不到广告对自然流量的带动")))
L.append("")
# 广告强度（连续）
yd2 = twoway_demean(y, ai, mi)
cd = twoway_demean(np.log1p(adclk), ai, mi)
b2 = float((cd * yd2).sum() / (cd * cd).sum())
se2 = cluster_se(cd, yd2 - b2 * cd, ai)
L.append("- 换成广告点击强度（连续）：弹性 %+.3f（±%.3f）——广告点击翻倍，自然点击变化 %.1f%%" % (
    b2, 1.96 * se2, 100 * (2 ** b2 - 1)))
L.append("")

# 事件研究：广告开始 / 广告停止
def event_study(kind="start", pre=3, post=6):
    ev = {}
    for a, rs in by_asin.items():
        if a not in aidx:
            continue
        rs = sorted(rs, key=lambda x: x["month"])
        idxs = [midx[x["month"]] for x in rs]
        flags = [1 if x["ad_clicks"] > 0 else 0 for x in rs]
        if kind == "start":
            pos = next((i for i, fl in enumerate(flags) if fl == 1), None)
            if pos is None or pos < pre:
                continue
            if any(flags[pos:min(len(flags), pos + 3)]) is False:
                continue
            t0 = idxs[pos]
        else:
            last = max((i for i, fl in enumerate(flags) if fl == 1), default=None)
            if last is None or last + pre >= len(flags):
                continue
            t0 = idxs[last]
        for i, x in zip(idxs, rs):
            tau = i - t0
            if -pre <= tau <= post:
                ev.setdefault(tau, []).append(x)
    return ev


def tau_table(ev, label):
    L.append("### %s\n" % label)
    L.append("| 相对月 | 贡献 ASIN 数 | 自然点击均值 | 总 session 均值 | 销量均值 |")
    L.append("|---|---:|---:|---:|---:|")
    for tau in sorted(ev):
        xs = ev[tau]
        L.append("| %+d | %d | %.1f | %.1f | %.2f |" % (
            tau, len(xs), np.mean([x["organic"] for x in xs]),
            np.mean([x["sessions"] for x in xs]), np.mean([x["volume"] for x in xs])))
    L.append("")


L.append("## 二、事件研究（原始均值，未做固定效应）\n")
ev_start = event_study("start")
ev_stop = event_study("stop")
tau_table(ev_start, "广告**开始**前后（t=0 为第一个有广告点击的月）")
tau_table(ev_stop, "广告**停止**前后（t=0 为最后一个有广告点击的月）")

# 事件研究的固定效应版本（自然点击对数为因变量）
def event_reg(ev, pre=3, post=6):
    ys, taus, aids = [], [], []
    for tau, xs in ev.items():
        for x in xs:
            ys.append(math.log1p(x["organic_pos"])); taus.append(tau); aids.append(aidx[x["asin"]])
    ys = np.array(ys); aids = np.array(aids)
    dum = {}
    for tau in sorted(set(taus)):
        if tau == -1:
            continue
        dum[tau] = np.array([1.0 if t == tau else 0.0 for t in taus])
    X = np.column_stack([dum[t] for t in sorted(dum)])
    yd = ys - np.array([ys[aids == a].mean() for a in aids])       # 仅按 ASIN 去均值（事件研究惯例）
    Xd = X - np.array([[X[i][j] for j in range(X.shape[1])] for i in range(len(ys))])
    for j in range(X.shape[1]):
        col = X[:, j]
        Xd[:, j] = col - np.array([col[aids == a].mean() for a in aids])
    beta, *_ = np.linalg.lstsq(Xd, yd, rcond=None)
    resid = yd - Xd @ beta
    out = {}
    for j, tau in enumerate(sorted(dum)):
        xd = Xd[:, j]
        sxx = float((xd * xd).sum())
        meat = 0.0
        for a in np.unique(aids):
            m = aids == a
            meat += float((xd[m] * resid[m]).sum()) ** 2
        out[tau] = (float(beta[j]), math.sqrt(meat) / sxx)
    return out


L.append("## 三、事件研究（含 ASIN 固定效应，基准月 = t−1）\n")
for ev, lab in ((ev_start, "广告开始"), (ev_stop, "广告停止")):
    reg = event_reg(ev)
    L.append("| 相对月 | %s：自然点击变化 | 95%% 区间 |" % lab)
    L.append("|---|---:|---|")
    for tau in sorted(reg):
        bb, ss = reg[tau]
        L.append("| %+d | %+.3f | %+.3f — %+.3f |" % (tau, bb, bb - 1.96 * ss, bb + 1.96 * ss))
    L.append("")

L.append("## 四、结论与限制\n")
L.append("1. 上面三个口径（差分、强度、事件研究）如果方向一致且 t<0 的月份没有明显前置趋势，"
         "才能说「看到广告带动自然流量的关联」；若 t−3…t−1 就已经在涨，那更可能是**反向因果**"
         "（本来就起量的商品才去投广告）。")
L.append("2. 本口径**不是实验**：广告开停由运营决定，没有对照组随机化；")
L.append("3. `nature_click` 是残差，含两个数据源的测量误差；")
L.append("4. 断货、改价、促销、评论变化均未核实，可能同时影响自然流量。")
L.append("5. 按项目既有规则：**自然增量在缺少匹配基线与可辩护对照设计时保持 not_identified**，"
         "本节只作为**关联证据**，不生成确定增长函数，也不据此加预算。")

open(os.path.join(OUT, "32_自然流量与广告.md"), "w", encoding="utf-8").write("\n".join(L))
print(json.dumps({"asins": len(asins), "months": len(months), "rows": len(data),
                  "did_coef": round(b, 4), "did_se": round(se, 4),
                  "intensity_elast": round(b2, 4), "intensity_se": round(se2, 4),
                  "start_events": len(ev_start.get(0, [])), "stop_events": len(ev_stop.get(0, []))}))