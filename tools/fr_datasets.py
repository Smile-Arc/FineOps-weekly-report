# -*- coding: utf-8 -*-
"""
FineReport 服务器数据集解析
  · 输入: /finereport/decision/v10/dataset 的响应 JSON（HAR 抓取或实时获取）
  · 解密: datasetData.query 为 AES-128-ECB(+PKCS7)，密钥 = Dec.system.decryptionKey
  · 输出: SQL 全集 / 数据集清单 / 表清单 / JSON
用法:
  python fr_datasets.py [dataset.json] [--key KEY]
"""
import io, os, sys, json, re, csv, base64, subprocess, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fvs_lib import extract_tables

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
SRC = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") \
      else os.path.join(ROOT, "tools", "_dataset_list.json")
KEY = b"FGljWYEQgXJGEhTP"
for i, a in enumerate(sys.argv):
    if a == "--key" and i + 1 < len(sys.argv):
        KEY = sys.argv[i + 1].encode()

TAG = "FR"
for _i, _a in enumerate(sys.argv):
    if _a == "--tag" and _i + 1 < len(sys.argv):
        TAG = sys.argv[_i + 1]
OUT_SQL = os.path.join(ROOT, "output", "%s服务器数据集_SQL.sql" % TAG)
OUT_CSV = os.path.join(ROOT, "output", "%s服务器数据集_清单.csv" % TAG)
OUT_TAB = os.path.join(ROOT, "output", "%s服务器数据集_表清单.csv" % TAG)
OUT_JSON = os.path.join(ROOT, "output", "%s服务器数据集.json" % TAG)
OUT_TXT = os.path.join(ROOT, "tools", "_fr_datasets.txt")

L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(L))

def aes_decrypt_b64(b64: str, key: bytes) -> str:
    """openssl aes-128-ecb 解密（避免依赖第三方加密库）"""
    raw = base64.b64decode(b64)
    with tempfile.TemporaryDirectory() as td:
        ci, co = os.path.join(td, "i"), os.path.join(td, "o")
        io.open(ci, "wb").write(raw)
        r = subprocess.run(["openssl", "enc", "-d", "-aes-128-ecb", "-K", key.hex(),
                            "-in", ci, "-out", co], capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "replace")[:120])
        return io.open(co, "rb").read().decode("utf-8", "replace")

log("=" * 100)
log("FineReport 服务器数据集解析")
log("源: %s" % SRC)
log("密钥: %r (%d 字节)" % (KEY, len(KEY)))
log("=" * 100)

d = json.load(io.open(SRC, encoding="utf-8"))
arr = d.get("data") or []
log("数据集总数: %d" % len(arr))

rows, sql_dump, failures = [], [], []
table_usage = {}
for x in arr:
    name = x.get("datasetName")
    typ = x.get("datasetType")
    try:
        inner = json.loads(x.get("datasetData") or "{}")
    except Exception as e:
        failures.append((name, "datasetData 非 JSON: %s" % e)); continue
    db = inner.get("database") or ""
    enc = inner.get("query") or ""
    params = inner.get("parameters") or []
    sql, err = "", ""
    if enc:
        try:
            sql = aes_decrypt_b64(enc, KEY)
        except Exception as e:
            err = str(e); failures.append((name, err))
    tabs = extract_tables(sql) if sql else []
    for t in tabs:
        table_usage.setdefault(t.lower(), {"table": t, "datasets": []})["datasets"].append(name)
    rows.append({"name": name, "type": typ, "database": db,
                 "params": len(params) if isinstance(params, list) else 0,
                 "sql_len": len(sql), "tables": tabs, "sql": sql, "error": err})
    if sql:
        sql_dump.append("-- " + "=" * 92)
        sql_dump.append("-- %s   连接: %s   类型: %s   参数: %d 个" % (name, db, typ, len(params) if isinstance(params, list) else 0))
        sql_dump.append("-- 引用表: %s" % (", ".join(tabs) if tabs else "（未识别）"))
        sql_dump.append("-- " + "=" * 92)
        sql_dump.append(sql.rstrip())
        sql_dump.append("")

ok = [r for r in rows if r["sql"]]
log("\n解密成功: %d / %d" % (len(ok), len([r for r in rows if r.get("sql_len") or r["error"]])))
if failures:
    log("失败 %d 条:" % len(failures))
    for n, e in failures[:15]:
        log("  ✗ %-24s %s" % (n, e))

log("\n" + "=" * 100)
log("一、数据集清单（前 30）")
log("=" * 100)
log("  %-28s %-6s %-28s %6s %6s" % ("名称", "类型", "连接", "参数", "表数"))
for r in rows[:30]:
    log("  %-28s %-6s %-28s %6d %6d" % (
        str(r["name"])[:28], str(r["type"])[:6], r["database"][:28], r["params"], len(r["tables"])))

log("\n" + "=" * 100)
log("二、表汇总")
log("=" * 100)
tabs = sorted(table_usage.values(), key=lambda x: (-len(x["datasets"]), x["table"].lower()))
log("%-50s %6s  %s" % ("表名", "数据集数", "部分数据集"))
log("-" * 100)
for t in tabs:
    log("%-50s %6d  %s" % (t["table"], len(t["datasets"]), ", ".join(t["datasets"][:4])))
log("-" * 100)
log("合计 %d 张不同的表" % len(tabs))

io.open(OUT_SQL, "w", encoding="utf-8").write("\n".join(sql_dump))
io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(
    {"source": SRC, "key_len": len(KEY), "datasets": rows,
     "tables": [{"table": t["table"], "count": len(t["datasets"]), "datasets": t["datasets"]} for t in tabs],
     "failures": failures}, ensure_ascii=False, indent=2))
with io.open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["数据集名", "类型", "数据库连接", "参数个数", "解密后SQL长度", "引用表"])
    for r in rows:
        w.writerow([r["name"], r["type"], r["database"], r["params"], r["sql_len"],
                    "; ".join(r["tables"])])
with io.open(OUT_TAB, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["表名", "schema", "引用它的数据集数", "数据集"])
    for t in tabs:
        sch = t["table"].split(".", 1)[0] if "." in t["table"] else ""
        w.writerow([t["table"], sch, len(t["datasets"]), "; ".join(t["datasets"])])

log("\n" + "=" * 100)
log("产物")
log("=" * 100)
log("  SQL 全集 : %s (%d 字节)" % (OUT_SQL, os.path.getsize(OUT_SQL)))
log("  数据集清单: %s" % OUT_CSV)
log("  表清单   : %s" % OUT_TAB)
log("  JSON     : %s" % OUT_JSON)
