# -*- coding: utf-8 -*-
"""最后核查：① BI load1 20+ 的时点 ② FR 磁盘空间 09-22/23 抬升 ③ 内存长期缓慢下降验证"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar
BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\srv_last.txt"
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

log("=" * 90)
log("Q1. BI 系统负载1m >10 的时点（全实例）")
log("=" * 90)
d = m_inst('node_load1{job=~"fanruan260524180643.*"}')
rows = []
for inst, s in d.items():
    for t, v in s.items():
        if v > 10: rows.append((t, inst, v))
for t, inst, v in sorted(rows):
    log("   %s  %-20s  load1=%.2f" % (dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M"), inst, v))
log("   合计 %d 条" % len(rows))

log("\n" + "=" * 90)
log("Q2. FR 磁盘空间 09-22 23:35 与 09-23 抬升定位")
log("=" * 90)
d2 = m_inst('100*(1-node_filesystem_avail_bytes{job=~"fanruan260524174632.*",fstype!~"tmpfs|rootfs"}/node_filesystem_size_bytes{job=~"fanruan260524174632.*",fstype!~"tmpfs|rootfs"})')
for inst in sorted(d2.keys()):
    s = sorted(d2[inst].items())
    log("\n   %s  首=%.2f 末=%.2f  最大=%.2f" % (inst, s[0][1], s[-1][1], max(v for _,v in s)))
    mx = max(s, key=lambda kv: kv[1])
    log("      峰值@%s = %.2f%%" % (dt.datetime.fromtimestamp(mx[0]).strftime("%m-%d %H:%M"), mx[1]))
    for t, v in s:
        td = dt.datetime.fromtimestamp(t)
        if td.minute == 0 and td.hour in (0,6,12,18):
            log("        %s = %.2f" % (td.strftime("%m-%d %H:%M"), v))

log("\n" + "=" * 90)
log("Q3. 内存长期趋势：可用内存 逐日 00:00 值（BI 四台 / FR 三台）")
log("=" * 90)
for name, job in (("BI","fanruan260524180643"),("FR","fanruan260524174632")):
    log("\n[%s]" % name)
    d3 = m_inst('node_memory_MemAvailable_bytes{job=~"%s.*"}/1024/1024/1024' % job)
    days = ["09-17","09-18","09-19","09-20","09-21","09-22","09-23"]
    log("   %-20s %s" % ("实例", "  ".join("%-8s" % d for d in days)))
    for inst in sorted(d3.keys()):
        cells = []
        for dstr in days:
            tgt = dt.datetime.strptime("2026-%s 00:00" % dstr, "%Y-%m-%d %H:%M")
            T = int((tgt - dt.datetime(1970,1,1)).total_seconds())
            v = d3[inst].get(T)
            cells.append("%-8s" % ("%.2f" % v if v is not None else "-"))
        log("   %-20s %s" % (inst, "  ".join(cells)))
    # 斜率
    arr = []
    for inst, s in d3.items():
        pts = sorted(s.items())
        if len(pts) < 10: continue
        n=len(pts); sx=sum(range(n)); sy=sum(v for _,v in pts)
        sxx=sum(i*i for i in range(n)); sxy=sum(i*v for i,(_,v) in enumerate(pts))
        den=n*sxx-sx*sx
        if den:
            sl=(n*sxy-sx*sy)/den * (86400/300)
            log("   %-20s 日变化 = %+.3f GB/天" % (inst, sl))

log("\n" + "=" * 90)
log("Q4. 网络收包速率 >30000 包/s 的时点（判断大批量传输）")
log("=" * 90)
for name, job in (("BI","fanruan260524180643"),("FR","fanruan260524174632")):
    d4 = m_inst('sum by(instance)(rate(node_network_receive_packets_total{job=~"%s.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))' % job)
    rows=[]
    for inst, s in d4.items():
        for t,v in s.items():
            if v > 30000: rows.append((t,inst,v))
    log("\n[%s] 共 %d 条：" % (name, len(rows)))
    for t,inst,v in sorted(rows)[:40]:
        log("   %s  %-20s  %.0f 包/s" % (dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M"), inst, v))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))
log("\n已写出: %s" % OUT)
