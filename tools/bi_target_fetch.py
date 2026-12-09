# -*- coding: utf-8 -*-
"""精准抓取：指定模板（FineBI 导出包）用到的 BI 表定义与 SQL"""
import io, os, sys, json, ssl, time, base64, subprocess, tempfile
import urllib.request, urllib.error
import http.cookiejar as cjmod

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
BASE = "https://dap.dfpv.com.cn"
CTX = "/finebi/decision"
KEY = b"8899D9A99BB64322"
USER = "admin"; PWD = "mj%&4S%#"

# 模板用到的 BI 表（来自 resource.zip / bi_entity.json）
TARGETS = [
    ("东风风神统计宽表_H+未知车系", "8e9f7077560d4226bd382ed0fbcefc0e"),
    ("双品时间牌数据集", "34b26740e9ea4b488101a734458b52d0"),
]

OUT_TXT = os.path.join(ROOT, "tools", "_bi_target.txt")
OUT_JSON = os.path.join(ROOT, "output", "BI模板表定义.json")
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(L))

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def H():
    return {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0",
            "Accept": "application/json, text/plain, */*", "X-Requested-With": "XMLHttpRequest",
            "Referer": BASE + CTX, "Authorization": "Bearer " + (TOKEN[0] or "")}

def req(method, path, obj=None, timeout=60):
    data = json.dumps(obj).encode() if obj is not None else None
    attempt = 0
    while True:
        attempt += 1
        try:
            r = OP.open(urllib.request.Request(BASE + path, data=data, headers=H(), method=method),
                        timeout=timeout)
            return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 404 and "nginx" in body and attempt < 12:
                time.sleep(min(1.5, 0.3 * attempt)); continue
            return e.code, body
        except Exception as e:
            if attempt < 5:
                time.sleep(0.5); continue
            return -1, "%s: %s" % (type(e).__name__, e)

def aes(b64):
    raw = base64.b64decode(b64)
    with tempfile.TemporaryDirectory() as td:
        ci, co = os.path.join(td, "i"), os.path.join(td, "o")
        io.open(ci, "wb").write(raw)
        r = subprocess.run(["openssl", "enc", "-d", "-aes-128-ecb", "-K", KEY.hex(),
                            "-in", ci, "-out", co], capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "replace")[:100])
        return io.open(co, "rb").read().decode("utf-8", "replace")

log("=" * 96)
log("精准抓取：模板用到的 BI 表定义")
log("目标: %s" % ", ".join(n for n, _ in TARGETS))
log("=" * 96)

st, b = req("POST", CTX + "/login", {"username": USER, "password": PWD, "validity": -2})
TOKEN[0] = json.loads(b)["data"]["accessToken"]
log("[会话] 登录成功")

names = [u for _, u in TARGETS]
st, b = req("POST", CTX + "/v5/conf/tables/get", {"tableNames": names}, timeout=120)
j = json.loads(b)
data = j.get("data") or []
log("[API] tables/get 返回 %d 张表" % len(data))

out = []
for t in data:
    uid = t.get("name")
    tn = t.get("transferName") or uid
    conn = t.get("connectionName") or ""
    mt = t.get("moduleType")
    q = t.get("sql")
    sql, err = "", ""
    if q:
        try:
            sql = aes(q)
        except Exception as e:
            err = str(e)
    elif t.get("operators"):
        # 派生表：无自身 SQL，追溯 sourceTable
        src = (t.get("sourceTable") or {})
        log("    （派生表，无自身 SQL；sourceTable=%s/%s）" % (
            src.get("transferName"), str(src.get("name"))[:20]))
        pass
    tabs = []
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from fvs_lib import extract_tables
    tabs = extract_tables(sql) if sql else []
    log("\n[%s] %s" % (uid[:14], tn))
    log("    moduleType=%s  连接=%s  operators=%d  sql长度=%d %s" % (
        mt, conn, len(t.get("operators") or []), len(sql), ("⚠ " + err) if err else ""))
    if sql:
        log("    SQL:")
        for line in sql.splitlines():
            log("      " + line)
        log("    引用表: %s" % (", ".join(tabs) or "(未识别)"))
    # 补全：连接默认命名空间
    st2, b2 = req("GET", CTX + "/v5/conf/connections")
    if b2 and not out:
        try:
            cj = json.loads(b2).get("data", {}).get("connections", [])
            cm = {c.get("connectionName"): c.get("schema") for c in cj}
            log("\n[连接] 共 %d 个" % len(cj))
        except Exception:
            pass
    out.append({"uuid": uid, "name": tn, "moduleType": mt, "connection": conn,
                "sql": sql, "tables": tabs, "operators": t.get("operators") or [],
                "error": err, "raw": t})

io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
log("\n产物: %s" % OUT_JSON)
