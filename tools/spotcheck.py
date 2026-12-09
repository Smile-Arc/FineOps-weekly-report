# -*- coding: utf-8 -*-
"""
重导对比（完整性实证）：重新导出指定单日，与已存档的同日内容逐节点比对解压后哈希。
若一致 → 平台导出可复现，已存档内容忠实完整。
"""
import io, os, re, json, time, gzip, hashlib, zipfile, urllib.parse
import urllib.request, http.cookiejar
import http.cookiejar as cjmod

BASE = "http://10.0.0.10"; HOST = "10.0.0.10"
USER, PWD, VALIDITY = "admin", "CHANGE_ME_FINOPS_PASSWORD", -2
CLUSTER, SERVICE, LOG_TYPE, TYPE_ENUM, STORE = (
    "fanruan260524180643", "bi7-web", "fanruan.log", "OPERATION", "FILE")
D = r"C:\Users\Smile_Arc\Desktop\logs"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_spotcheck.txt"
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT, "w", encoding="utf-8").write("\n".join(L))

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
TOKEN = [None]
def H():
    return {"Authorization": "Bearer " + (TOKEN[0] or ""), "X-Requested-With": "XMLHttpRequest",
            "Referer": BASE + "/ops/decision", "Accept": "application/json, text/plain, */*",
            "Transencryptlevel": "1",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0"}
def call(method, path, body=None, ctype=None, timeout=1800):
    h = H()
    if ctype: h["Content-Type"] = ctype; h["Origin"] = BASE
    try:
        r = OP.open(urllib.request.Request(BASE + path, data=body, headers=h, method=method), timeout=timeout)
        return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()
    except Exception as e:
        return -1, {}, str(e).encode()

# 登录 + cookie
b = json.dumps({"username": USER, "password": PWD, "validity": VALIDITY}).encode()
r = OP.open(urllib.request.Request(BASE + "/ops/decision/login", data=b,
           headers={"Content-Type": "application/json"}), timeout=30)
TOKEN[0] = json.loads(r.read().decode())["data"]["accessToken"]
st, hd, bd = call("GET", "/ops/decision/ops/config/clusters")
pid = next(it["projectId"] for it in json.loads(bd)["data"]
           if it["containerNamePrefix"] == CLUSTER)
cj.set_cookie(cjmod.Cookie(0, "opsClusterID", pid, None, False, HOST, True, False,
                           "/", True, False, None, False, None, None, {}))
log("登录 OK  opsClusterID=%s" % pid)

def export_day(day):
    S, E = "%s 00:00:00" % day, "%s 23:59:59" % day
    st, hd, b = call("POST", "/ops/decision/ops/log/node",
                     json.dumps({"start": S, "end": E, "type": TYPE_ENUM,
                                 "logInfo": {"type": TYPE_ENUM, "store": STORE}}).encode(),
                     "application/json")
    web = next(x for x in json.loads(b)["data"] if x["service"] == SERVICE)
    payload = {"start": S, "end": E, "type": TYPE_ENUM,
               "logInfo": {"type": TYPE_ENUM, "store": STORE},
               "serviceNodes": [{"service": SERVICE, "type": None, "serviceLogType": None,
                                 "nodes": web["nodes"], "logType": [LOG_TYPE], "extra": False}]}
    st, hd, b = call("POST", "/ops/decision/ops/log/compress/fanruanlog",
                     json.dumps(payload).encode(), "application/json")
    TASK = json.loads(b)["data"]
    t0 = time.time()
    while time.time() - t0 < 1200:
        st, hd, b = call("GET", "/ops/decision/ops/log/compress/fanruanlog/status?id=" + TASK)
        s = json.loads(b)["data"]["status"]
        if s in ("SUCCESS", "FAIL", "FAILED", "ERROR"): break
        time.sleep(2)
    if s != "SUCCESS":
        raise RuntimeError("压缩失败 %s" % s)
    form = urllib.parse.urlencode({"id": TASK, "type": TYPE_ENUM, "store": STORE}).encode()
    st, hd, b = call("POST", "/ops/decision/ops/log/download/fanruanlog", form,
                     "application/x-www-form-urlencoded")
    return b, len(web["nodes"])

def content_hashes(zip_bytes):
    """{路径: 解压后内容 sha256}"""
    out = {}
    tmp = os.path.join(os.environ.get("TEMP", "."), "_sc_%d.zip" % int(time.time()))
    io.open(tmp, "wb").write(zip_bytes)
    with zipfile.ZipFile(tmp) as z:
        for i in z.infolist():
            raw = z.read(i.filename)
            try: inner = gzip.decompress(raw)
            except Exception: inner = raw
            out[i.filename] = hashlib.sha256(inner).hexdigest()
    try: os.remove(tmp)
    except Exception: pass
    return out

def stored_hashes(day):
    """从已存档的各个 zip 里取该日的条目 → {原路径: 哈希}"""
    res = {}
    for f in sorted(os.listdir(D)):
        if not f.endswith(".zip"): continue
        m = re.match(r"fanruanlog_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.zip$", f)
        if not m: continue
        if not (m.group(1) <= day <= m.group(2)): continue
        with zipfile.ZipFile(os.path.join(D, f)) as z:
            for i in z.infolist():
                mm = re.match(r"^([^/]+)/([^/]+)/(\d{4}-\d{2}-\d{2})/(.+)$", i.filename)
                if mm and mm.group(3) == day:
                    raw = z.read(i.filename)
                    try: inner = gzip.decompress(raw)
                    except Exception: inner = raw
                    res[i.filename] = hashlib.sha256(inner).hexdigest()
    return res

DAY = "2026-10-13"
log("\n" + "=" * 92)
log("【重导对比】重新导出 %s，与已存档内容比对（解压后 sha256）" % DAY)
log("=" * 92)
log("\n[1] 重新导出 ...")
fresh_bytes, nnode = export_day(DAY)
log("    下载 %d 字节 = %.1f MiB  (%d 个节点)" % (len(fresh_bytes), len(fresh_bytes) / 1048576, nnode))
log("\n[2] 计算新导出内容哈希")
fresh = content_hashes(fresh_bytes)
for k, v in sorted(fresh.items()):
    log("    %s  %s" % (v[:16], k))

log("\n[3] 读取已存档同日内容哈希")
old = stored_hashes(DAY)
for k, v in sorted(old.items()):
    log("    %s  %s" % (v[:16], k))

log("\n[4] 比对")
allk = sorted(set(fresh) | set(old))
same = diff = only_f = only_o = 0
for k in allk:
    a, b_ = fresh.get(k), old.get(k)
    if a and b_ and a == b_:
        same += 1; log("    ✓ 完全一致  %s" % k)
    elif a and b_ and a != b_:
        diff += 1; log("    ✗ 内容不同  %s" % k)
    elif a and not b_:
        only_f += 1; log("    ? 仅新导出有  %s" % k)
    else:
        only_o += 1; log("    ? 仅存档有    %s" % k)

log("\n【结论】")
log("    一致 %d   不同 %d   仅新 %d   仅旧 %d" % (same, diff, only_f, only_o))
log("    %s" % ("✅ 平台导出可复现，已存档内容忠实完整"
               if (diff == 0 and only_f == 0 and only_o == 0)
               else "⚠ 存在差异，需人工核查"))
