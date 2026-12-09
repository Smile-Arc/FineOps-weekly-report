# -*- coding: utf-8 -*-
"""
CPU 专题补充 2（只读）：
① 高峰时点逐节点 CPU（确认是哪台机器冲高）
② 应用 CPU 占整机比例（判断是否帆软 JVM 导致）
③ 核数探测（node_cpu_seconds_total count）
④ 系统进程 vs 应用进程 对比（CPU 被谁吃掉）
"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\cpu_node2.txt"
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

WD = ["周一","周二","周三","周四","周五","周六","周日"]
JOB = {"FineBI":"fanruan260524180643", "FineReport":"fanruan260524174632"}
APP = {"FineBI":"FineBI XC正式环境", "FineReport":"FineReport XC正式环境"}
YEAR = dt.datetime.fromtimestamp(END).year

log("=" * 108)
log("CPU 专题补充 2：高峰逐节点定位 / 应用占比 / 核数 / CPU 归属")
log("=" * 108)

# ------------------------------------------------ 核数
log("\n" + "=" * 108)
log("【① 各节点 CPU 核数（count of cpu mode series）】")
log("=" * 108)
for name, job in JOB.items():
    r = q('count by(instance)(node_cpu_seconds_total{job=~"%s.*",mode="idle"})' % job, step=3600)
    log("\n【%s】" % name)
    vals = {}
    for s in r.get("data",{}).get("result",[]):
        ip = s["metric"].get("instance","?").split(":")[0]
        try: v = float(s["value"][1])
        except: v = 0
        vals[ip] = v
        log("  %-18s %d 核" % (ip, v))

# ------------------------------------------------ 高峰逐节点
log("\n" + "=" * 108)
log("【② 高峰时点 逐节点 CPU%（确认哪台机器冲高，非集群平均）】")
log("=" * 108)

PEAKS = {
    "FineBI": [("09-16","21:05"),("09-17","08:15"),("09-17","21:35"),("09-17","17:35"),("09-18","20:35")],
    "FineReport": [("09-18","03:35"),("09-18","13:50"),("09-18","16:55"),("09-17","15:05"),("09-18","14:30")],
}
for name, job in JOB.items():
    ins = byinst('100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="idle"}[5m])))' % job)
    log("\n【%s】" % name)
    log("  日期    时间    " + "".join("%-14s" % i.split(":")[0] for i in sorted(ins)))
    for mmdd, hhmm in PEAKS[name]:
        mm, dd = mmdd.split("-"); hh, mi = hhmm.split(":")
        tgt = int((dt.datetime(YEAR,int(mm),int(dd),int(hh),int(mi)) - dt.datetime(1970,1,1)).total_seconds())
        row = []
        for inst in sorted(ins):
            pts = ins[inst]
            cand = sorted(pts, key=lambda x: abs(x[0]-tgt))
            row.append("%-14.2f" % (cand[0][1] if cand else 0))
        log("  %s  %s    " % (mmdd, hhmm) + "".join(row))

# ------------------------------------------------ 应用 CPU 占比
log("\n" + "=" * 108)
log("【③ 应用 CPU（JVM）占整机比例 — 判断 CPU 高峰是否由帆软造成】")
log("=" * 108)
log("   说明：app_share% = JVM单核% ÷ (整机CPU% × 核数) × 100")
log("   若占比 ≈100% → CPU 全被帆软吃掉；若占比 <<10% → 另有元凶（系统进程/备份/扫描等）")

CORES = {"FineBI": {}, "FineReport": {}}
for name, job in JOB.items():
    r = q('count by(instance)(node_cpu_seconds_total{job=~"%s.*",mode="idle"})' % job, step=3600)
    for s in r.get("data",{}).get("result",[]):
        ip = s["metric"].get("instance","?").split(":")[0]
        try: CORES[name][ip] = int(float(s["value"][1]))
        except: CORES[name][ip] = 0

for name in ("FineBI","FineReport"):
    job, app = JOB[name], APP[name]
    srv = byinst('100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="idle"}[5m])))' % job)
    # 应用 CPU：按实例取（target_belong_app）
    apx = q('100*rate(process_cpu_seconds_total{target_belong_app="%s"}[5m])' % app)
    apps = {}
    for s in apx.get("data",{}).get("result",[]):
        inst = s["metric"].get("instance","?")
        for ts, v in s.get("values",[]):
            try: f=float(v)
            except: continue
            if f!=f: continue
            apps.setdefault(inst, {})[int(ts)] = f
    log("\n【%s】节点核数与整机均值：" % name)
    for ip in sorted(srv):
        tot = 0.0
        for ts, v in srv[ip]: tot += v
        avg = tot/len(srv[ip]) if srv[ip] else 0
        log("   %-16s %2d 核   整机CPU均值=%.2f%%   P50=%.2f%%   峰值=%.2f%%" % (
            ip, CORES[name].get(ip,0), avg,
            sorted(v for _,v in srv[ip])[len(srv[ip])//2] if srv[ip] else 0,
            max(v for _,v in srv[ip]) if srv[ip] else 0))
    log("   应用 JVM 进程（按 instance）：")
    for inst in sorted(apps):
        vs = sorted(apps[inst].values())
        if not vs: continue
        log("     %-22s 均值=%.2f%%  P95=%.2f%%  峰值=%.2f%%" % (
            inst.split(":")[0], sum(vs)/len(vs), vs[int(len(vs)*0.95)], vs[-1]))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))
log("\n已写出: %s" % OUT)
