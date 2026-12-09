# -*- coding: utf-8 -*-
"""发现 fanruan.log 下载接口的正确参数（用短时段加速）"""
import io, os, json, time, sys, base64, datetime as dt, re
import urllib.request, urllib.parse, http.cookiejar, urllib.error
import http.cookiejar as cjmod

BASE = "http://10.0.0.10"; HOST = "10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_dl_discover.txt"
L = []
def log(s=""): print(s); L.append(str(s))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0")
cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
TOKEN = [None]

def add_cookie(n, v, path="/"):
    cj.set_cookie(cjmod.Cookie(0, n, v, None, False, HOST, True, False, path, True,
                               False, None, False, None, None, {}))

def H(extra=None):
    h = {"Authorization": "Bearer " + (TOKEN[0] or ""),
         "X-Requested-With": "XMLHttpRequest", "Referer": BASE + "/ops/decision",
         "Accept": "application/json, text/plain, */*",
         "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8", "User-Agent": UA,
         "Transencryptlevel": "1"}
    if extra: h.update(extra)
    return h

def call(method, path, body=None, timeout=180):
    data, h = None, H()
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode()
        h["Content-Type"] = "application/json"; h["Origin"] = BASE
    try:
        r = OP.open(urllib.request.Request(BASE + path, data=data, headers=h), timeout=timeout)
        return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()
    except Exception as e:
        return -1, {}, str(e).encode()

def jb(b):
    try: return json.loads(b.decode("utf-8", "replace"))
    except Exception: return None

# 登录 + cookie
b = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
r = OP.open(urllib.request.Request(BASE + "/ops/decision/login", data=b,
           headers={"Content-Type": "application/json"}), timeout=30)
TOKEN[0] = json.loads(r.read().decode())["data"]["accessToken"]
add_cookie("opsClusterID", "3ba7b499-d9a6-4a4a-b2b5-ce5f54f1ea57")
log("登录 + opsClusterID OK")

# 用短时段（1 小时）加速
DAY, SH = sys.argv[1] if len(sys.argv) > 1 else "2026-10-13", "02"
START, END = "%s %s:00:00" % (DAY, SH), "%s %s:59:59" % (DAY, SH)
log("时段: %s ~ %s  (1 小时，仅用于试参数)" % (START, END))

st, hd, b = call("POST", "/ops/decision/ops/log/node",
                 {"start": START, "end": END, "type": "OPERATION",
                  "logInfo": {"type": "OPERATION", "store": "FILE"}})
web = next(s for s in jb(b)["data"] if s["service"] == "bi7-web")
payload = {"start": START, "end": END, "type": "OPERATION",
           "logInfo": {"type": "OPERATION", "store": "FILE"},
           "serviceNodes": [{"service": "bi7-web", "type": None, "serviceLogType": None,
                             "nodes": web["nodes"], "logType": ["fanruan.log"], "extra": False}]}
st, hd, b = call("POST", "/ops/decision/ops/log/compress/fanruanlog", payload)
TASK = jb(b)["data"]
log("task id = %s" % TASK)

t0 = time.time()
while time.time() - t0 < 600:
    st, hd, b = call("GET", "/ops/decision/ops/log/compress/fanruanlog/status?id=" + TASK)
    s = (jb(b) or {}).get("data", {}).get("status")
    if s in ("SUCCESS", "FAIL", "FAILED", "ERROR"):
        log("终态=%s  (%.1fs)" % (s, time.time() - t0)); break
    time.sleep(2)

log("\n" + "=" * 96)
log("【探测下载接口：先看 /download/fanruanlog 的 400 报错内容】")
log("=" * 96)
for method in ("GET", "POST"):
    for q in ({"id": TASK}, {"taskId": TASK}, {"fileName": TASK}, {},
              {"type": "fanruanlog"}, {"id": TASK, "type": "fanruanlog"}):
        path = "/ops/decision/ops/log/download/fanruanlog" + ("?" + urllib.parse.urlencode(q) if q else "")
        st, hd, b = call(method, path, body={} if method == "POST" else None)
        ct = (hd.get("Content-Type") or "")[:40]
        log("  %-4s %-62s HTTP %-4s ct=%-40s len=%-8d %s" % (
            method, path.replace("/ops/decision/ops/log", ""), st, ct, len(b),
            b.decode("utf-8", "replace")[:180].replace("\n", " ") if st != 200 or len(b) < 600 else "(二进制)"))
        if st == 200 and len(b) > 1000:
            log("      ★★★ HTTP 200 且体积大 → 命中！")
            io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\logs\_probe_hit.bin", "wb").write(b)
            log("      已存 output/logs/_probe_hit.bin")
            io.open(OUT, "w", encoding="utf-8").write("\n".join(L)); sys.exit(0)

log("\n" + "=" * 96)
log("【其他候选路径（含 POST 变量体）】")
log("=" * 96)
MORE = [
    "/ops/decision/ops/log/download?taskId=%s",
    "/ops/decision/ops/log/download?fileName=%s",
    "/ops/decision/ops/log/compress/fanruanlog/download?taskId=%s",
    "/ops/decision/ops/log/compress/fanruanlog/download?fileName=%s",
    "/ops/decision/ops/log/compress/fanruanlog/download?taskId=%s&id=%s",
]
for c in MORE:
    u = (c % ((TASK,) * c.count("%s")))
    st, hd, b = call("GET", u)
    ct = (hd.get("Content-Type") or "")[:40]
    log("  GET  %-62s HTTP %-4s ct=%-40s len=%d" % (
        u.replace("/ops/decision/ops/log", ""), st, ct, len(b)))
    if st == 200 and len(b) > 1000:
        log("      ★★★ 命中！")
        io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\logs\_probe_hit.bin", "wb").write(b)
        io.open(OUT, "w", encoding="utf-8").write("\n".join(L)); sys.exit(0)

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % OUT)
