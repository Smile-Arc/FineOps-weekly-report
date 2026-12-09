# -*- coding: utf-8 -*-
import io, json, time, urllib.request, urllib.parse, http.cookiejar
BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_dbg2.txt"
cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
L = []
body = json.dumps({"username":"admin","password":"CHANGE_ME_FINOPS_PASSWORD"}).encode()
OP.open(urllib.request.Request(BASE+"/ops/decision/login", data=body,
        headers={"Content-Type":"application/json"}), timeout=30).read()
NOW = int(time.time()); END = NOW-(NOW%3600); START = END-7*86400
def q(expr, step=300):
    url = BASE+"/ops/prometheus/api/v1/query_range?"+urllib.parse.urlencode(
        {"query":expr,"start":str(START),"end":str(END),"step":str(step)})
    try:
        r = OP.open(urllib.request.Request(url, headers={"Accept":"application/json"}), timeout=60)
        return r.status
    except Exception as e:
        return "ERR:"+str(e)

STRUCT = [
    ("会话数",     'sum(dec_session_live_count{{app}})'),
    ("负载评分",   'max(dec_load_score{{app}}/1.2)'),
    ("任务完成",   'sum(increase(done_task_count{{app}}[1m]))'),
    ("CPU%",      'max(100*rate(process_cpu_seconds_total{{app}}[5m]))'),
    ("内存%",     'max(100*process_memory_use_percent{{app}})'),
    ("GC耗时s",   'max(sum by(instance)(increase(jvm_gc_collection_seconds_sum{{app}}[2m])))'),
    ("Tomcat线程",'sum(threadPool_tomcat_current{{app}})'),
    ("配置库连接",'sum(total_finedb_connection_used{{app}})'),
    ("Redis连接", 'sum(redis_connection_used{{app}})'),
]
for label, tpl in STRUCT:
    for app in ("FineBI XC正式环境", "FineReport XC正式环境"):
        expr = tpl.format(app='target_belong_app="%s"' % app)
        L.append("HTTP %-8s | %-12s | %s" % (q(expr), label, expr))

io.open(OUT,"w",encoding="utf-8").write("\n".join(L))
