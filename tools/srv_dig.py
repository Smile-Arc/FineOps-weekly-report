# -*- coding: utf-8 -*-
"""核查：① Swap=100% 是否为 SwapTotal=0 假象 ② 09-16 21:05 多指标同时冲顶事件 ③ 磁盘I/O与网络尖峰归因"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar
BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\srv_dig.txt"
cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
L = []
def log(s=""):
    print(s); L.append(str(s))
body = json.dumps({"username":"admin","password":"CHANGE_ME_FINOPS_PASSWORD"}).encode()
OP.open(urllib.request.Request(BASE+"/ops/decision/login", data=body,
        headers={"Content-Type":"application/json"}), timeout=30).read()

NOW = int(time.time()); END = NOW-(NOW%3600); START = END-7*86400
def q(expr, step=300):
    url = BASE+"/ops/prometheus/api/v1/query_range?"+urllib.parse.urlencode(
        {"query":expr,"start":str(START),"end":str(END),"step":str(step)})
    r = OP.open(urllib.request.Request(url, headers={"Accept":"application/json"}), timeout=90)
    return json.loads(r.read().decode("utf-8","replace"))
def qi(expr):
    url = BASE+"/ops/prometheus/api/v1/query?"+urllib.parse.urlencode({"query":expr})
    r = OP.open(urllib.request.Request(url, headers={"Accept":"application/json"}), timeout=90)
    return json.loads(r.read().decode("utf-8","replace"))

def m_inst(expr, agg=max):
    res = q(expr); out = {}
    for s in res.get("data",{}).get("result",[]):
        inst = s["metric"].get("instance","?")
        for ts, v in s.get("values",[]):
            try: f=float(v)
            except: continue
            if f!=f: continue
            d = out.setdefault(inst, {})
            t=int(ts); d[t] = f if t not in d else agg(d[t], f)
    return out

log("=" * 90)
log("Q1. Swap 真相：SwapTotal 是否为 0")
log("=" * 90)
for name, job in (("BI","fanruan260524180643"),("FR","fanruan260524174632")):
    log("\n[%s]" % name)
    for label, expr in [
        ("SwapTotal(GB)", 'node_memory_SwapTotal_bytes{job=~"%s.*"}/1024/1024/1024' % job),
        ("SwapFree(GB)",  'node_memory_SwapFree_bytes{job=~"%s.*"}/1024/1024/1024' % job),
        ("SwapCached",    'node_memory_SwapCached_bytes{job=~"%s.*"}' % job),
    ]:
        try:
            r = qi('max by(instance)(' + expr + ')')
            rs = r.get("data",{}).get("result",[])
            if not rs:
                log("   %-14s 无 series" % label); continue
            for s in rs:
                log("   %-14s %-22s = %.3f" % (label, s["metric"].get("instance","?"), float(s["value"][1])))
        except Exception as e:
            log("   %-14s ERR %s" % (label, e))

log("\n" + "=" * 90)
log("Q2. 09-16 21:05 BI 多指标同时冲顶 — 逐指标该时刻值 + 前后半小时")
log("=" * 90)
T0 = 1789558200  # will verify below
import calendar
# 2026-09-16 21:05 本地时间 = ?  用 datetime 反推
target = dt.datetime(2026,9,16,21,5)
T0 = int((target - dt.datetime(1970,1,1)).total_seconds())
log("目标时刻 epoch=%d (%s)" % (T0, target))
job = "fanruan260524180643"
for label, expr in [
    ("CPU使用率%",    '100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="idle"}[5m])))' % job),
    ("系统负载1m",    'node_load1{job=~"%s.*"}' % job),
    ("系统负载5m",    'node_load5{job=~"%s.*"}' % job),
    ("iowait%",      '100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="iowait"}[5m]))' % job),
    ("sys%",         '100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="system"}[5m]))' % job),
    ("磁盘写IOPS",    'sum by(instance)(rate(node_disk_writes_completed_total{job=~"%s.*"}[5m]))' % job),
    ("磁盘写MB/s",    'sum by(instance)(rate(node_disk_written_bytes_total{job=~"%s.*"}[5m]))/1024/1024' % job),
    ("磁盘I/O繁忙%",  '100*max by(instance)(rate(node_disk_io_time_seconds_total{job=~"%s.*"}[5m]))' % job),
]:
    d = m_inst(expr)
    log("\n  %s" % label)
    for inst, series in sorted(d.items()):
        # 取 T0 前后 30 分钟
        near = sorted([(t, v) for t, v in series.items() if abs(t-T0) <= 1800])
        if near:
            seg = " ".join("%s=%.2f" % (dt.datetime.fromtimestamp(t).strftime("%H:%M"), v) for t, v in near)
            log("    %-20s %s" % (inst, seg))

log("\n" + "=" * 90)
log("Q3. 磁盘写入速率异常高值清单（BI >80MB/s，FR >50MB/s）")
log("=" * 90)
for name, job, thr in (("BI","fanruan260524180643",80),("FR","fanruan260524174632",50)):
    d = m_inst('sum by(instance)(rate(node_disk_written_bytes_total{job=~"%s.*"}[5m]))/1024/1024' % job)
    log("\n[%s] >%dMB/s 的时点：" % (name, thr))
    evts = []
    for inst, series in d.items():
        for t, v in series.items():
            if v > thr: evts.append((t, inst, v))
    for t, inst, v in sorted(evts):
        log("    %s  %-20s  %.1f MB/s" % (dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M"), inst, v))
    if not evts: log("    无")

log("\n" + "=" * 90)
log("Q4. 网络接收速率 Top10 时点（判断是否有传输任务）")
log("=" * 90)
for name, job in (("BI","fanruan260524180643"),("FR","fanruan260524174632")):
    d = m_inst('sum by(instance)(rate(node_network_receive_bytes_total{job=~"%s.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))/1024/1024' % job)
    allpts = []
    for inst, series in d.items():
        for t, v in series.items(): allpts.append((v, t, inst))
    allpts.sort(reverse=True)
    log("\n[%s] Top10：" % name)
    for v, t, inst in allpts[:10]:
        log("    %s  %-20s  %.2f MB/s" % (dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M"), inst, v))

log("\n" + "=" * 90)
log("Q5. CPU iowait 高值时段（>10%）逐条")
log("=" * 90)
for name, job in (("BI","fanruan260524180643"),("FR","fanruan260524174632")):
    d = m_inst('100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="iowait"}[5m]))' % job)
    log("\n[%s]：" % name)
    evts = []
    for inst, series in d.items():
        for t, v in series.items():
            if v > 10: evts.append((t, inst, v))
    for t, inst, v in sorted(evts)[:60]:
        log("    %s  %-20s  iowait=%.1f%%" % (dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M"), inst, v))
    log("    合计 %d 条" % len(evts))

log("\n" + "=" * 90)
log("Q6. 磁盘I/O繁忙度 >80% 时段")
log("=" * 90)
for name, job in (("BI","fanruan260524180643"),("FR","fanruan260524174632")):
    d = m_inst('100*max by(instance)(rate(node_disk_io_time_seconds_total{job=~"%s.*"}[5m]))' % job)
    log("\n[%s]：" % name)
    evts = []
    for inst, series in d.items():
        for t, v in series.items():
            if v > 80: evts.append((t, inst, v))
    for t, inst, v in sorted(evts):
        log("    %s  %-20s  繁忙度=%.1f%%" % (dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M"), inst, v))
    if not evts: log("    无")

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))
log("\n已写出: %s" % OUT)
