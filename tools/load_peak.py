# -*- coding: utf-8 -*-
"""补充 v3：① 峰值集中时段（会话>800 的时间清单） ② 工作日vs周末 ③ 异常事件时刻"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\load_peak.txt"
cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
L = []
def log(s=""):
    print(s); L.append(str(s))

body = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
OP.open(urllib.request.Request(BASE + "/ops/decision/login", data=body,
        headers={"Content-Type": "application/json"}), timeout=30).read()

NOW = int(time.time()); END = NOW - (NOW % 3600); START = END - 7*86400
def q(expr, step=300):
    url = BASE + "/ops/prometheus/api/v1/query_range?" + urllib.parse.urlencode(
        {"query": expr, "start": str(START), "end": str(END), "step": str(step)})
    r = OP.open(urllib.request.Request(url, headers={"Accept": "application/json"}), timeout=60)
    return json.loads(r.read().decode("utf-8", "replace"))

def merge(res):
    out = {}
    for s in res.get("data", {}).get("result", []):
        for ts, v in s.get("values", []):
            try: f = float(v)
            except: continue
            if f != f: continue
            t = int(ts)
            out[t] = max(out.get(t, -1e18), f)
    return out

WD = ["周一","周二","周三","周四","周五","周六","周日"]
log("=" * 100)
log("一、会话峰值时间清单（近 7 天 top20 时点）")
log("=" * 100)
for appname, app in (("FineBI", "FineBI XC正式环境"), ("FineReport", "FineReport XC正式环境")):
    m = merge(q('sum(dec_session_live_count{target_belong_app="%s"})' % app))
    pts = sorted(m.items(), key=lambda kv: -kv[1])[:20]
    log("\n【%s】top20：" % appname)
    for t, v in pts:
        d = dt.datetime.fromtimestamp(t)
        log("    %s %s %s:00  会话=%d" % (d.strftime("%m-%d"), WD[d.weekday()], d.strftime("%H:%M"), v))

log("\n" + "=" * 100)
log("二、工作日 vs 周末 负载对比（均值 / 峰值）")
log("=" * 100)
for appname, app in (("FineBI", "FineBI XC正式环境"), ("FineReport", "FineReport XC正式环境")):
    log("\n【%s】" % appname)
    for label, expr in [
        ("会话数",   'sum(dec_session_live_count{target_belong_app="%s"})' % app),
        ("负载评分", 'max(dec_load_score{target_belong_app="%s"}/1.2)' % app),
        ("内存%",   'max(100*process_memory_use_percent{target_belong_app="%s"})' % app),
        ("任务/min", 'sum(increase(done_task_count{target_belong_app="%s"}[1m]))' % app),
    ]:
        m = merge(q(expr))
        if not m: log("  %-8s 无数据" % label); continue
        wk, we = [], []
        for t, v in m.items():
            d = dt.datetime.fromtimestamp(t)
            (wk if d.weekday() < 5 else we).append((d, v))
        log("  %-8s 工作日: avg=%-8.2f peak=%-8.2f (n=%d)  |  周末: avg=%-8.2f peak=%-8.2f (n=%d)"
            % (label,
               sum(v for _, v in wk)/len(wk), max(v for _, v in wk), len(wk),
               sum(v for _, v in we)/len(we), max(v for _, v in we), len(we)))

log("\n" + "=" * 100)
log("三、异常事件候选：会话数骤降（相邻采样跌 >50%）")
log("=" * 100)
for appname, app in (("FineBI", "FineBI XC正式环境"), ("FineReport", "FineReport XC正式环境")):
    m = merge(q('sum(dec_session_live_count{target_belong_app="%s"})' % app))
    pts = sorted(m.items())
    log("\n【%s】" % appname)
    cnt = 0
    for i in range(1, len(pts)):
        pv, cv = pts[i-1][1], pts[i][1]
        if pv > 100 and cv < pv * 0.5:
            d = dt.datetime.fromtimestamp(pts[i][0])
            log("    %s  由 %d 骤降至 %d" % (d.strftime("%m-%d %H:%M"), pv, cv))
            cnt += 1
    if cnt == 0: log("    无（会话数无骤降）")

log("\n" + "=" * 100)
log("四、GC 长暂停事件（单点 GC 耗时 > 5s）")
log("=" * 100)
for appname, app in (("FineBI", "FineBI XC正式环境"), ("FineReport", "FineReport XC正式环境")):
    m = merge(q('max(sum by(instance)(increase(jvm_gc_collection_seconds_sum{target_belong_app="%s"}[2m])))' % app))
    hi = sorted([(t, v) for t, v in m.items() if v > 5.0])
    log("\n【%s】共 %d 次 >5s：" % (appname, len(hi)))
    for t, v in hi:
        log("    %s  GC耗时=%.1fs" % (dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M"), v))

with io.open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(L))
log("\n已写出: %s" % OUT)
