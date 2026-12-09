# -*- coding: utf-8 -*-
"""深挖：① BI应用节点存活数掉到2的时间点与原因 ② FR为何无任务指标 ③ 各节点明细"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\load_dig.txt"

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
L = []
def log(s=""):
    print(s); L.append(str(s))

def login():
    body = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
    req = urllib.request.Request(BASE + "/ops/decision/login", data=body,
                                 headers={"Content-Type": "application/json"})
    return json.loads(OP.open(req, timeout=30).read().decode())

def q(expr, start=None, end=None, step=300):
    NOW = int(time.time()); END = NOW - (NOW % 3600)
    start = start or (END - 7*86400); end = end or END
    url = BASE + "/ops/prometheus/api/v1/query_range?" + urllib.parse.urlencode(
        {"query": expr, "start": str(start), "end": str(end), "step": str(step)})
    r = OP.open(urllib.request.Request(url, headers={"Accept": "application/json"}), timeout=60)
    return json.loads(r.read().decode("utf-8", "replace"))

def q_instant(expr):
    url = BASE + "/ops/prometheus/api/v1/query?" + urllib.parse.urlencode({"query": expr})
    r = OP.open(urllib.request.Request(url, headers={"Accept": "application/json"}), timeout=60)
    return json.loads(r.read().decode("utf-8", "replace"))

login()
NOW = int(time.time()); END = NOW - (NOW % 3600); START = END - 7*86400

# ------------------------------------------------------------------ Q1 节点存活数掉到2
log("=" * 78)
log("Q1. BI 应用节点存活数 — 掉到 2 的时间点")
log("=" * 78)
res = q('count(process_memory_use_percent{job=~".*app_schedule.*",target_belong_app="FineBI XC正式环境"})')
drops = []
for s in res.get("data", {}).get("result", []):
    prev = None
    for ts, v in s.get("values", []):
        f = float(v)
        if f < 3:
            drops.append((int(ts), f))
for t, v in drops:
    log("  %s  存活=%d" % (dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M"), v))
log("  掉线采样点数: %d / 2017" % len(drops))

# 找出哪些 instance 消失
log("\n  — 逐 instance 存活时间线（按 nodename/instance）—")
res2 = q('process_memory_use_percent{job=~".*app_schedule.*",target_belong_app="FineBI XC正式环境"}')
for s in res2.get("data", {}).get("result", []):
    m = s["metric"]
    vals = s.get("values", [])
    if not vals: continue
    ts0 = int(vals[0][0]); ts1 = int(vals[-1][0])
    log("  %-16s %-22s 点数=%-4d 起=%s 止=%s" % (
        m.get("nodename","?"), m.get("instance","?"), len(vals),
        dt.datetime.fromtimestamp(ts0).strftime("%m-%d %H:%M"),
        dt.datetime.fromtimestamp(ts1).strftime("%m-%d %H:%M")))

# ------------------------------------------------------------------ Q2 FR 任务指标
log("\n" + "=" * 78)
log("Q2. FR 任务类指标是否存在（换 label 探测）")
log("=" * 78)
for expr in [
    'count(running_task_count)',
    'count(running_task_count{target_belong_app="FineReport XC正式环境"})',
    'count(done_task_count{target_belong_app="FineReport XC正式环境"})',
    'count(queuing_task_count{target_belong_app="FineReport XC正式环境"})',
    'count(connectivity)',
    'count(connectivity{target_belong_app="FineReport XC正式环境"})',
]:
    try:
        r = q_instant(expr)
        n = len(r.get("data", {}).get("result", []))
        val = r["data"]["result"][0]["value"][1] if n else "-"
        log("  %-72s -> series=%s value=%s" % (expr[:72], n, val))
    except Exception as e:
        log("  %-72s -> ERR %s" % (expr[:72], e))

log("\n  — running_task_count 全部 label 组合 —")
r = q_instant('count by(target_belong_app)(running_task_count)')
for s in r.get("data", {}).get("result", []):
    log("    %s => %s" % (s["metric"], s["value"][1]))
log("\n  — connectivity 全部 label —")
r = q_instant('count by(target_belong_app,type)(connectivity)')
for s in r.get("data", {}).get("result", []):
    log("    %s => %s" % (s["metric"], s["value"][1]))

# ------------------------------------------------------------------ Q3 各服务器明细
log("\n" + "=" * 78)
log("Q3. 服务器节点明细（磁盘/内存 Top）")
log("=" * 78)
for name, job in (("BI", "fanruan260524180643"), ("FR", "fanruan260524174632")):
    log("\n  [%s] job=~%s.*" % (name, job))
    for label, expr in [
        ("CPU%", '100*(1-avg by(instance,nodename)(rate(node_cpu_seconds_total{job=~"%s.*",mode="idle"}[5m])))' % job),
        ("MEM%", '100*(1-node_memory_MemAvailable_bytes{job=~"%s.*"}/node_memory_MemTotal_bytes{job=~"%s.*"})' % (job, job)),
        ("DISK%", '100*(1-node_filesystem_avail_bytes{job=~"%s.*",fstype!~"tmpfs|rootfs"}/node_filesystem_size_bytes{job=~"%s.*",fstype!~"tmpfs|rootfs"})' % (job, job)),
    ]:
        try:
            r = q_instant('max by(instance,nodename)(' + expr + ')')
            for s in r.get("data", {}).get("result", []):
                log("    %-6s %-16s %-20s = %.2f" % (
                    label, s["metric"].get("nodename","?"), s["metric"].get("instance","?"),
                    float(s["value"][1])))
        except Exception as e:
            log("    %-6s ERR %s" % (label, e))

# ------------------------------------------------------------------ Q4 磁盘增长趋势
log("\n" + "=" * 78)
log("Q4. 服务器磁盘使用率 7天趋势（斜率判断增长）")
log("=" * 78)
for name, job in (("BI", "fanruan260524180643"), ("FR", "fanruan260524174632")):
    r = q('max(100*(1-node_filesystem_avail_bytes{job=~"%s.*",fstype!~"tmpfs|rootfs"}/node_filesystem_size_bytes{job=~"%s.*",fstype!~"tmpfs|rootfs"}))' % (job, job),
          step=3600)
    for s in r.get("data", {}).get("result", []):
        vals = s.get("values", [])
        if len(vals) < 2: continue
        head = sum(float(v) for _, v in vals[:24]) / min(24, len(vals))
        tail = sum(float(v) for _, v in vals[-24:]) / min(24, len(vals))
        log("  [%s] 首日均值=%.2f%%  末日均值=%.2f%%  7天变化=%+.2f pp  (当前=%.2f%%)"
            % (name, head, tail, tail-head, float(vals[-1][1])))

# ------------------------------------------------------------------ Q5 会话峰值时刻分布
log("\n" + "=" * 78)
log("Q5. 会话数按小时分布（工作日 9-18 点 vs 其他）")
log("=" * 78)
for name, app in (("BI", "FineBI XC正式环境"), ("FR", "FineReport XC正式环境")):
    r = q('sum(dec_session_live_count{target_belong_app="%s"})' % app, step=300)
    for s in r.get("data", {}).get("result", []):
        byh = {}
        for ts, v in s.get("values", []):
            h = dt.datetime.fromtimestamp(int(ts)).hour
            f = float(v)
            byh.setdefault(h, []).append(f)
        log("\n  [%s] 各小时平均值:" % name)
        for h in range(24):
            if h in byh:
                arr = byh[h]
                log("    %02d:00  avg=%-8.1f max=%-8.1f n=%d" % (
                    h, sum(arr)/len(arr), max(arr), len(arr)))

# ------------------------------------------------------------------ Q6 内存使用率异常
log("\n" + "=" * 78)
log("Q6. 应用内存使用率 >90% 的时间段")
log("=" * 78)
for name, app in (("BI", "FineBI XC正式环境"), ("FR", "FineReport XC正式环境")):
    r = q('max(process_memory_use_percent{target_belong_app="%s"})' % app)
    hi = []
    for s in r.get("data", {}).get("result", []):
        for ts, v in s.get("values", []):
            f = float(v)
            if f > 0.90:
                hi.append((int(ts), f))
    log("  [%s] >90%% 采样点数: %d / 2017" % (name, len(hi)))
    if hi:
        # 聚类成连续段
        segs = []
        cur = [hi[0]]
        for t, v in hi[1:]:
            if t - cur[-1][0] <= 600:
                cur.append((t, v))
            else:
                segs.append(cur); cur = [(t, v)]
        segs.append(cur)
        for sg in segs:
            log("      %s ~ %s  峰值=%.3f  时长=%.1f h" % (
                dt.datetime.fromtimestamp(sg[0][0]).strftime("%m-%d %H:%M"),
                dt.datetime.fromtimestamp(sg[-1][0]).strftime("%m-%d %H:%M"),
                max(x[1] for x in sg), (sg[-1][0]-sg[0][0])/3600.0))

with io.open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(L))
log("\n已写出: %s" % OUT)
