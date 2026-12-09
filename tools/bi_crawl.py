# -*- coding: utf-8 -*-
"""
FineBI 数据管理全量爬取（只读）
  登录 → 业务包列表 → 每包表清单 → tables/get 取定义 → 解密 SQL
输出: BI自助数据集_SQL.sql / _清单.csv / _表清单.csv / BI自助数据集.json
"""
import io, os, sys, json, re, csv, ssl, time, base64, subprocess, tempfile
import urllib.request, urllib.error
import http.cookiejar as cjmod

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
BASE = "https://dap.dfpv.com.cn"
CTX = "/finebi/decision"
USER = os.environ.get("BI_USER", "admin")
PWD = os.environ.get("BI_PWD", "mj%&4S%#")
KEY = b"8899D9A99BB64322"          # BI 集群 decryptionKey（AES-128-ECB）
MAX_PACKS = 100
MAX_TABLES = 2000

OUT_SQL = os.path.join(ROOT, "output", "BI自助数据集_SQL.sql")
OUT_CSV = os.path.join(ROOT, "output", "BI自助数据集_清单.csv")
OUT_TAB = os.path.join(ROOT, "output", "BI自助数据集_表清单.csv")
OUT_JSON = os.path.join(ROOT, "output", "BI自助数据集.json")
OUT_TXT = os.path.join(ROOT, "tools", "_bi_crawl.txt")
OUT_CONN = os.path.join(ROOT, "tools", "_bi_connections_live.json")

L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(L))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fvs_lib import extract_tables

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def H():
    h = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0",
         "Accept": "application/json, text/plain, */*", "X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + CTX}
    if TOKEN[0]:
        h["Authorization"] = "Bearer " + TOKEN[0]
    return h

def req(method, path, obj=None, timeout=60, _retry=True):
    """共享域名 dap.dfpv.com.cn 前挂 FR/BI 两个后端：/finebi/ 请求可能被负载均衡
    打到 FR 后端而返回 nginx 404 → 检测特征并重试（换连接即换后端）"""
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
            if _retry and e.code == 404 and "nginx" in body and attempt < 15:
                time.sleep(min(1.5, 0.3 * attempt))
                continue
            return e.code, body
        except Exception as e:
            if _retry and attempt < 5:
                time.sleep(0.4); continue
            return -1, "%s: %s" % (type(e).__name__, e)

def login():
    st, b = req("POST", CTX + "/login",
                {"username": USER, "password": PWD, "validity": -2})
    j = json.loads(b)
    TOKEN[0] = j["data"]["accessToken"]
    log("[会话] 登录成功 (admin)  token TTL 14 天")

def aes_decrypt_b64(b64):
    raw = base64.b64decode(b64)
    with tempfile.TemporaryDirectory() as td:
        ci, co = os.path.join(td, "i"), os.path.join(td, "o")
        io.open(ci, "wb").write(raw)
        r = subprocess.run(["openssl", "enc", "-d", "-aes-128-ecb", "-K", KEY.hex(),
                            "-in", ci, "-out", co], capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "replace")[:100])
        return io.open(co, "rb").read().decode("utf-8", "replace")

# ==================================================== 主流程
log("=" * 96)
log("FineBI 数据管理全量爬取（只读）")
log("=" * 96)
login()

# ① 连接
st, b = req("GET", CTX + "/v5/conf/connections")
try:
    j = json.loads(b)
except Exception:
    log("✗ /v5/conf/connections 返回非 JSON: HTTP %s len=%d  body=%r" % (st, len(b), b[:200]))
    sys.exit(1)
conns = (j.get("data") or {}).get("connections") or []
conn_schema = {c.get("connectionName"): c.get("schema") for c in conns}
log("[1] 连接: %d 个" % len(conns))
io.open(OUT_CONN, "w", encoding="utf-8").write(b)

# ② 业务包（分页拉全）
packs = []
page = 1
while True:
    st, b = req("POST", CTX + "/v5/conf/packages/list",
                {"filter": {}, "sort": 2, "privilege": "use",
                 "pageIndex": page, "pageSize": 100})
    j = json.loads(b)
    items = ((j.get("data") or {}).get("items")) or []
    packs += items
    log("    页 %d: %d 个" % (page, len(items)))
    if len(items) < 100 or page >= 20:
        break
    page += 1
packs = [p for p in packs if p.get("itemType") == 49]
log("[2] 业务包(文件夹)总数: %d" % len(packs))
if len(packs) > MAX_PACKS:
    packs = packs[:MAX_PACKS]; log("    ⚠ 超上限截断")

# ③ 每包表清单
table_names, table_pack = [], {}
for i, p in enumerate(packs, 1):
    pid = p["id"]
    st, b = req("GET", CTX + "/v5/conf/packs/search/%s" % pid)
    try:
        j = json.loads(b)
    except Exception:
        continue
    found = 0
    def collect(node):
        global found
        if isinstance(node, dict):
            bt = node.get("businessTableBean") or node.get("businessPackTableBean")
            if isinstance(bt, dict) and bt.get("name"):
                nm = bt["name"]
                if nm not in table_pack:
                    table_names.append(nm); table_pack[nm] = p.get("name")
                    found += 1
            for k, v in node.items():
                collect(v)
        elif isinstance(node, list):
            for v in node:
                collect(v)
    collect(j.get("data"))
    log("    包 %2d/%2d %-28s 表 %d" % (i, len(packs), str(p.get("name"))[:28], found))
    if len(table_names) >= MAX_TABLES:
        log("    ⚠ 表数达上限"); break

log("\n[3] 表总数: %d" % len(table_names))

# ④ tables/get 批量取定义
defs = []
BATCH = 20
for i in range(0, len(table_names), BATCH):
    chunk = table_names[i:i + BATCH]
    st, b = req("POST", CTX + "/v5/conf/tables/get", {"tableNames": chunk}, timeout=120)
    try:
        j = json.loads(b)
        data = j.get("data") or []
    except Exception as e:
        log("    ✗ 批 %d 解析失败: %s" % (i // BATCH + 1, str(e)[:80])); continue
    defs += data
    log("    批 %d/%d: +%d（累计 %d）" % (i // BATCH + 1,
        (len(table_names) + BATCH - 1) // BATCH, len(data), len(defs)))
    time.sleep(0.15)

log("\n[4] 取得定义: %d 张" % len(defs))

# ⑤ 解密 + 抽表
rows, sql_dump, failures = [], [], []
tstat = {}
for t in defs:
    name = t.get("name")
    tn = t.get("transferName") or name
    conn = t.get("connectionName") or ""
    mt = t.get("moduleType")
    ops = t.get("operators") or []
    q = t.get("sql")
    sql, err = "", ""
    if q:
        try:
            sql = aes_decrypt_b64(q)
        except Exception as e:
            err = str(e); failures.append((tn, err))
    tabs = extract_tables(sql) if sql else []
    for tb in tabs:
        e2 = tstat.setdefault(tb.lower(), {"table": tb, "datasets": set(), "conns": set()})
        e2["datasets"].add(tn); e2["conns"].add(conn)
    rows.append({"name": name, "transferName": tn, "moduleType": mt,
                 "connection": conn, "pack": table_pack.get(name, ""),
                 "operators": len(ops), "sql_len": len(sql), "tables": tabs,
                 "sql": sql, "error": err})
    if sql:
        sql_dump.append("-- " + "=" * 92)
        sql_dump.append("-- %s   连接: %s   moduleType: %s   所属包: %s" % (tn, conn, mt, table_pack.get(name, "")))
        sql_dump.append("-- 引用表: %s" % (", ".join(tabs) if tabs else "（未识别）"))
        sql_dump.append("-- " + "=" * 92)
        sql_dump.append(sql.rstrip()); sql_dump.append("")

ok = [r for r in rows if r["sql"]]
log("\n[5] 解密成功 %d / %d（含 SQL 的表）" % (len(ok), len([r for r in rows if r["sql"] or r["error"]])))
if failures:
    for n, e in failures[:10]:
        log("    ✗ %s %s" % (n, e))

# moduleType 分布
from collections import Counter
log("    moduleType 分布: %s" % dict(Counter(str(r["moduleType"]) for r in rows)))
log("    有连接名的表    : %d" % len([r for r in rows if r["connection"]]))

log("\n" + "=" * 96)
log("六、补全后的表清单（按数据集数排序）")
log("=" * 96)
tabs = sorted(tstat.values(), key=lambda x: (-len(x["datasets"]), x["table"].lower()))
log("  %-56s %6s  %s" % ("表名", "数据集", "连接"))
log("  " + "-" * 96)
for t in tabs:
    log("  %-56s %6d  %s" % (t["table"][:56], len(t["datasets"]), ", ".join(t["conns"])[:36]))
log("  " + "-" * 96)
log("  合计 %d 张" % len(tabs))

io.open(OUT_SQL, "w", encoding="utf-8").write("\n".join(sql_dump))
io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(
    {"source": "live", "packs": len(packs), "datasets": rows,
     "tables": [{"table": t["table"], "count": len(t["datasets"]), "datasets": t["datasets"]} for t in tabs],
     "connections": conns, "failures": failures}, ensure_ascii=False, indent=2))
with io.open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["表名(uuid)", "显示名", "moduleType", "连接", "所属包", "算子数", "SQL长度", "引用表"])
    for r in rows:
        w.writerow([r["name"], r["transferName"], r["moduleType"], r["connection"],
                    r["pack"], r["operators"], r["sql_len"], "; ".join(r["tables"])])
with io.open(OUT_TAB, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["表名", "引用数据集数", "连接", "数据集"])
    for t in tabs:
        w.writerow([t["table"], len(t["datasets"]), "; ".join(t["conns"]), "; ".join(sorted(t["datasets"]))])

log("\n产物: %s / %s / %s / %s" % (OUT_SQL, OUT_CSV, OUT_TAB, OUT_JSON))
