# -*- coding: utf-8 -*-
"""
服务器整体负载分析（近一周，只读）
覆盖：CPU / 内存 / 磁盘I/O / 网络流量 / 磁盘空间 / 负载
按天汇总峰值与均值，识别异常波动时段
输出：tools/srv_week.json + tools/srv_week.txt
"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT_J = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\srv_week.json"
OUT_T = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\srv_week.txt"

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
L = []
def log(s=""):
    print(s); L.append(str(s))

def login():
    body = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
    req = urllib.request.Request(BASE + "/ops/decision/login", data=body,
                                 headers={"Content-Type": "application/json"})
    return OP.open(req, timeout=30).read()

def q_range(expr, start, end, step):
    url = BASE + "/ops/prometheus/api/v1/query_range?" + urllib.parse.urlencode(
        {"query": expr, "start": str(start), "end": str(end), "step": str(step)})
    r = OP.open(urllib.request.Request(url, headers={"Accept": "application/json"}), timeout=90)
    return json.loads(r.read().decode("utf-8", "replace"))

login()
NOW = int(time.time()); END = NOW - (NOW % 3600); START = END - 7*86400
STEP = 300
log("窗口: %s ~ %s (step=%ds)" % (
    dt.datetime.fromtimestamp(START).strftime("%Y-%m-%d %H:%M"),
    dt.datetime.fromtimestamp(END).strftime("%Y-%m-%d %H:%M"), STEP))

JOBS = {
    "BI": "fanruan260524180643",
    "FR": "fanruan260524174632",
}
BI_IP = ["10.136.13.183", "10.136.13.138", "10.136.13.10", "10.136.13.160"]
FR_IP = ["10.136.13.21", "10.136.13.184", "10.136.13.80"]

# ------------------------------------------------------------------ 指标定义
# key, 名称, promql 模板(%%JOB%% 占位), 单位, 聚合方向
METRICS = [
    # ---- CPU ----
    ("cpu_util",   "CPU使用率",
     '100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%%JOB%%.*",mode="idle"}[5m])))', "%", "max"),
    ("cpu_load1",  "系统负载1分钟",
     'node_load1{job=~"%%JOB%%.*"}', "", "max"),
    ("cpu_load5",  "系统负载5分钟",
     'node_load5{job=~"%%JOB%%.*"}', "", "max"),
    ("cpu_iowait", "CPU iowait占比",
     '100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%%JOB%%.*",mode="iowait"}[5m]))', "%", "max"),
    ("cpu_sys",    "CPU sys占比",
     '100*avg by(instance)(rate(node_cpu_seconds_total{job=~"%%JOB%%.*",mode="system"}[5m]))', "%", "max"),
    # ---- 内存 ----
    ("mem_util",   "内存使用率",
     '100*(1-node_memory_MemAvailable_bytes{job=~"%%JOB%%.*"}/node_memory_MemTotal_bytes{job=~"%%JOB%%.*"})', "%", "max"),
    ("mem_avail",  "可用内存",
     'node_memory_MemAvailable_bytes{job=~"%%JOB%%.*"}/1024/1024/1024', "GB", "min"),
    ("mem_cached", "缓存占用",
     '(node_memory_Cached_bytes{job=~"%%JOB%%.*"}+node_memory_Buffers_bytes{job=~"%%JOB%%.*"})/1024/1024/1024', "GB", "max"),
    ("swap_util",  "Swap使用率",
     '100*(1-node_memory_SwapFree_bytes{job=~"%%JOB%%.*"}/clamp_min(node_memory_SwapTotal_bytes{job=~"%%JOB%%.*"},1))', "%", "max"),
    # ---- 磁盘 I/O ----
    ("disk_read",  "磁盘读取速率",
     'sum by(instance)(rate(node_disk_read_bytes_total{job=~"%%JOB%%.*"}[5m]))/1024/1024', "MB/s", "max"),
    ("disk_write", "磁盘写入速率",
     'sum by(instance)(rate(node_disk_written_bytes_total{job=~"%%JOB%%.*"}[5m]))/1024/1024', "MB/s", "max"),
    ("disk_read_iops", "磁盘读IOPS",
     'sum by(instance)(rate(node_disk_reads_completed_total{job=~"%%JOB%%.*"}[5m]))', "次/s", "max"),
    ("disk_write_iops","磁盘写IOPS",
     'sum by(instance)(rate(node_disk_writes_completed_total{job=~"%%JOB%%.*"}[5m]))', "次/s", "max"),
    ("disk_await", "磁盘平均I/O等待",
     'sum by(instance)(rate(node_disk_read_time_seconds_total{job=~"%%JOB%%.*"}[5m]))/clamp_min(sum by(instance)(rate(node_disk_reads_completed_total{job=~"%%JOB%%.*"}[5m])),0.001)*1000', "ms", "max"),
    ("disk_util",  "磁盘I/O繁忙度",
     '100*max by(instance)(rate(node_disk_io_time_seconds_total{job=~"%%JOB%%.*"}[5m]))', "%", "max"),
    # ---- 磁盘空间 ----
    ("fs_util",    "磁盘空间使用率",
     '100*(1-node_filesystem_avail_bytes{job=~"%%JOB%%.*",fstype!~"tmpfs|rootfs"}/node_filesystem_size_bytes{job=~"%%JOB%%.*",fstype!~"tmpfs|rootfs"})', "%", "max"),
    ("inode_util", "Inode使用率",
     'node_inodeinfo_usePercent{job=~"%%JOB%%.*",mountpoint="/"}', "%", "max"),
    # ---- 网络 ----
    ("net_rx",     "网络接收速率",
     'sum by(instance)(rate(node_network_receive_bytes_total{job=~"%%JOB%%.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))/1024/1024', "MB/s", "max"),
    ("net_tx",     "网络发送速率",
     'sum by(instance)(rate(node_network_transmit_bytes_total{job=~"%%JOB%%.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))/1024/1024', "MB/s", "max"),
    ("net_rx_pps", "网络接收包速率",
     'sum by(instance)(rate(node_network_receive_packets_total{job=~"%%JOB%%.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))', "包/s", "max"),
    ("net_tx_pps", "网络发送包速率",
     'sum by(instance)(rate(node_network_transmit_packets_total{job=~"%%JOB%%.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))', "包/s", "max"),
    ("net_err",    "网络错误包速率",
     'sum by(instance)(rate(node_network_receive_errs_total{job=~"%%JOB%%.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))', "个/s", "max"),
    ("net_drop",   "网络丢包速率",
     'sum by(instance)(rate(node_network_receive_drop_total{job=~"%%JOB%%.*",device!~"lo|veth.*|docker.*|br-.*"}[5m]))', "个/s", "max"),
    ("net_tcp",    "TCP已建立连接数",
     'node_netstat_Tcp_CurrEstab{job=~"%%JOB%%.*"}', "个", "max"),
    # ---- 进程/句柄 ----
    ("fd_util",    "文件句柄使用率",
     '100*node_filefd_allocated{job=~"%%JOB%%.*"}/clamp_min(node_filefd_maximum{job=~"%%JOB%%.*"},1)', "%", "max"),
]

def fetch(expr):
    """返回 {ts: max值}（跨 instance 取最大）"""
    res = q_range(expr, START, END, STEP)
    out = {}
    if res.get("status") != "success":
        return None
    for s in res.get("data", {}).get("result", []):
        for ts, v in s.get("values", []):
            try: f = float(v)
            except: continue
            if f != f: continue
            t = int(ts)
            out[t] = f if t not in out else max(out[t], f)
    return out or None

def per_instance(expr):
    """返回 {instance: {ts: val}}"""
    res = q_range(expr, START, END, STEP)
    out = {}
    for s in res.get("data", {}).get("result", []):
        inst = s["metric"].get("instance", "?")
        for ts, v in s.get("values", []):
            try: f = float(v)
            except: continue
            if f != f: continue
            out.setdefault(inst, {})[int(ts)] = f
    return out

DATA = {"window": {"start": START, "end": END, "step": STEP}, "envs": {}}

for env, job in JOBS.items():
    log("\n" + "=" * 96)
    log("环境 %s (job=~%s.*)" % (env, job))
    log("=" * 96)
    ed = {}
    for key, name, tpl, unit, _ in METRICS:
        expr = tpl.replace("%%JOB%%", job)
        m = fetch(expr)
        if not m:
            log("  [--] %-18s 无数据" % name)
            ed[key] = None
            continue
        vs = list(m.values())
        tmax = max(m, key=lambda t: m[t])
        tmin = min(m, key=lambda t: m[t])
        ed[key] = {"name": name, "unit": unit, "expr": expr,
                   "ts": sorted(m.keys()), "vals": [m[t] for t in sorted(m.keys())],
                   "max": max(vs), "min": min(vs), "avg": sum(vs)/len(vs),
                   "tmax": tmax, "tmin": tmin, "n": len(vs)}
        log("  [OK] %-18s n=%-5d max=%-11.2f avg=%-11.2f min=%-11.2f 峰值@%s %s"
            % (name, len(vs), max(vs), sum(vs)/len(vs), min(vs),
               dt.datetime.fromtimestamp(tmax).strftime("%m-%d %H:%M"), unit))
    DATA["envs"][env] = ed

with io.open(OUT_J, "w", encoding="utf-8") as f:
    json.dump(DATA, f, ensure_ascii=False)
with io.open(OUT_T, "w", encoding="utf-8") as f:
    f.write("\n".join(L))
log("\n已写出: %s" % OUT_J)
