# -*- coding: utf-8 -*-
"""确定 name 的传参方式（form / json / multipart）+ 取值"""
import io, os, json, time, urllib.parse
import urllib.request, http.cookiejar, urllib.error
import http.cookiejar as cjmod

BASE = "http://10.0.0.10"; HOST = "10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_dl_discover3.txt"
SAVE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\logs"
os.makedirs(SAVE, exist_ok=True)
L = []
def log(s=""): print(s); L.append(str(s))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0")
cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
TOKEN = [None]
def add_cookie(n, v, p="/"):
    cj.set_cookie(cjmod.Cookie(0, n, v, None, False, HOST, True, False, p, True,
                               False, None, False, None, None, {}))
def H(extra=None):
    h = {"Authorization": "Bearer " + (TOKEN[0] or ""), "X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + "/ops/decision", "Accept": "application/json, text/plain, */*",
         "User-Agent": UA, "Transencryptlevel": "1"}
    if extra: h.update(extra)
    return h

def send(path, data=None, ctype=None, timeout=300, method="POST"):
    h = H()
    if ctype: h["Content-Type"] = ctype; h["Origin"] = BASE
    try:
        r = OP.open(urllib.request.Request(BASE + path, data=data, headers=h,
                                           method=method), timeout=timeout)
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
DL = "/ops/decision/ops/log/download/fanruanlog"

# 先建一个短任务拿 id
START, END = "2026-10-13 02:00:00", "2026-10-13 02:59:59"
st, hd, bd = send("/ops/decision/ops/log/node",
                  json.dumps({"start": START, "end": END, "type": "OPERATION",
                              "logInfo": {"type": "OPERATION", "store": "FILE"}}).encode(),
                  "application/json")
web = next(s for s in jb(bd)["data"] if s["service"] == "bi7-web")
NODES = [n["name"] for n in web["nodes"]]
payload = {"start": START, "end": END, "type": "OPERATION",
           "logInfo": {"type": "OPERATION", "store": "FILE"},
           "serviceNodes": [{"service": "bi7-web", "type": None, "serviceLogType": None,
                             "nodes": web["nodes"], "logType": ["fanruan.log"], "extra": False}]}
st, hd, bd = send("/ops/decision/ops/log/compress/fanruanlog",
                  json.dumps(payload).encode(), "application/json")
TASK = jb(bd)["data"]
log("task id = %s   节点=%s" % (TASK, NODES))
t0 = time.time()
while time.time() - t0 < 600:
    st, hd, bd = send("/ops/decision/ops/log/compress/fanruanlog/status?id=" + TASK, method="GET")
    s = (jb(bd) or {}).get("data", {}).get("status")
    if s in ("SUCCESS", "FAIL", "FAILED", "ERROR"):
        log("终态=%s (%.1fs)" % (s, time.time() - t0)); break
    time.sleep(2)

log("\n" + "=" * 96)
log("【A】把 name/type 放 POST body（form 编码）")
log("=" * 96)
NAMES = [TASK, "logs.zip", "fanruan.log", NODES[0], "fanruan"]
for nm in NAMES:
    body = urllib.parse.urlencode({"name": nm, "type": "OPERATION"}).encode()
    st, hd, bd = send(DL, body, "application/x-www-form-urlencoded")
    log("  form name=%-30s HTTP %-4s len=%-8d %s" % (
        nm[:30], st, len(bd), bd.decode("utf-8", "replace")[:120].replace("\n", " ")))
    if st == 200 and len(bd) > 500:
        log("     ★★★ 命中！"); s_ = (st, hd, bd, "form:" + nm); break
else:
    s_ = None

log("\n" + "=" * 96)
log("【B】把 name/type 放 POST body（JSON）")
log("=" * 96)
if not s_:
    for nm in NAMES:
        st, hd, bd = send(DL, json.dumps({"name": nm, "type": "OPERATION"}).encode(), "application/json")
        log("  json name=%-30s HTTP %-4s len=%-8d %s" % (
            nm[:30], st, len(bd), bd.decode("utf-8", "replace")[:120].replace("\n", " ")))
        if st == 200 and len(bd) > 500:
            log("     ★★★ 命中！"); s_ = (st, hd, bd, "json:" + nm); break

log("\n" + "=" * 96)
log("【C】换参数名（body 里试 id / fileName / logName / taskId）")
log("=" * 96)
if not s_:
    for key in ("id", "fileName", "logName", "taskId", "name"):
        for val in (TASK, "fanruan.log", "logs.zip"):
            st, hd, bd = send(DL, urllib.parse.urlencode({key: val, "type": "OPERATION"}).encode(),
                              "application/x-www-form-urlencoded")
            msg = bd.decode("utf-8", "replace")[:100].replace("\n", " ")
            log("  %-10s=%-28s HTTP %-4s %s" % (key, val[:28], st, msg))
            if st == 200 and len(bd) > 500:
                log("     ★★★ 命中！"); s_ = (st, hd, bd, key + ":" + val); break
        if s_:
            break

if s_:
    st, hd, bd, how = s_
    ct = (hd.get("Content-Type") or "")
    cd = (hd.get("Content-Disposition") or "")
    log("\n★ 成功方式: %s" % how)
    log("  Content-Type: %s" % ct)
    log("  Content-Disposition: %s" % cd)
    log("  大小: %d 字节 = %.2f MB" % (len(bd), len(bd) / 1048576.0))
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
