# -*- coding: utf-8 -*-
"""最后一轮：JSON换键名 / POST枚举路径 / 头部传参"""
import io, os, json, time, urllib.parse
import urllib.request, http.cookiejar, urllib.error
import http.cookiejar as cjmod

BASE = "http://10.0.0.10"; HOST = "10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_dl_discover6.txt"
SAVE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\logs"
os.makedirs(SAVE, exist_ok=True)
L = []
def log(s=""): print(s); L.append(str(s))

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
TOKEN = [None]
def add_cookie(n, v, p="/"):
    cj.set_cookie(cjmod.Cookie(0, n, v, None, False, HOST, True, False, p, True, False, None, False, None, None, {}))
def send(method, path, data=None, ctype=None, extra=None, timeout=300):
    h = {"Authorization": "Bearer " + (TOKEN[0] or ""), "X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + "/ops/decision", "Accept": "application/json, text/plain, */*",
         "Transencryptlevel": "1",
         "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0"}
    if ctype: h["Content-Type"] = ctype; h["Origin"] = BASE
    if extra: h.update(extra)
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
BASE_P = {"start": START, "end": END, "type": "OPERATION",
          "logInfo": {"type": "OPERATION", "store": "FILE"},
          "serviceNodes": [{"service": "bi7-web", "type": None, "serviceLogType": None,
                            "nodes": web["nodes"], "logType": ["fanruan.log"], "extra": False}]}
st, hd, bd = send("POST", "/ops/decision/ops/log/compress/fanruanlog",
                  json.dumps(BASE_P).encode(), "application/json")
TASK = jb(bd)["data"]
log("task id = %s" % TASK)
t0 = time.time()
while time.time() - t0 < 600:
    st, hd, bd = send("GET", "/ops/decision/ops/log/compress/fanruanlog/status?id=" + TASK)
    s = (jb(bd) or {}).get("data", {}).get("status")
    if s in ("SUCCESS", "FAIL", "FAILED", "ERROR"): log("终态=%s" % s); break
    time.sleep(2)

hit = None
DL = "/ops/decision/ops/log/download/fanruanlog"

log("\n" + "=" * 96)
log("【A】JSON body 换键名（含 name 的候选字段）")
log("=" * 96)
for key in ("logName", "fileName", "filename", "id", "taskId", "path", "logPath",
            "node", "nodeName", "service", "logType", "zipName", "downloadName"):
    for v in (TASK, "fanruan.log"):
        obj = dict(BASE_P); obj[key] = v
        st, hd, bd = send("POST", DL, json.dumps(obj, ensure_ascii=False).encode(), "application/json")
        msg = bd.decode("utf-8", "replace")[:110].replace("\n", " ")
        if "Name is null" not in msg:
            log("  ★ %-12s=%-30s HTTP %-4s %s" % (key, v[:30], st, msg))
            if st == 200 and len(bd) > 500: hit = (DL, hd, bd, "%s=%s" % (key, v))
        else:
            log("    %-12s=%-30s 仍 Name is null" % (key, v[:30]))
    if hit: break

log("\n" + "=" * 96)
log("【B】POST 枚举 /ops/log 下可能的下载路径")
log("=" * 96)
if not hit:
    PATHS = [
        "/ops/decision/ops/log/download/fanruanlog/download",
        "/ops/decision/ops/log/download/fanruanlog/zip",
        "/ops/decision/ops/log/download/fanruanlog/file",
        "/ops/decision/ops/log/compress/fanruanlog/download",
        "/ops/decision/ops/log/compress/fanruanlog/file",
        "/ops/decision/ops/log/compress/fanruanlog/export",
        "/ops/decision/ops/log/compress/download",
        "/ops/decision/ops/log/compress/file",
        "/ops/decision/ops/log/download/zip",
        "/ops/decision/ops/log/download/file",
    ]
    for p in PATHS:
        for suffix in ("?id=" + TASK, "?name=logs.zip&type=OPERATION", ""):
            st, hd, bd = send("POST", p + suffix, json.dumps(BASE_P).encode(), "application/json")
            ct = (hd.get("Content-Type") or "")[:30]
            cd = (hd.get("Content-Disposition") or "")[:40]
            tag = p.replace("/ops/decision/ops/log", "") + suffix.replace(TASK, "<id>")
            interesting = st != 404
            log("  %-58s HTTP %-4s ct=%-30s cd=%-40s len=%-8d%s" % (
                tag[:58], st, ct, cd, len(bd), "  ← 非404" if interesting else ""))
            if st == 200 and len(bd) > 500 and ("zip" in ct.lower() or "octet" in ct.lower() or "attach" in cd.lower()):
                hit = (p + suffix, hd, bd, "POST " + p); log("     ★★★ 命中！"); break
        if hit: break

log("\n" + "=" * 96)
log("【C】name 作为请求头")
log("=" * 96)
if not hit:
    for hn in ("name", "X-Name", "logName"):
        for v in (TASK, "fanruan.log", "logs.zip"):
            st, hd, bd = send("POST", DL + "?type=OPERATION", b"{}", "application/json",
                              extra={hn: v})
            msg = bd.decode("utf-8", "replace")[:100].replace("\n", " ")
            log("  hdr %-10s=%-30s HTTP %-4s %s" % (hn, v[:30], st, msg))
            if st == 200 and len(bd) > 500: hit = (DL, hd, bd, "hdr " + hn); break
        if hit: break

log("\n" + "=" * 96)
log("【D】GET 枚举（可能浏览器用 location.href 下载）")
log("=" * 96)
if not hit:
    for p in ("/ops/decision/ops/log/download/fanruanlog",
              "/ops/decision/ops/log/compress/fanruanlog/download",
              "/ops/decision/ops/log/compress/fanruanlog/file"):
        for q in ("?id=" + TASK, "?name=logs.zip", "?name=" + TASK):
            st, hd, bd = send("GET", p + q)
            ct = (hd.get("Content-Type") or "")[:30]
            cd = (hd.get("Content-Disposition") or "")[:40]
            log("  GET %-56s HTTP %-4s ct=%-30s cd=%-40s len=%d" % (
                (p + q).replace("/ops/decision/ops/log", "").replace(TASK, "<id>")[:56],
                st, ct, cd, len(bd)))
            if st == 200 and len(bd) > 500:
                hit = (p + q, hd, bd, "GET " + p); log("     ★★★ 命中！"); break
        if hit: break

if hit:
    u, hd, bd, how = hit
    cd = hd.get("Content-Disposition") or ""
    log("\n★★★★ 成功: %s" % how)
    log("  URL: %s" % u)
    log("  cd=%s  len=%d (%.2f MB)" % (cd, len(bd), len(bd) / 1048576.0))
    import re
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd or "", re.I)
    fn = urllib.parse.unquote(m.group(1)).strip() if m else "logs.zip"
    fp = os.path.join(SAVE, re.sub(r'[\\/:*?"<>|]', "_", fn))
    io.open(fp, "wb").write(bd)
    log("  已保存: %s" % fp)
else:
    log("\n✗ 全部未命中 → 需浏览器实测抓包")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % OUT)
