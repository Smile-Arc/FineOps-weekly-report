# -*- coding: utf-8 -*-
"""核查周期性事件：BI 每日 21:05-21:35 / FR 每日 03:05-03:40；以及 09-16 21:05 极端值"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar
BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\srv_evt.txt"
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
def m_inst(expr):
    out = {}
    for s in q(expr).get("data",{}).get("result",[]):
        inst = s["metric"].get("instance","?")
        for ts, v in s.get("values",[]):
            try: f=float(v)
            except: continue
            if f!=f: continue
            out.setdefault(inst,{})[int(ts)] = f
    return out

log("=" * 100)
log("Q1. BI 每日 21:05-21:40 磁盘写入（验证是否为每日定时任务）")
log("=" * 100)
d = m_inst('sum by(instance)(rate(node_disk_written_bytes_total{job=~"fanruan260524180643.*"}[5m]))/1024/1024')
log("时刻                " + "  ".join("%-11s" % i.replace("10.136.13.",".") for i in sorted(d.keys())))
for day in ["09-16","09-17","09-18","09-19","09-20","09-21","09-22","09-23"]:
    for hhmm in ["21:05","21:10","21:15","21:20","21:25","21:30","21:35","21:40"]:
        tgt = dt.datetime.strptime("2026-%s %s" % (day, hhmm), "%Y-%m-%d %H:%M")
        T = int((tgt - dt.datetime(1970,1,1)).total_seconds())
        cells = []
        for inst in sorted(d.keys()):
            v = d[inst].get(T)
            cells.append("%-11s" % ("%.1f" % v if v is not None else "-"))
        log("%s %s  %s" % (day, hhmm, "  ".join(cells)))

log("\n" + "=" * 100)
log("Q2. FR 每日 02:05-03:40 磁盘写入 + iowait（验证每日定时任务）")
log("=" * 100)
d2 = m_inst('sum by(instance)(rate(node_disk_written_bytes_total{job=~"fanruan260524174632.*"}[5m]))/1024/1024')
iw = m_inst('100*avg by(instance)(rate(node_cpu_seconds_total{job=~"fanruan260524174632.*",mode="iowait"}[5m]))')
log("时刻                " + "  ".join("%-15s" % i.replace("10.136.13.",".") for i in sorted(d2.keys())))
for day in ["09-16","09-17","09-18","09-19","09-20","09-21","09-22","09-23"]:
    for hhmm in ["02:05","02:10","03:05","03:10","03:15","03:35","03:40"]:
        tgt = dt.datetime.strptime("2026-%s %s" % (day, hhmm), "%Y-%m-%d %H:%M")
        T = int((tgt - dt.datetime(1970,1,1)).total_seconds())
        cells = []
        for inst in sorted(d2.keys()):
            w = d2[inst].get(T); i = iw.get(inst,{}).get(T)
            cells.append("%-15s" % ("%.1f/%.1f" % (w, i) if w is not None else "-"))
        log("%s %s  %s" % (day, hhmm, "  ".join(cells)))
log("  ↑ 格式：写MB/s / iowait%")

log("\n" + "=" * 100)
log("Q3. 09-16 21:05 BI 极端值复核（各实例，含 iowait/load/网络）")
log("=" * 100)
T0 = int((dt.datetime(2026,9,16,21,5) - dt.datetime(1970,1,1)).total_seconds())
for label, expr in [
    ("CPU%",   '100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"fanruan260524180643.*",mode="idle"}[5m])))'),
    ("iowait%",'100*avg by(instance)(rate(node_cpu_seconds_total{job=~"fanruan260524180643.*",mode="iowait"}[5m]))'),
    ("load1",  'node_load1{job=~"fanruan260524180643.*"}'),
    ("load5",  'node_load5{job=~"fanruan260524180643.*"}'),
    ("写MB/s", 'sum by(instance)(rate(node_disk_written_bytes_total{job=~"fanruan260524180643.*"}[5m]))/1024/1024'),
    ("写IOPS", 'sum by(instance)(rate(node_disk_writes_completed_total{job=~"fanruan260524180643.*"}[5m]))'),
    ("IO繁忙%",'100*max by(instance)(rate(node_disk_io_time_seconds_total{job=~"fanruan260524180643.*"}[5m]))'),
    ("收MB/s", 'sum by(instance)(rate(node_network_receive_bytes_total{job=~"fanruan260524180643.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))/1024/1024'),
]:
    d3 = m_inst(expr)
    log("\n  %s" % label)
    for inst in sorted(d3.keys()):
        near = sorted([(t,v) for t,v in d3[inst].items() if T0-600 <= t <= T0+900])
        if near:
            log("    %-20s %s" % (inst, " ".join("%s=%.1f" % (dt.datetime.fromtimestamp(t).strftime("%H:%M"),v) for t,v in near)))

log("\n" + "=" * 100)
log("Q4. BI 09-16 21:05 前后的应用侧关联（会话/任务/GC）")
log("=" * 100)
for label, expr in [
    ("BI会话数", 'sum(dec_session_live_count{target_belong_app="FineBI XC正式环境"})'),
    ("BI任务/min",'sum(increase(done_task_count{target_belong_app="FineBI XC正式环境"}[1m]))'),
    ("BI GC耗时", 'max(sum by(instance)(increase(jvm_gc_collection_seconds_sum{target_belong_app="FineBI XC正式环境"}[2m])))'),
    ("BI内存%",  'max(100*process_memory_use_percent{target_belong_app="FineBI XC正式环境"})'),
]:
    m = {}
    for s in q(expr).get("data",{}).get("result",[]):
        for ts,v in s.get("values",[]):
            try: f=float(v)
            except: continue
            if f!=f: continue
            t=int(ts); m[t] = f if t not in m else max(m[t],f)
    near = sorted([(t,v) for t,v in m.items() if T0-900 <= t <= T0+1800])
    log("\n  %s" % label)
    log("    " + " ".join("%s=%.1f" % (dt.datetime.fromtimestamp(t).strftime("%H:%M"),v) for t,v in near))

log("\n" + "=" * 100)
log("Q5. 磁盘空间异常抬升（BI 09-18 71.3% / 09-21 68.6% / 09-23 72.0%）定位到实例")
log("=" * 100)
d5 = m_inst('100*(1-node_filesystem_avail_bytes{job=~"fanruan260524180643.*",fstype!~"tmpfs|rootfs"}/node_filesystem_size_bytes{job=~"fanruan260524180643.*",fstype!~"tmpfs|rootfs"})')
for inst in sorted(d5.keys()):
    series = sorted(d5[inst].items())
    log("\n  %s  首=%.2f%% 末=%.2f%%" % (inst, series[0][1], series[-1][1]))
    # 只打印每天 04:00 和 12:00 的点，看趋势
    for t, v in series:
        td = dt.datetime.fromtimestamp(t)
        if td.hour in (0, 4, 12) and td.minute == 0:
            log("     %s = %.2f%%" % (td.strftime("%m-%d %H:%M"), v))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))
log("\n已写出: %s" % OUT)
