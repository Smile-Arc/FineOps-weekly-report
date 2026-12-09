# -*- coding: utf-8 -*-
"""探测 1GB 限制：用 /download/check 对不同天数区间做预检（快，不压缩）"""
import io, json, datetime as dt
import urllib.request, urllib.parse, http.cookiejar
import http.cookiejar as cjmod

BASE = "http://10.0.0.10"; HOST = "10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_limit_probe.txt"
L = []
def log(s=""): print(s); L.append(str(s))

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
TOKEN = [None]
b = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
r = OP.open(urllib.request.Request(BASE + "/ops/decision/login", data=b,
           headers={"Content-Type": "application/json"}), timeout=30)
TOKEN[0] = json.loads(r.read().decode())["data"]["accessToken"]
cj.set_cookie(cjmod.Cookie(0, "opsClusterID", "3ba7b499-d9a6-4a4a-b2b5-ce5f54f1ea57",
                           None, False, HOST, True, False, "/", True, False, None, False, None, None, {}))

def jpost(path, obj):
    h = {"Authorization": "Bearer " + TOKEN[0], "X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + "/ops/decision", "Accept": "application/json, text/plain, */*",
         "Content-Type": "application/json", "Origin": BASE}
    r = OP.open(urllib.request.Request(BASE + path, data=json.dumps(obj, ensure_ascii=False).encode(),
                                       headers=h), timeout=120)
    return json.loads(r.read().decode("utf-8", "replace"))

def node_info(s, e):
    j = jpost("/ops/decision/ops/log/node",
              {"start": s, "end": e, "type": "OPERATION",
               "logInfo": {"type": "OPERATION", "store": "FILE"}})
    web = next(x for x in j["data"] if x["service"] == "bi7-web")
    return web["nodes"]

log("=" * 96)
log("【1GB 限制探测】对 2026-10-01 起的 N 天区间做预检")
log("=" * 96)
log("  说明: overSizeLogTypes 非空 = 该日志类型超限；overflow/超限阈值由平台配置")
log("")
log("  天数  区间                         ok     overSizeLogTypes            其他")
for nd in (1, 2, 3, 4, 5, 7):
    s = dt.date(2026, 10, 1)
    e = s + dt.timedelta(days=nd - 1)
    S, E = "%s 00:00:00" % s.isoformat(), "%s 23:59:59" % e.isoformat()
    nodes = node_info(S, E)
    j = jpost("/ops/decision/ops/log/download/check",
              {"start": S, "end": E, "type": "OPERATION",
               "logInfo": {"type": "OPERATION", "store": "FILE"},
               "serviceNodes": [{"service": "bi7-web", "type": None, "serviceLogType": None,
                                 "nodes": nodes, "logType": ["fanruan.log"], "extra": False}]})
    d = (j.get("data") or [{}])[0]
    chk = d.get("check") or [{}]
    c0 = chk[0]
    extra = {k: v for k, v in c0.items()
             if k not in ("node", "ok", "emptyLogTypes", "overSizeLogTypes", "insufficientPrivilegeLogTypes")}
    log("  %3d   %s ~ %s   %-5s  %-28s %s" % (
        nd, s.isoformat(), e.isoformat(), str(d.get("ok")),
        json.dumps(c0.get("overSizeLogTypes"), ensure_ascii=False)[:28],
        json.dumps(extra, ensure_ascii=False)[:60]))
    log("        (各节点) " + " | ".join(
        "%s ok=%s over=%s" % (n.get("node"), n.get("ok"),
                              json.dumps(n.get("overSizeLogTypes"), ensure_ascii=False))
        for n in chk))

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % OUT)
