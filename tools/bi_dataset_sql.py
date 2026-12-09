# -*- coding: utf-8 -*-
"""按 BI 资源解析结果，抓取直连表的 SQL（tables/get + 解密）"""
import io, os, sys, json, ssl, time, base64, subprocess, tempfile
import urllib.request, urllib.error
import http.cookiejar as cjmod

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
BASE = "https://dap.dfpv.com.cn"
CTX = "/finebi/decision"
KEY = b"8899D9A99BB64322"
USER = "admin"; PWD = "mj%&4S%#"

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fvs_lib import extract_tables

TARGET_NAMES = sys.argv[1:] or ["融合分渠道销售漏斗_经销商", "东风奕派融合分渠道销售漏斗_区域"]
OUT_TXT = os.path.join(ROOT, "tools", "_bi_ds_sql.txt")
OUT_JSON = os.path.join(ROOT, "output", "BI模板数据集_SQL.json")
OUT_SQL = os.path.join(ROOT, "output", "BI模板数据集_SQL.sql")
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(L))

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]
def H(json_body=False):
    h = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/plain, */*",
         "X-Requested-With": "XMLHttpRequest", "Referer": BASE + CTX}
    if json_body:
        h["Content-Type"] = "application/json;charset=UTF-8"
    if TOKEN[0]:
        h["Authorization"] = "Bearer " + TOKEN[0]
    return h

def req(method, path, obj=None, timeout=120):
    data = json.dumps(obj).encode() if obj is not None else None
    attempt = 0
    while True:
        attempt += 1
        try:
            r = OP.open(urllib.request.Request(BASE + CTX + path, data=data, headers=H(json_body=obj is not None),
                        method=method), timeout=timeout)
            return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 404 and "nginx" in body and attempt < 12:
                time.sleep(min(1.5, 0.3 * attempt)); continue
            return e.code, body
        except Exception as e:
            if attempt < 5: time.sleep(0.5); continue
            return -1, str(e)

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

# 收集直连表 uuid
uuids, meta = [], {}
for n in TARGET_NAMES:
    p = os.path.join(ROOT, "output", "BI资源解析_%s.json" % n)
    j = json.load(io.open(p, encoding="utf-8"))
    for t in j["tables"]:
        if t["moduleType"] == 1 and t["id"] not in meta:
            meta[t["id"]] = {"name": t["name"], "pack": n}
            uuids.append(t["id"])

log("=" * 96)
log("BI 模板直连表 SQL 抓取")
log("模板: %s" % ", ".join(TARGET_NAMES))
log("直连表: %d 张" % len(uuids))
log("=" * 96)

st, b = req("POST", "/login", {"username": USER, "password": PWD, "validity": -2})
TOKEN[0] = json.loads(b)["data"]["accessToken"]
log("[会话] 登录成功")

sqls = []
BATCH = 20
for i in range(0, len(uuids), BATCH):
    chunk = uuids[i:i + BATCH]
    st, b = req("POST", "/v5/conf/tables/get", {"tableNames": chunk})
    j = json.loads(b)
    data = j.get("data") or []
    log("  批 %d: +%d" % (i // BATCH + 1, len(data)))
    for t in data:
        uid = t.get("name")
        tn = t.get("transferName") or uid
        conn = t.get("connectionName") or ""
        q = t.get("sql")
        sql = ""
        err = ""
        if q:
            try:
                sql = aes(q)
            except Exception as e:
                err = str(e)
        tabs = extract_tables(sql) if sql else []
        sqls.append({"uuid": uid, "name": tn, "connection": conn,
                     "pack": meta.get(uid, {}).get("pack", ""),
                     "sql": sql, "tables": tabs, "error": err})

log("\n解密成功 %d / %d" % (len([x for x in sqls if x["sql"]]), len(uuids)))
log("\n" + "=" * 96)
log("直连表 → SQL → 物理表")
log("=" * 96)
dump = []
for x in sqls:
    log("\n[%s] %s   连接=%s" % (x["uuid"][:14], x["name"], x["connection"]))
    if x["error"]:
        log("    ✗ %s" % x["error"]); continue
    log("    引用表: %s" % (", ".join(x["tables"]) or "(未识别)"))
    log("    SQL %d 字节:" % len(x["sql"]))
    for line in x["sql"].splitlines()[:14]:
        log("      " + line[:150])
    if len(x["sql"].splitlines()) > 14:
        log("      ...(共 %d 行)" % len(x["sql"].splitlines()))
    dump.append("-- " + "=" * 92)
    dump.append("-- BI 表: %s   连接: %s   所属导出包: %s" % (x["name"], x["connection"], x["pack"]))
    dump.append("-- 引用表: %s" % (", ".join(x["tables"]) or "(未识别)"))
    dump.append("-- " + "=" * 92)
    dump.append(x["sql"].rstrip()); dump.append("")

io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(sqls, ensure_ascii=False, indent=2))
io.open(OUT_SQL, "w", encoding="utf-8").write("\n".join(dump))
log("\n产物: %s / %s" % (OUT_SQL, OUT_JSON))
