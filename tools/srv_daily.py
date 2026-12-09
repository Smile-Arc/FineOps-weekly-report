# -*- coding: utf-8 -*-
"""修正：① 时区对齐后复查 09-16 21:05 ② 按天汇总 CPU/内存/磁盘IO/网络 峰值与均值 ③ 逐实例日报"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar
BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\srv_daily.txt"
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
def merge(expr, agg=max):
    out = {}
    for s in q(expr).get("data",{}).get("result",[]):
        for ts, v in s.get("values",[]):
            try: f=float(v)
            except: continue
            if f!=f: continue
            t=int(ts); out[t] = f if t not in out else agg(out[t], f)
    return out

JOBS = {"BI":"fanruan260524180643","FR":"fanruan260524174632"}
DAYS = ["09-16","09-17","09-18","09-19","09-20","09-21","09-22","09-23"]

GROUPS = [
    ("【CPU】", [
        ("CPU使用率", '100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%%JOB%%.*",mode="idle"}[5m])))','%'),
        ("系统负载1m",'node_load1{job=~"%%JOB%%.*"}',''),
        ("系统负载5m",'node_load5{job=~"%%JOB%%.*"}',''),
        ("iowait",  '100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%%JOB%%.*",mode="iowait"}[5m]))','%'),
        ("sys",     '100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%%JOB%%.*",mode="system"}[5m]))','%'),
    ]),
    ("【内存】", [
        ("内存使用率",'100*(1-node_memory_MemAvailable_bytes{job=~"%%JOB%%.*"}/node_memory_MemTotal_bytes{job=~"%%JOB%%.*"})','%'),
        ("可用内存GB",'node_memory_MemAvailable_bytes{job=~"%%JOB%%.*"}/1024/1024/1024','GB'),
    ]),
    ("【磁盘I/O】", [
        ("读MB/s",  'sum by(instance)(rate(node_disk_read_bytes_total{job=~"%%JOB%%.*"}[5m]))/1024/1024','MB/s'),
        ("写MB/s",  'sum by(instance)(rate(node_disk_written_bytes_total{job=~"%%JOB%%.*"}[5m]))/1024/1024','MB/s'),
        ("读IOPS",  'sum by(instance)(rate(node_disk_reads_completed_total{job=~"%%JOB%%.*"}[5m]))','次/s'),
        ("写IOPS",  'sum by(instance)(rate(node_disk_writes_completed_total{job=~"%%JOB%%.*"}[5m]))','次/s'),
        ("IO繁忙度",'100*max by(instance)(rate(node_disk_io_time_seconds_total{job=~"%%JOB%%.*"}[5m]))','%'),
        ("I/O等待ms",'sum by(instance)(rate(node_disk_read_time_seconds_total{job=~"%%JOB%%.*"}[5m]))/clamp_min(sum by(instance)(rate(node_disk_reads_completed_total{job=~"%%JOB%%.*"}[5m])),0.001)*1000','ms'),
    ]),
    ("【网络】", [
        ("接收MB/s", 'sum by(instance)(rate(node_network_receive_bytes_total{job=~"%%JOB%%.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))/1024/1024','MB/s'),
        ("发送MB/s", 'sum by(instance)(rate(node_network_transmit_bytes_total{job=~"%%JOB%%.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))/1024/1024','MB/s'),
        ("收包/s",   'sum by(instance)(rate(node_network_receive_packets_total{job=~"%%JOB%%.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))','包/s'),
        ("发包/s",   'sum by(instance)(rate(node_network_transmit_packets_total{job=~"%%JOB%%.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))','包/s'),
        ("TCP连接数",'node_netstat_Tcp_CurrEstab{job=~"%%JOB%%.*"}','个'),
    ]),
    ("【磁盘空间】", [
        ("磁盘%",  '100*(1-node_filesystem_avail_bytes{job=~"%%JOB%%.*",fstype!~"tmpfs|rootfs"}/node_filesystem_size_bytes{job=~"%%JOB%%.*",fstype!~"tmpfs|rootfs"})','%'),
    ]),
]

for env, job in JOBS.items():
    log("\n" + "=" * 130)
    log("环境 %s  —  按天 峰值 / 均值" % env)
    log("=" * 130)
    for gname, items in GROUPS:
        log("\n%s" % gname)
        log("%-11s %s" % ("指标", "  ".join("%-14s" % d for d in DAYS)))
        for label, tpl, unit in items:
            m = merge(tpl.replace("%%JOB%%", job))
            if not m:
                log("%-11s (无数据)" % label); continue
            byd = {}
            for t, v in m.items():
                d = dt.datetime.fromtimestamp(t).strftime("%m-%d")
                byd.setdefault(d, []).append(v)
            cells = []
            for d in DAYS:
                if d in byd:
                    a = byd[d]
                    cells.append("%5.1f/%-8.1f" % (sum(a)/len(a), max(a)))
                else:
                    cells.append("%-14s" % "-")
            log("%-11s %s" % (label, "  ".join(cells)))
        log("  ↑ 格式：日均值/日峰值")

# ------------------------------------------------------------------ 逐实例日报（关键指标）
log("\n" + "=" * 130)
log("逐实例日报：CPU使用率 均值/峰值（定位哪台机器压力大）")
log("=" * 130)
for env, job in JOBS.items():
    log("\n【%s】" % env)
    for label, expr in [
        ("CPU%", '100*(1-avg by(instance,nodename)(rate(node_cpu_seconds_total{job=~"%%JOB%%.*",mode="idle"}[5m])))'),
        ("内存%", '100*(1-node_memory_MemAvailable_bytes{job=~"%%JOB%%.*"}/node_memory_MemTotal_bytes{job=~"%%JOB%%.*"})'),
        ("磁盘写MB/s", 'sum by(instance,nodename)(rate(node_disk_written_bytes_total{job=~"%%JOB%%.*"}[5m]))/1024/1024'),
        ("IO繁忙%", '100*max by(instance,nodename)(rate(node_disk_io_time_seconds_total{job=~"%%JOB%%.*"}[5m]))'),
    ]:
        res = q(expr.replace("%%JOB%%", job))
        rows = []
        for s in res.get("data",{}).get("result",[]):
            vs = [float(v) for _, v in s.get("values",[])]
            if not vs: continue
            rows.append((s["metric"].get("instance","?"), sum(vs)/len(vs), max(vs)))
        rows.sort(key=lambda r: -r[2])
        log("  %s：" % label)
        for inst, avg, mx in rows:
            log("     %-22s 均值=%-9.2f 峰值=%-9.2f" % (inst, avg, mx))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))
log("\n已写出: %s" % OUT)
