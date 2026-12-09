# -*- coding: utf-8 -*-
"""CPU 补充 3（只读）：核数 / 30.30%尖峰的真实节点归属（精确时间戳对齐）"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\cpu_node3.txt"
cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
L=[]; 
def log(s=""): print(s); L.append(str(s))

body = json.dumps({"username":"admin","password":"CHANGE_ME_FINOPS_PASSWORD"}).encode()
OP.open(urllib.request.Request(BASE+"/ops/decision/login", data=body,
        headers={"Content-Type":"application/json"}), timeout=30).read()
NOW=int(time.time()); END=NOW-(NOW%3600); START=END-7*86400

def q(expr, start=START, end=END, step=300):
    url = BASE+"/ops/prometheus/api/v1/query_range?"+urllib.parse.urlencode(
        {"query":expr,"start":str(start),"end":str(end),"step":str(step)})
    r = OP.open(urllib.request.Request(url, headers={"Accept":"application/json"}), timeout=90)
    return json.loads(r.read().decode("utf-8","replace"))

def qinst(expr):
    out={}
    for s in q(expr).get("data",{}).get("result",[]):
        inst=s["metric"].get("instance","?").split(":")[0]
        arr=[]
        for ts,v in s.get("values",[]):
            try: f=float(v)
            except: continue
            if f!=f: continue
            arr.append((int(ts),f))
        out[inst]=sorted(arr)
    return out

WD=["周一","周二","周三","周四","周五","周六","周日"]
JOB={"FineBI":"fanruan260524180643","FineReport":"fanruan260524174632"}
YEAR=dt.datetime.fromtimestamp(END).year

log("="*100)
log("CPU 补充 3：精确对齐的逐节点峰值归属")
log("="*100)

# 核数：用 idle 模式的时间序列条数
log("\n【核数探测】")
for name,job in JOB.items():
    r=q('node_cpu_seconds_total{job=~"%s.*",mode="idle"}'%job, start=END-3600, end=END, step=300)
    cnt={}
    for s in r.get("data",{}).get("result",[]):
        ip=s["metric"].get("instance","?").split(":")[0]
        cnt[ip]=cnt.get(ip,0)+1
    log("  %s: %s"%(name, cnt))

# 找出集群 CPU 的 Top 峰值点，及其逐节点分解
for name,job in JOB.items():
    log("\n"+"="*100)
    log("【%s】集群 CPU Top10 时点 + 逐节点分解"%name)
    log("="*100)
    per = qinst('100*(1-avg by(instance)(rate(node_cpu_seconds_total{job=~"%s.*",mode="idle"}[5m])))'%job)
    # 集群序列 = 同时间戳取各节点最大值（与主脚本 series(max) 一致）
    cl={}
    for ip,arr in per.items():
        for t,v in arr:
            cl[t]=max(cl.get(t,0),v)
    top=sorted(cl.items(), key=lambda kv:-kv[1])[:10]
    ips=sorted(per)
    log("  时间                "+"".join("%-13s"%i for i in ips)+"集群max")
    for t,v in top:
        row=[]
        for ip in ips:
            d=dict(per[ip])
            row.append("%-13s"%("%.2f"%d[t] if t in d else "-"))
        td=dt.datetime.fromtimestamp(t)
        log("  %s %s %s:%s  %s%.2f"%(td.strftime("%m-%d"),WD[td.weekday()],
            td.strftime("%H"),td.strftime("%M"),"".join(row),v))

with io.open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L))
log("\n已写出: %s"%OUT)
