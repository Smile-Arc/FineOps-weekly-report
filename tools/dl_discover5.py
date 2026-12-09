# -*- coding: utf-8 -*-
"""试嵌套 JSON 结构 + 全量载荷，拿下 name 字段"""
import io, os, json, time, urllib.parse
import urllib.request, http.cookiejar, urllib.error
import http.cookiejar as cjmod

BASE = "http://10.0.0.10"; HOST = "10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_dl_discover5.txt"
SAVE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\logs"
os.makedirs(SAVE, exist_ok=True)
L = []
def log(s=""): print(s); L.append(str(s))

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
TOKEN = [None]
def add_cookie(n, v, p="/"):
    cj.set_cookie(cjmod.Cookie(0, n, v, None, False, HOST, True, False, p, True, False, None, False, None, None, {}))
def send(method, path, data=None, ctype=None, timeout=300):
    h = {"Authorization": "Bearer " + (TOKEN[0] or ""), "X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + "/ops/decision", "Accept": "application/json, text/plain, */*",
         "Transencryptlevel": "1",
         "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0"}
    if ctype: h["Content-Type"] = ctype; h["Origin"] = BASE
    try:
        r = OP.open(urllib.request.Request(BASE + path, data=data, headers=h, method=method), timeout=timeout)
        return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()
    except Exception as e:
        return -1, {}, str(e).encode()
def jb(b):
    try: return json.loads(b.decode("utf-8", "replace"))
    except Exception: return None

b = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
r = OP.open(urllib.request.Request(BASE + "/ops/decision/login", data=b,
           headers={"Content-Type": "application/json"}), timeout=30)
TOKEN[0] = json.loads(r.read().decode())["data"]["accessToken"]
add_cookie("opsClusterID", "3ba7b499-d9a6-4a4a-b2b5-ce5f54f1ea57")
log("登录 + opsClusterID OK")

START, END = "2026-10-13 02:00:00", "2026-10-13 02:59:59"
st, hd, bd = send("POST", "/ops/decision/ops/log/node",
                  json.dumps({"start": START, "end": END, "type": "OPERATION",
                              "logInfo": {"type": "OPERATION", "store": "FILE"}}).encode(), "application/json")
web = next(s for s in jb(bd)["data"] if s["service"] == "bi7-web")
NODE0 = web["nodes"][0]["name"]
svc_nodes = [{"service": "bi7-web", "type": None, "serviceLogType": None,
              "nodes": web["nodes"], "logType": ["fanruan.log"], "extra": False}]
base_payload = {"start": START, "end": END, "type": "OPERATION",
                "logInfo": {"type": "OPERATION", "store": "FILE"}, "serviceNodes": svc_nodes}
st, hd, bd = send("POST", "/ops/decision/ops/log/compress/fanruanlog",
                  json.dumps(base_payload).encode(), "application/json")
TASK = jb(bd)["data"]
log("task id = %s" % TASK)
t0 = time.time()
while time.time() - t0 < 600:
    st, hd, bd = send("GET", "/ops/decision/ops/log/compress/fanruanlog/status?id=" + TASK)
    s = (jb(bd) or {}).get("data", {}).get("status")
    if s in ("SUCCESS", "FAIL", "FAILED", "ERROR"): log("终态=%s" % s); break
    time.sleep(2)

DL = "/ops/decision/ops/log/download/fanruanlog"
log("\n" + "=" * 96)
log("【试各种 JSON 结构】")
log("=" * 96)
VALS = [TASK, "fanruan.log", "logs.zip", NODE0, "fanruan"]
BODIES = []
for v in VALS:
    BODIES += [
        ("logInfo.name", {"logInfo": {"name": v}, "type": "OPERATION"}),
        ("logInfo.full", {"logInfo": {"name": v, "type": "OPERATION", "store": "FILE"}, "type": "OPERATION"}),
        ("names[]",      {"names": [v], "type": "OPERATION"}),
        ("fileNames[]",  {"fileNames": [v], "type": "OPERATION"}),
        ("logNames[]",   {"logNames": [v], "type": "OPERATION"}),
        ("data.name",    {"data": {"name": v}, "type": "OPERATION"}),
        ("nameInPayload", dict(base_payload, name=v)),
        ("logInfo+name",  dict(base_payload, logInfo={"name": v, "type": "OPERATION", "store": "FILE"})),
    ]
hit = None
for tag, obj in BODIES:
    st, hd, bd = send("POST", DL, json.dumps(obj, ensure_ascii=False).encode(), "application/json")
    msg = bd.decode("utf-8", "replace")[:130].replace("\n", " ")
    ok = "Name is null" not in msg
    log("  %-14s HTTP %-4s %s %s" % (tag, st, "★" if ok else " ", msg))
    if st == 200 and len(bd) > 500:
        hit = (DL, hd, bd, tag); log("     ★★★★ 命中！"); break

if hit:
    u, hd, bd, tag = hit
    ct = hd.get("Content-Type") or ""; cd = hd.get("Content-Disposition") or ""
    log("\n★ 成功！ tag=%s" % tag)
    log("  ct=%s  cd=%s  len=%d (%.2f MB)" % (ct, cd, len(bd), len(bd) / 1048576.0))
    import re
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd or "", re.I)
    fn = urllib.parse.unquote(m.group(1)).strip() if m else "logs.zip"
    fp = os.path.join(SAVE, re.sub(r'[\\/:*?"<>|]', "_", fn))
    io.open(fp, "wb").write(bd)
    log("  已保存: %s" % fp)
else:
    log("\n✗ 仍未命中")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % OUT)
