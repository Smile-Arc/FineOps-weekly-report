# -*- coding: utf-8 -*-
"""枚举 LogType 枚举值 + name 参数，拿下 fanruan.log 下载"""
import io, os, json, time, sys, urllib.parse
import urllib.request, http.cookiejar, urllib.error
import http.cookiejar as cjmod

BASE = "http://10.0.0.10"; HOST = "10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_dl_discover2.txt"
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
         "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8", "User-Agent": UA, "Transencryptlevel": "1"}
    if extra: h.update(extra)
    return h
def call(method, path, body=None, timeout=300):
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

b = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
r = OP.open(urllib.request.Request(BASE + "/ops/decision/login", data=b,
           headers={"Content-Type": "application/json"}), timeout=30)
TOKEN[0] = json.loads(r.read().decode())["data"]["accessToken"]
add_cookie("opsClusterID", "3ba7b499-d9a6-4a4a-b2b5-ce5f54f1ea57")
log("登录 + opsClusterID OK")

DL = "/ops/decision/ops/log/download/fanruanlog"

log("\n" + "=" * 96)
log("【A】枚举 type 参数（LogType 枚举）—— 找出合法常量")
log("=" * 96)
TYPES = ["FANRUAN", "FANRUAN_LOG", "FANRUANLOG", "Fanruan", "OPERATION", "BASIC",
         "CATALINA", "CATALINA_OUT", "QUARTZ", "UPDATE", "FINE_OPERATION",
         "FINEOPERATION", "LOCALHOST_ACCESS", "basic.log", "fanruan.log", "OPERATION_LOG"]
good_types = []
for t in TYPES:
    u = DL + "?" + urllib.parse.urlencode({"name": "x", "type": t})
    st, hd, bd = call("POST", u, body={})
    msg = bd.decode("utf-8", "replace")[:130].replace("\n", " ")
    flag = "No enum constant" in msg
    log("  type=%-18s HTTP %-4s %s" % (t, st, "✗ 非法枚举" if flag else "✓ 合法 → " + msg))
    if not flag:
        good_types.append(t)

log("\n【B】用合法 type 探测 name 的含义")
if good_types:
    t = good_types[0]
    log("  选用 type=%s" % t)
    for nm in ("fanruan.log", "x", "fanruan", "2026-10-13", "fanruan_2026-10-13.zip"):
        u = DL + "?" + urllib.parse.urlencode({"name": nm, "type": t})
        st, hd, bd = call("POST", u, body={})
        log("    name=%-26s HTTP %-4s %s" % (nm, st, bd.decode("utf-8", "replace")[:150].replace("\n", " ")))

log("\n" + "=" * 96)
log("【C】建一个真实任务（1 小时），再用 name=taskid 试下载")
log("=" * 96)
DAY, SH = "2026-10-13", "02"
START, END = "%s %s:00:00" % (DAY, SH), "%s %s:59:59" % (DAY, SH)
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
log("  task id = %s" % TASK)
t0 = time.time()
while time.time() - t0 < 600:
    st, hd, b = call("GET", "/ops/decision/ops/log/compress/fanruanlog/status?id=" + TASK)
    s = (jb(b) or {}).get("data", {}).get("status")
    if s in ("SUCCESS", "FAIL", "FAILED", "ERROR"):
        log("  终态=%s (%.1fs)" % (s, time.time() - t0)); break
    time.sleep(2)

log("\n  用各种 name/type 组合下载：")
COMBOS = [(TASK, t) for t in (good_types or ["FANRUAN"])]
COMBOS += [("fanruan.log", t) for t in (good_types or ["FANRUAN"])]
COMBOS += [(TASK + ".zip", t) for t in (good_types or ["FANRUAN"])]
COMBOS += [("fanruan", t) for t in (good_types or ["FANRUAN"])]
hit = None
for nm, t in COMBOS:
    u = DL + "?" + urllib.parse.urlencode({"name": nm, "type": t})
    st, hd, bd = call("POST", u, body={})
    ct = (hd.get("Content-Type") or "")[:36]
    cd = (hd.get("Content-Disposition") or "")
    log("    name=%-42s type=%-12s HTTP %-4s ct=%-36s len=%-8d %s" % (
        nm[:42], t, st, ct, len(bd), cd[:50] or bd.decode("utf-8", "replace")[:110].replace("\n", " ")))
    if st == 200 and len(bd) > 500 and ("zip" in ct.lower() or "octet" in ct.lower() or "attach" in cd.lower()):
        hit = (u, bd, cd); log("       ★★★ 命中！"); break

if hit:
    u, data, cd = hit
    import re
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd or "", re.I)
    fn = urllib.parse.unquote(m.group(1)).strip() if m else "fanruanlog_probe.zip"
    fp = os.path.join(SAVE, re.sub(r'[\\/:*?"<>|]', "_", fn))
    io.open(fp, "wb").write(data)
    log("\n  ★ 已保存: %s  (%d 字节 = %.2f MB)" % (fp, len(data), len(data) / 1048576.0))
    log("  下载 URL: %s" % u)

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % OUT)
