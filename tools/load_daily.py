# -*- coding: utf-8 -*-
"""补充分析 v2：① 逐日峰值/均值 ② 趋势回归 ③ 结构对比（用 %%APP%% 占位避免 format 冲突）"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\load_daily.txt"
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

def q(expr, step=300, days=7):
    NOW = int(time.time()); END = NOW - (NOW % 3600)
    START = END - days*86400
    url = BASE + "/ops/prometheus/api/v1/query_range?" + urllib.parse.urlencode(
        {"query": expr, "start": str(START), "end": str(END), "step": str(step)})
    r = OP.open(urllib.request.Request(url, headers={"Accept": "application/json"}), timeout=60)
    return json.loads(r.read().decode("utf-8", "replace"))

login()

def merge(res, agg=max):
    out = {}
    for s in res.get("data", {}).get("result", []):
        for ts, v in s.get("values", []):
            try: f = float(v)
            except: continue
            if f != f: continue
            t = int(ts)
            out[t] = f if t not in out else agg(out[t], f)
    return out

def build(tpl, app):
    return tpl.replace("%%APP%%", 'target_belong_app="%s"' % app)

METHODS = [
    ("负载评分%",   'max(dec_load_score{%%APP%%}/1.2)'),
    ("存活会话",    'sum(dec_session_live_count{%%APP%%})'),
    ("内存使用率%", 'max(100*process_memory_use_percent{%%APP%%})'),
    ("CPU使用率%",  'max(100*rate(process_cpu_seconds_total{%%APP%%}[5m]))'),
    ("GC耗时s/2m", 'max(sum by(instance)(increase(jvm_gc_collection_seconds_sum{%%APP%%}[2m])))'),
    ("任务完成/min",'sum(increase(done_task_count{%%APP%%}[1m]))'),
]
DAYS = ["09-16","09-17","09-18","09-19","09-20","09-21","09-22","09-23"]

log("=" * 108)
log("一、逐日 日均值 / 日峰值 对照（近 7 天）")
log("=" * 108)
for appname, app in (("FineBI", 'FineBI XC正式环境'), ("FineReport", 'FineReport XC正式环境')):
    log("\n【%s】" % appname)
    log("%-13s %s" % ("指标", "  ".join("%-20s" % d for d in DAYS)))
    for label, tpl in METHODS:
        m = merge(q(build(tpl, app)))
        if not m:
            log("%-13s (无数据)" % label); continue
        byd = {}
        for t, v in m.items():
            d = dt.datetime.fromtimestamp(t).strftime("%m-%d")
            byd.setdefault(d, []).append(v)
        cells = []
        for d in DAYS:
            if d in byd:
                arr = byd[d]
                cells.append("%6.1f/%-13.1f" % (sum(arr)/len(arr), max(arr)))
            else:
                cells.append("%-20s" % "-")
        log("%-13s %s" % (label, "  ".join(cells)))

log("\n" + "=" * 108)
log("二、7 天趋势线性回归（斜率 = 每天变化量）")
log("=" * 108)
def slope(pts):
    n = len(pts)
    if n < 10: return None
    sx = sum(range(n)); sy = sum(v for _, v in pts)
    sxx = sum(i*i for i in range(n)); sxy = sum(i*v for i, (_, v) in enumerate(pts))
    den = n*sxx - sx*sx
    return None if den == 0 else (n*sxy - sx*sy) / den

for appname, app in (("FineBI", "FineBI XC正式环境"), ("FineReport", "FineReport XC正式环境")):
    log("\n【%s】" % appname)
    for label, tpl in METHODS:
        m = merge(q(build(tpl, app), step=1800))
        if not m: log("  %-13s 无数据" % label); continue
        pts = sorted(m.items())
        sl = slope(pts)
        per_day = sl * (86400/1800) if sl is not None else 0
        first = sum(v for _, v in pts[:8])/8
        last = sum(v for _, v in pts[-8:])/8
        arrow = "↑上升" if per_day > 0.05 else ("↓下降" if per_day < -0.05 else "→平稳")
        log("  %-13s 首段均=%-9.2f 末段均=%-9.2f  斜率=%+8.3f/天  %s"
            % (label, first, last, per_day, arrow))

log("\n" + "=" * 108)
log("三、双应用负载结构对比（7 天 max / avg）")
log("=" * 108)
STRUCT = [
    ("会话数",     'sum(dec_session_live_count{%%APP%%})'),
    ("负载评分",   'max(dec_load_score{%%APP%%}/1.2)'),
    ("任务完成",   'sum(increase(done_task_count{%%APP%%}[1m]))'),
    ("CPU%",      'max(100*rate(process_cpu_seconds_total{%%APP%%}[5m]))'),
    ("内存%",     'max(100*process_memory_use_percent{%%APP%%})'),
    ("GC耗时s",   'max(sum by(instance)(increase(jvm_gc_collection_seconds_sum{%%APP%%}[2m])))'),
    ("Tomcat线程",'sum(threadPool_tomcat_current{%%APP%%})'),
    ("配置库连接",'sum(total_finedb_connection_used{%%APP%%})'),
    ("Redis连接", 'sum(redis_connection_used{%%APP%%})'),
    ("工程磁盘%", 'max(100*disk_use_project{%%APP%%}/clamp_min(disk_space_project{%%APP%%},1))'),
]
log("%-12s | %-26s | %-26s" % ("指标", "FineBI (max/avg)", "FineReport (max/avg)"))
log("-" * 74)
for label, tpl in STRUCT:
    row = []
    for app in ("FineBI XC正式环境", "FineReport XC正式环境"):
        m = merge(q(build(tpl, app)))
        if not m:
            row.append("%-26s" % "(无数据)")
        else:
            vs = list(m.values())
            row.append("%-26s" % ("%.1f / %.1f" % (max(vs), sum(vs)/len(vs))))
    log("%-12s | %s | %s" % (label, row[0], row[1]))

with io.open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(L))
log("\n已写出: %s" % OUT)
