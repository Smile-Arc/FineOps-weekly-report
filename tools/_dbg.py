# -*- coding: utf-8 -*-
"""调试：打印每个实际 PromQL 并记录 HTTP 状态"""
import io, json, time, urllib.request, urllib.parse, http.cookiejar
BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_dbg.txt"
cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
L = []
def log(s=""):
    L.append(str(s))

body = json.dumps({"username":"admin","password":"CHANGE_ME_FINOPS_PASSWORD"}).encode()
OP.open(urllib.request.Request(BASE+"/ops/decision/login", data=body,
        headers={"Content-Type":"application/json"}), timeout=30).read()

NOW = int(time.time()); END = NOW-(NOW%3600); START = END-7*86400
def q(expr, step=300):
    url = BASE+"/ops/prometheus/api/v1/query_range?"+urllib.parse.urlencode(
        {"query":expr,"start":str(START),"end":str(END),"step":str(step)})
    try:
        r = OP.open(urllib.request.Request(url, headers={"Accept":"application/json"}), timeout=60)
        return r.status, r.read().decode("utf-8","replace")[:200]
    except Exception as e:
        return "ERR", str(e)

app = "FineBI XC正式环境"
# 测试 METHODS 里第一个表达式
tests = [
    'max(dec_load_score{target_belong_app="%s"}/1.2)' % app,
    'max(dec_load_score{target_belong_app="FineBI XC正式环境"}/1.2)',
    'sum(dec_session_live_count{target_belong_app="%s"})' % app,
    'max(100*process_memory_use_percent{target_belong_app="%s"})' % app,
    'max(100*rate(process_cpu_seconds_total{target_belong_app="%s"}[5m]))' % app,
    'max(sum by(instance)(increase(jvm_gc_collection_seconds_sum{target_belong_app="%s"}[2m])))' % app,
    'sum(increase(done_task_count{target_belong_app="%s"}[1m]))' % app,
    'sum(dec_session_live_count{target_belong_app="FineBI XC正式环境"})',
]
for e in tests:
    st, raw = q(e)
    log("HTTP %-4s | %s" % (st, e))
    log("          -> %s" % raw.replace("\n"," ")[:180])
    log("")

io.open(OUT,"w",encoding="utf-8").write("\n".join(L))
