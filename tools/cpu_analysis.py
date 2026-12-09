# -*- coding: utf-8 -*-
"""
帆软 CPU 使用率专题分析（只读）
① 明确判定标准：与应用集群自身基线对比（P50 为基线，>P95 为偏高）
② 时间戳 Top N 排序
③ 按小时聚合排序（找高峰时段）
④ 按"日期+小时"聚合排序
⑤ 应用侧 CPU vs 服务器侧 CPU 双口径
"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\cpu_analysis.txt"
cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
L = []
def log(s=""):
    print(s); L.append(str(s))

body = json.dumps({"username":"admin","password":"CHANGE_ME_FINOPS_PASSWORD"}).encode()
OP.open(urllib.request.Request(BASE+"/ops/decision/login", data=body,
        headers={"Content-Type":"application/json"}), timeout=30).read()

NOW = int(time.time()); END = NOW-(NOW%3600); START = END-7*86400
STEP = 300
def q(expr, step=STEP):
    url = BASE+"/ops/prometheus/api/v1/query_range?"+urllib.parse.urlencode(
        {"query":expr,"start":str(START),"end":str(END),"step":str(step)})
    r = OP.open(urllib.request.Request(url, headers={"Accept":"application/json"}), timeout=90)
    return json.loads(r.read().decode("utf-8","replace"))

def series(expr, agg=max):
    """返回 [(ts, val), ...] 跨实例聚合"""
    out = {}
    for s in q(expr).get("data",{}).get("result",[]):
        for ts, v in s.get("values",[]):
            try: f=float(v)
            except: continue
            if f!=f: continue
            t=int(ts); out[t] = f if t not in out else agg(out[t], f)
    return sorted(out.items())

def stats(pts):
    vs = sorted(v for _, v in pts)
    n = len(vs)
    def pc(p):
        if n == 0: return 0
        k = (n-1)*p
        lo, hi = int(k), min(int(k)+1, n-1)
        return vs[lo] + (vs[hi]-vs[lo])*(k-lo)
    return {"n":n, "min":vs[0], "max":vs[-1], "mean":sum(vs)/n,
            "p50":pc(0.50), "p90":pc(0.90), "p95":pc(0.95), "p99":pc(0.99)}

WD = ["周一","周二","周三","周四","周五","周六","周日"]
TOTAL_SLOTS = 2017

log("=" * 108)
log("帆软 CPU 使用率专题分析")
log("统计周期: %s ~ %s (7 天, step=%ds)" % (
    dt.datetime.fromtimestamp(START).strftime("%Y-%m-%d %H:%M"),
    dt.datetime.fromtimestamp(END).strftime("%Y-%m-%d %H:%M"), STEP))
log("数据来源: FineOps 内置 Prometheus 3.5.0 → node_exporter / 应用 JVM 上报")
log("=" * 108)

# ---------------------------------------------------------------- 口径定义
APP = {"FineBI":"FineBI XC正式环境", "FineReport":"FineReport XC正式环境"}
JOB = {"FineBI":"fanruan260524180643", "FineReport":"fanruan260524174632"}

log("\n【CPU 口径说明 — 三个层次，避免混淆】")
log("""
  A. 服务器 CPU 使用率（node_exporter，物理机整体）
     100*(1-avg by(instance)(rate(node_cpu_seconds_total{mode=\"idle\"}[5m])))
     → 包含该机上所有进程（帆软 + 系统 + 其他）

  B. 应用 CPU 使用率（JVM 进程级）
     100*rate(process_cpu_seconds_total[5m])
     → 仅帆软 JVM 进程自身的 CPU 消耗（单核百分比，可 >100% 表示多核）

  C. 应用 CPU 占比（JVM 占整机比例）
     B / (A * 核数)
     → 判断"CPU 是被帆软吃掉还是被别的进程吃掉"
""")

# ---------------------------------------------------------------- 采集
data = {}
for name in ("FineBI", "FineReport"):
    app, job = APP[name], JOB[name]
    log("\n" + "=" * 108)
    log("【%s】" % name)
    log("=" * 108)
    d = {}
    # A 服务器 CPU
    d["srv_cpu"] = series('100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="idle"}[5m])))' % job)
    # B 应用 CPU（进程级，取集群内最大单机）
    d["app_cpu"] = series('max(100*rate(process_cpu_seconds_total{target_belong_app="%s"}[5m]))' % app)
    # 应用 CPU 均值（所有节点平均）
    d["app_avg"] = series('avg(100*rate(process_cpu_seconds_total{target_belong_app="%s"}[5m]))' % app, agg=lambda a,b:(a+b)/2)
    # iowait / sys（判断 CPU 高的性质）
    d["iowait"] = series('100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="iowait"}[5m]))' % job)
    d["sys"]    = series('100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="system"}[5m]))' % job)
    d["user"]   = series('100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="user"}[5m]))' % job)
    # 关联业务指标
    d["sess"]   = series('sum(dec_session_live_count{target_belong_app="%s"})' % app)
    d["task"]   = series('sum(increase(done_task_count{target_belong_app="%s"}[1m]))' % app)
    data[name] = d

    for k, label in (("srv_cpu","A 服务器CPU%"), ("app_cpu","B 应用CPU%(单机最高)"),
                     ("app_avg","B' 应用CPU%(均值)"), ("iowait","iowait%"), ("sys","sys%"), ("user","user%")):
        st = stats(d[k])
        log("\n  %-20s n=%-5d 均值=%-7.2f P50=%-7.2f P90=%-7.2f P95=%-7.2f P99=%-7.2f 峰值=%-7.2f"
            % (label, st["n"], st["mean"], st["p50"], st["p90"], st["p95"], st["p99"], st["max"]))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))

# ---------------------------------------------------------------- 阈值判定
log("\n" + "=" * 108)
log("【判定标准（阈值定义）】")
log("=" * 108)
log("""
  标准1 — 绝对阈值（业界通用）：
     服务器 CPU > 70%   = 偏高；> 90% = 严重
     应用 CPU   > 70%(单核等效) = 偏高

  标准2 — 相对基线（本环境自校准，本次采用）：
     以 7 天自身 P50 为「常态基线」
     P50 ~ P90  = 正常波动
     P90 ~ P95  = 偏高（值得关注）
     > P95      = 高峰（Top 5% 时点）
     > P99      = 极端高峰

  标准3 — 结构判定（区分 CPU 高的性质）：
     user% 高 → 应用计算密集（业务查询/计算）
     sys%  高 → 内核态开销（系统调用/IO/上下文切换）
     iowait 高 → 不是 CPU 忙，而是等 IO
""")

for name in ("FineBI", "FineReport"):
    d = data[name]
    sa, ss = stats(d["app_cpu"]), stats(d["srv_cpu"])
    log("\n  【%s】自校准基线：" % name)
    log("     服务器CPU: P50=%.2f%%  P90=%.2f%%  P95=%.2f%%  P99=%.2f%%" % (ss["p50"], ss["p90"], ss["p95"], ss["p99"]))
    log("     应用CPU  : P50=%.2f%%  P90=%.2f%%  P95=%.2f%%  P99=%.2f%%" % (sa["p50"], sa["p90"], sa["p95"], sa["p99"]))
    # 超阈值点数
    for label, pts, thr_name, thr in (
        ("服务器CPU >70%", d["srv_cpu"], "绝对阈值", 70),
        ("服务器CPU >P95", d["srv_cpu"], "相对基线", ss["p95"]),
        ("服务器CPU >P99", d["srv_cpu"], "相对基线", ss["p99"]),
        ("应用CPU >P95",   d["app_cpu"], "相对基线", sa["p95"]),
    ):
        cnt = sum(1 for _, v in pts if v > thr)
        log("     %-16s (阈值 %.2f%%): %d 点 / %d (%.2f%%)" % (label, thr, cnt, TOTAL_SLOTS, cnt*100.0/TOTAL_SLOTS))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))

# ---------------------------------------------------------------- Top N 时间戳
log("\n" + "=" * 108)
log("【服务器 CPU 使用率 — 时间戳 Top 20 排序】")
log("=" * 108)
for name in ("FineBI", "FineReport"):
    d = data[name]; ss = stats(d["srv_cpu"])
    log("\n【%s】(P50 基线 = %.2f%%)" % (name, ss["p50"]))
    log("  排名  时间                     CPU%    相对基线   触发实例/性质")
    top = sorted(d["srv_cpu"], key=lambda kv: -kv[1])[:20]
    for i, (t, v) in enumerate(top, 1):
        td = dt.datetime.fromtimestamp(t)
        ratio = v / ss["p50"] if ss["p50"] else 0
        log("  %2d    %s %s %s:%s   %6.2f%%   %5.2f×" % (
            i, td.strftime("%m-%d"), WD[td.weekday()], td.strftime("%H"), td.strftime("%M"), v, ratio))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))

# ---------------------------------------------------------------- 按小时聚合
log("\n" + "=" * 108)
log("【服务器 CPU — 按小时聚合排序（7 天平均，找规律性高峰时段）】")
log("=" * 108)
for name in ("FineBI", "FineReport"):
    d = data[name]
    byh = {}
    for t, v in d["srv_cpu"]:
        byh.setdefault(dt.datetime.fromtimestamp(t).hour, []).append(v)
    rows = []
    for h, arr in byh.items():
        rows.append((h, sum(arr)/len(arr), max(arr), len(arr)))
    rows.sort(key=lambda r: -r[1])
    log("\n【%s】按均值降序：" % name)
    log("  排名  小时     均值     峰值     样本数   柱状")
    for i, (h, avg, mx, n) in enumerate(rows, 1):
        bar = "█" * int(avg / 1.0)
        log("  %2d    %02d:00   %6.2f%%  %6.2f%%  %4d     %s" % (i, h, avg, mx, n, bar))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))

# ---------------------------------------------------------------- 按 日期+小时
log("\n" + "=" * 108)
log("【服务器 CPU — 按「日期+小时」聚合 Top 25（定位具体高峰时段）】")
log("=" * 108)
for name in ("FineBI", "FineReport"):
    d = data[name]
    bydh = {}
    for t, v in d["srv_cpu"]:
        td = dt.datetime.fromtimestamp(t)
        key = (td.strftime("%m-%d"), td.hour, WD[td.weekday()])
        bydh.setdefault(key, []).append(v)
    rows = []
    for (day, h, wd), arr in bydh.items():
        rows.append((day, h, wd, sum(arr)/len(arr), max(arr), len(arr)))
    rows.sort(key=lambda r: -r[3])
    log("\n【%s】按均值降序 Top 25：" % name)
    log("  排名  日期    星期  时段      均值     峰值     样本")
    for i, (day, h, wd, avg, mx, n) in enumerate(rows[:25], 1):
        log("  %2d    %s  %s  %02d:00-%02d:59  %6.2f%%  %6.2f%%  %3d" % (i, day, wd, h, h, avg, mx, n))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))

# ---------------------------------------------------------------- 同时冲高
log("\n" + "=" * 108)
log("【服务器CPU与应用CPU 同时冲高（>P95）的时点 — 确认是否为应用导致】")
log("=" * 108)
for name in ("FineBI", "FineReport"):
    d = data[name]
    ss, sa = stats(d["srv_cpu"]), stats(d["app_cpu"])
    srv = dict(d["srv_cpu"]); app = dict(d["app_cpu"]); sess = dict(d["sess"])
    both = [(t, srv[t], app.get(t,0)) for t in srv if srv[t] > ss["p95"] and app.get(t,0) > sa["p95"]]
    log("\n【%s】srv>P95(%.2f) 且 app>P95(%.2f): %d 点" % (name, ss["p95"], sa["p95"], len(both)))
    for t, sv, av in sorted(both, key=lambda x:-x[1])[:30]:
        td = dt.datetime.fromtimestamp(t)
        log("   %s %s %s:%s  服务器=%.1f%%  应用=%.1f%%  会话=%d" % (
            td.strftime("%m-%d"), WD[td.weekday()], td.strftime("%H"), td.strftime("%M"),
            sv, av, sess.get(t,0)))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))
log("\n已写出: %s" % OUT)
