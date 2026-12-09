# -*- coding: utf-8 -*-
"""
CPU 专题补充（只读）：
① 逐节点 CPU：哪个节点贡献了高峰（均值/峰值/P50/P95）
② 高峰期 CPU 结构：命中 Top 时点时 user/sys/iowait 各占多少
③ BI 21:05 与 08:15 的命中频率统计（规律性验证）
④ 09-18 FR 异常日 vs 其他日 对比
"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\cpu_node.txt"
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

def byinst(expr):
    """返回 {instance: [(ts,val)]}"""
    out = {}
    for s in q(expr).get("data",{}).get("result",[]):
        inst = s["metric"].get("instance","?")
        arr = []
        for ts, v in s.get("values",[]):
            try: f=float(v)
            except: continue
            if f!=f: continue
            arr.append((int(ts), f))
        out[inst] = sorted(arr)
    return out

def stats(pts):
    vs = sorted(v for _, v in pts); n = len(vs)
    if n == 0: return None
    def pc(p):
        k=(n-1)*p; lo,hi=int(k),min(int(k)+1,n-1)
        return vs[lo]+(vs[hi]-vs[lo])*(k-lo)
    return {"n":n,"mean":sum(vs)/n,"p50":pc(.5),"p95":pc(.95),"max":vs[-1]}

WD = ["周一","周二","周三","周四","周五","周六","周日"]
JOB = {"FineBI":"fanruan260524180643", "FineReport":"fanruan260524174632"}

log("=" * 108)
log("CPU 专题补充：逐节点分布 / 高峰结构 / 规律性验证 / FR 09-18 异常日对比")
log("=" * 108)

# ------------------------------------------------ ① 逐节点 CPU
log("\n" + "=" * 108)
log("【① 逐节点 CPU 分布 — 定位高峰由哪个节点贡献】")
log("=" * 108)
nodes = {}
for name, job in JOB.items():
    expr = '100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="idle"}[5m])))' % job
    ins = byinst(expr)
    nodes[name] = ins
    log("\n【%s】" % name)
    log("  节点                    均值     P50      P95      峰值")
    rows = []
    for inst, arr in ins.items():
        st = stats(arr)
        rows.append((inst, st))
    rows.sort(key=lambda r: -r[1]["mean"])
    for inst, st in rows:
        ip = inst.split(":")[0]
        log("  %-22s %6.2f%%  %6.2f%%  %6.2f%%  %6.2f%%" % (ip, st["mean"], st["p50"], st["p95"], st["max"]))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))

# ------------------------------------------------ ② 高峰时点的 CPU 结构
log("\n" + "=" * 108)
log("【② 高峰时点的 CPU 结构分解（user / sys / iowait / 其他）】")
log("=" * 108)
log("   说明：结构揭示 CPU 高的来源。user 高=应用计算；sys 高=内核/IO；iowait 高=等IO")
log("   注：以下数值为集群各节点平均值，均取该时刻点值（step=300s 已对齐）")

PEAKS = {
    "FineBI": [("09-16","21:05"),("09-17","08:15"),("09-18","20:35"),("09-17","17:35"),("09-22","08:15")],
    "FineReport": [("09-18","03:35"),("09-18","13:50"),("09-18","16:55"),("09-18","14:30"),("09-17","15:05")],
}
modes = {"user":"user%","system":"sys%","iowait":"iowait%","idle":"idle%","steal":"steal%","nice":"nice%"}
mode_data = {}
for name, job in JOB.items():
    md = {}
    for mk in modes:
        expr = '100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="%s"}[5m]))' % (job, mk)
        md[mk] = byinst2 = {}
        for s in q(expr).get("data",{}).get("result",[]):
            inst = s["metric"].get("instance","?")
            for ts, v in s.get("values",[]):
                try: f=float(v)
                except: continue
                if f!=f: continue
                md[mk].setdefault(int(ts), []).append(f)
    mode_data[name] = md

def nearest(d, target_year, mmdd, hhmm):
    """找与目标时刻最近的可用采样点"""
    mm, dd = mmdd.split("-")
    hh, mi = hhmm.split(":")
    tgt = dt.datetime(target_year, int(mm), int(dd), int(hh), int(mi))
    tgt_ep = int((tgt - dt.datetime(1970,1,1)).total_seconds())
    cand = sorted(d.keys(), key=lambda t: abs(t-tgt_ep))
    if not cand: return None, None
    t = cand[0]
    return t, sum(d[t])/len(d[t]) if d[t] else 0

YEAR = dt.datetime.fromtimestamp(END).year
for name in ("FineBI","FineReport"):
    log("\n【%s】" % name)
    log("  日期    时间     user%    sys%   iowait%   nice%   steal%     合计(1-idle)")
    for mmdd, hhmm in PEAKS[name]:
        vals = {}
        for mk in modes:
            t, v = nearest(mode_data[name][mk], YEAR, mmdd, hhmm)
            vals[mk] = v
        srv = vals.get("user",0)+vals.get("system",0)
        log("  %s  %s   %6.2f  %6.2f   %6.2f   %6.2f   %6.2f    %6.2f" % (
            mmdd, hhmm, vals.get("user",0), vals.get("system",0), vals.get("iowait",0),
            vals.get("nice",0), vals.get("steal",0), srv))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))

# ------------------------------------------------ ③ 规律性验证
log("\n" + "=" * 108)
log("【③ 规律性高峰验证 — 指定时点的 7 天命中情况】")
log("=" * 108)
for name in ("FineBI","FineReport"):
    ins = nodes[name]
    # 用集群整体
    expr = '100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="idle"}[5m])))' % JOB[name]
    allpts = {}
    for s in q(expr).get("data",{}).get("result",[]):
        for ts, v in s.get("values",[]):
            try: f=float(v)
            except: continue
            if f!=f: continue
            t=int(ts)
            allpts[t] = f if t not in allpts else max(allpts[t], f)
    log("\n【%s】" % name)
    for label, hh, mm in (("每日 21:0x 时段","21","05"), ("每日 08:1x 时段","08","15"),
                          ("每日 03:0x 时段","03","05")):
        hits = []
        for t, v in sorted(allpts.items()):
            td = dt.datetime.fromtimestamp(t)
            if td.strftime("%H")==hh and abs(int(td.strftime("%M"))-int(mm))<=4:
                hits.append((td, v))
        days = sorted(set(td.strftime("%m-%d") for td, _ in hits))
        if hits:
            vs = [v for _, v in hits]
            log("  %s : 命中 %d 天 (%s)  均值=%.2f%%  范围=%.2f~%.2f%%" % (
                label, len(days), ",".join(days), sum(vs)/len(vs), min(vs), max(vs)))
        else:
            log("  %s : 无命中" % label)

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))

# ------------------------------------------------ ④ FR 09-18 对比
log("\n" + "=" * 108)
log("【④ FineReport 09-18(周五) 异常日 vs 其他日 全天对比】")
log("=" * 108)
expr = '100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="idle"}[5m])))' % JOB["FineReport"]
byday = {}
for s in q(expr).get("data",{}).get("result",[]):
    for ts, v in s.get("values",[]):
        try: f=float(v)
        except: continue
        if f!=f: continue
        td = dt.datetime.fromtimestamp(int(ts))
        byday.setdefault(td.strftime("%m-%d"), []).append(f)
log("\n  日期    星期   日均     日峰值   >15%点数  >20%点数  样本")
for day in sorted(byday):
    arr = byday[day]
    td = dt.datetime.strptime("2026-"+day, "%Y-%m-%d")
    log("  %s  %s  %6.2f%%  %6.2f%%    %3d       %3d      %3d" % (
        day, WD[td.weekday()], sum(arr)/len(arr), max(arr),
        sum(1 for v in arr if v>15), sum(1 for v in arr if v>20), len(arr)))

log("\n【FineBI 同口径对比】")
expr = '100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="idle"}[5m])))' % JOB["FineBI"]
byday = {}
for s in q(expr).get("data",{}).get("result",[]):
    for ts, v in s.get("values",[]):
        try: f=float(v)
        except: continue
        if f!=f: continue
        td = dt.datetime.fromtimestamp(int(ts))
        byday.setdefault(td.strftime("%m-%d"), []).append(f)
log("\n  日期    星期   日均     日峰值   >15%点数  >20%点数  样本")
for day in sorted(byday):
    arr = byday[day]
    td = dt.datetime.strptime("2026-"+day, "%Y-%m-%d")
    log("  %s  %s  %6.2f%%  %6.2f%%    %3d       %3d      %3d" % (
        day, WD[td.weekday()], sum(arr)/len(arr), max(arr),
        sum(1 for v in arr if v>15), sum(1 for v in arr if v>20), len(arr)))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))
log("\n已写出: %s" % OUT)
