# -*- coding: utf-8 -*-
"""
FineOps 模板文件下载（按资源路径）
资源路径风格: 奕派科技/融合数据平台/PC/销售总览/销售总览.fvs
→ directory = webroot/APP/reportlets/<父路径>
→ file      = <文件名>
"""
import io, os, json, sys, time, base64
import urllib.request, urllib.parse, http.cookiejar, urllib.error
import http.cookiejar as cjmod

BASE = "http://10.0.0.10"; HOST = "10.0.0.10"
USER, PWD, VALIDITY = "admin", "CHANGE_ME_FINOPS_PASSWORD", -2
CLUSTERS = {"bi": "fanruan260524180643", "fr": "fanruan260524174632"}
CLUSTER = CLUSTERS[(sys.argv[2] if len(sys.argv) > 2 else "bi").lower()]   # BI / FR
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_fvs_dl.txt"
SAVE_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\templates"
os.makedirs(SAVE_DIR, exist_ok=True)
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT, "w", encoding="utf-8").write("\n".join(L))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0")

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
TOKEN = [None]
EXP = [0]

def _h(extra=None, bearer=True):
    h = {"X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + "/ops/decision",
         "Accept": "application/json, text/plain, */*",
         "Accept-Language": "zh-CN,zh;q=0.9",
         "Transencryptlevel": "1",
         "User-Agent": UA}
    if bearer:
        h["Authorization"] = "Bearer " + (TOKEN[0] or "")
    if extra:
        h.update(extra)
    return h

def _open(method, path, body=None, extra=None, timeout=600, bearer=True):
    try:
        r = OP.open(urllib.request.Request(BASE + path, data=body,
                                           headers=_h(extra, bearer), method=method),
                    timeout=timeout)
        return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()
    except Exception as e:
        return -1, {}, ("%s: %s" % (type(e).__name__, e)).encode()

def jb(b):
    try: return json.loads(b.decode("utf-8", "replace"))
    except Exception: return None

def login(bearer_on_download=True):
    body = {"username": USER, "password": PWD}
    if VALIDITY: body["validity"] = VALIDITY
    r = OP.open(urllib.request.Request(BASE + "/ops/decision/login",
               data=json.dumps(body).encode(),
               headers={"Content-Type": "application/json"}), timeout=30)
    j = json.loads(r.read().decode("utf-8", "replace"))
    TOKEN[0] = j["data"]["accessToken"]
    p = json.loads(base64.urlsafe_b64decode(TOKEN[0].split(".")[1] + "==").decode())
    EXP[0] = p.get("exp", 0)
    log("[会话] 登录 OK  TTL=%d 秒 (%.1f 天)" % (p["exp"] - p["iat"], (p["exp"] - p["iat"]) / 86400.0))
    # 注入 opsClusterID（file 模块是否必需待测）
    st, hd, bd = _open("GET", "/ops/decision/ops/config/clusters")
    pid = next((it["projectId"] for it in (jb(bd) or {}).get("data", [])
                if it.get("containerNamePrefix") == CLUSTER), None)
    if pid:
        cj.set_cookie(cjmod.Cookie(0, "opsClusterID", pid, None, False, HOST, True,
                                   False, "/", True, False, None, False, None, None, {}))
        log("[会话] 已注入 opsClusterID=%s" % pid)
    return pid

# ---------------------------------------------------------------- 路径换算
def resolve(res_path):
    """'奕派科技/.../销售总览.fvs' → (directory, filename)"""
    rp = res_path.replace("\\", "/").strip("/")
    parts = rp.split("/")
    fname = parts[-1]
    parent = "/".join(parts[:-1])
    directory = "webroot/APP/reportlets/" + parent
    return directory, fname

# ---------------------------------------------------------------- 主流程
RES_PATH = sys.argv[1] if len(sys.argv) > 1 else "奕派科技/融合数据平台/PC/销售总览/销售总览.fvs"
DIRECTORY, FNAME = resolve(RES_PATH)

log("=" * 96)
log("FineOps 模板下载")
log("资源路径 : %s" % RES_PATH)
log("directory: %s" % DIRECTORY)
log("file     : %s" % FNAME)
log("=" * 96)

pid = login()

def try_variant(tag, bearer=True, with_cid=True, timeout=600):
    """尝试 file/list，用于判定鉴权组合"""
    saved = None
    if not with_cid:
        for c in list(cj):
            if c.name == "opsClusterID":
                saved = c.value
                cj.clear(c.domain, c.path, c.name)
    q = urllib.parse.urlencode({"showFile": "true", "directory": DIRECTORY + "/"})
    st, hd, bd = _open("GET", "/ops/decision/file/list?" + q, bearer=bearer, timeout=60)
    if not with_cid and saved:
        cj.set_cookie(cjmod.Cookie(0, "opsClusterID", saved, None, False, HOST, True,
                                   False, "/", True, False, None, False, None, None, {}))
    ok = st == 200 and '"data"' in bd.decode("utf-8", "replace")
    log("  %-28s HTTP %-4s len=%-7d %s" % (tag, st, len(bd), "✓" if ok else "✗ " + bd.decode("utf-8", "replace")[:90]))
    return ok, bd

log("\n[1] 探测鉴权组合（file/list）")
try_variant("Bearer + cookie + cid", True, True)
try_variant("Bearer + cookie（无 cid）", True, False)
try_variant("仅 cookie（无 Bearer）", False, True)

# 正式取清单
log("\n[2] 取文件清单")
q = urllib.parse.urlencode({"showFile": "true", "directory": DIRECTORY + "/"})
st, hd, bd = _open("GET", "/ops/decision/file/list?" + q, timeout=60)
j = jb(bd) or {}
items = j.get("data") or []
log("  HTTP %s  条目 %d" % (st, len(items)))
target = None
for it in items:
    mark = ""
    if it.get("name") == FNAME:
        target = it; mark = "  ← 目标"
    log("    %-40s %10s 字节  dir=%-5s%s" % (it.get("name"), it.get("size"),
                                            it.get("directory"), mark))
if not target:
    log("\n  ✗ 清单中未找到 %s，退出" % FNAME)
    sys.exit(1)
EXPECT = int(target.get("size") or 0)
log("\n  目标: %s  %d 字节 (%.2f MiB)  mtime=%s" % (
    target.get("name"), EXPECT, EXPECT / 1048576.0,
    time.strftime("%Y-%m-%d %H:%M:%S", time.localtime((target.get("timestamp") or 0) / 1000))))

# 预检
log("\n[3] POST /ops/decision/file/download/check")
st, hd, bd = _open("POST", "/ops/decision/file/download/check",
                   json.dumps({"directory": DIRECTORY, "files": [FNAME]},
                              ensure_ascii=False).encode(),
                   {"Content-Type": "application/json", "Origin": BASE})
log("  HTTP %s  %s" % (st, bd.decode("utf-8", "replace")[:200]))

# 下载
log("\n[4] GET /ops/decision/file/download")
q = urllib.parse.urlencode({"file": FNAME, "directory": DIRECTORY})
st, hd, bd = _open("GET", "/ops/decision/file/download?" + q, timeout=1200)
ct = hd.get("Content-Type") or ""
cd = hd.get("Content-Disposition") or ""
log("  HTTP %s  Content-Type=%s" % (st, ct))
log("  Content-Disposition=%s" % cd)
log("  收到 %d 字节 (%.2f MiB)" % (len(bd), len(bd) / 1048576.0))
if st != 200 or len(bd) < 100:
    log("  ✗ 下载失败: %s" % bd[:200])
    sys.exit(1)
if EXPECT and len(bd) != EXPECT:
    log("  ⚠ 大小不符：期望 %d，实际 %d（差 %d）" % (EXPECT, len(bd), len(bd) - EXPECT))
else:
    log("  ✓ 大小与清单一致")

fp = os.path.join(SAVE_DIR, FNAME)
io.open(fp, "wb").write(bd)
log("\n[5] 已保存: %s" % fp)

# 文件特征
import hashlib
h = hashlib.sha256(bd).hexdigest()
log("  SHA-256: %s" % h)
head = bd[:16]
log("  头 16 字节(hex): %s" % head.hex())
log("  头 16 字节(repr): %r" % head)
if head[:2] == b"PK":
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(bd)) as z:
            log("  格式: ZIP 容器，条目 %d 个：" % len(z.namelist()))
            for n in z.namelist()[:25]:
                log("        %s" % n)
    except Exception as e:
        log("  ZIP 解析异常: %s" % e)
else:
    log("  格式: 非 ZIP（可能是加密/私有格式）")
log("\n已写出: %s" % OUT)
