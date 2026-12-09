# -*- coding: utf-8 -*-
"""在 QUERY STRING 里枚举 name 的真实参数名"""
import io, os, json, time, urllib.parse
import urllib.request, http.cookiejar, urllib.error
import http.cookiejar as cjmod

BASE = "http://10.0.0.10"; HOST = "10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_dl_discover4.txt"
SAVE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\logs"
os.makedirs(SAVE, exist_ok=True)
L = []
def log(s=""): print(s); L.append(str(s))

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
TOKEN = [None]
def add_cookie(n, v, p="/"):
    cj.set_cookie(cjmod.Cookie(0, n, v, None, False, HOST, True, False, p, True,
                               False, None, False, None, None, {}))
def send(method, path, data=None, ctype=None, timeout=300):
    h = {"Authorization": "Bearer " + (TOKEN[0] or ""), "X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + "/ops/decision", "Accept": "application/json, text/plain, */*",
         "Transencryptlevel": "1",
         "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0"}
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

# 建短任务
START, END = "2026-10-13 02:00:00", "2026-10-13 02:59:59"
st, hd, bd = send("POST", "/ops/decision/ops/log/node",
                  json.dumps({"start": START, "end": END, "type": "OPERATION",
                              "logInfo": {"type": "OPERATION", "store": "FILE"}}).encode(), "application/json")
web = next(s for s in jb(bd)["data"] if s["service"] == "bi7-web")
NODE0 = web["nodes"][0]["name"]
payload = {"start": START, "end": END, "type": "OPERATION",
           "logInfo": {"type": "OPERATION", "store": "FILE"},
           "serviceNodes": [{"service": "bi7-web", "type": None, "serviceLogType": None,
                             "nodes": web["nodes"], "logType": ["fanruan.log"], "extra": False}]}
st, hd, bd = send("POST", "/ops/decision/ops/log/compress/fanruanlog",
                  json.dumps(payload).encode(), "application/json")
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
log("【A】query string 里枚举参数名（type=OPERATION 固定）")
log("=" * 96)
KEYS = ["name", "logName", "fileName", "filename", "id", "taskId", "logFileName",
        "path", "logPath", "node", "nodeName", "service"]
VALS = [TASK, "fanruan.log", "logs.zip", NODE0]
hit = None
for k in KEYS:
    for v in VALS:
        q = urllib.parse.urlencode({"type": "OPERATION", k: v})
        st, hd, bd = send("POST", DL + "?" + q)
        msg = bd.decode("utf-8", "replace")[:110].replace("\n", " ")
        ok = "Name is null" not in msg
        log("  %-12s=%-32s HTTP %-4s %s" % (k, v[:32], st, ("★ " if ok else "  ") + msg))
        if st == 200 and len(bd) > 500:
            hit = (DL + "?" + q, hd, bd); log("     ★★★ 命中！"); break
    if hit: break

log("\n" + "=" * 96)
log("【B】name 作为 path 变量")
log("=" * 96)
if not hit:
    for v in (TASK, "logs.zip", "fanruan.log"):
        for suffix in ("", "/"):
            u = DL + "/" + urllib.parse.quote(v) + suffix + "?type=OPERATION"
            st, hd, bd = send("POST", u)
            msg = bd.decode("utf-8", "replace")[:100].replace("\n", " ")
            log("  POST %-64s HTTP %-4s %s" % (u.replace("/ops/decision/ops/log", "")[:64], st, msg))
            if st == 200 and len(bd) > 500:
                hit = (u, hd, bd); log("     ★★★ 命中！"); break
        if hit: break

log("\n" + "=" * 96)
log("【C】multipart/form-data 试一次")
log("=" * 96)
if not hit:
    BOUND = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
    for v in (TASK, "logs.zip"):
        parts = []
        for k, val in (("name", v), ("type", "OPERATION")):
            parts.append("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (BOUND, k, val))
        parts.append("--%s--\r\n" % BOUND)
        body = "".join(parts).encode()
        st, hd, bd = send("POST", DL, body, "multipart/form-data; boundary=" + BOUND)
        msg = bd.decode("utf-8", "replace")[:110].replace("\n", " ")
        log("  multipart name=%-24s HTTP %-4s %s" % (v[:24], st, msg))
        if st == 200 and len(bd) > 500:
            hit = (DL, hd, bd); log("     ★★★ 命中！"); break

if hit:
    u, hd, bd = hit
    ct = hd.get("Content-Type") or ""; cd = hd.get("Content-Disposition") or ""
    log("\n★ 成功！ URL=%s" % u)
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
