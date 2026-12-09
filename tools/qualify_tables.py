# -*- coding: utf-8 -*-
"""
按数据连接的默认命名空间，补全模板/数据集 SQL 中的裸表名。
输入: 数据集 JSON + 连接清单 JSON
输出: 表名归集表（原表名 / 所属数据集 / 连接 / 连接默认ns / 补全后表名 / 置信度）
用法: qualify_tables.py <BI|FR>
"""
import io, os, sys, json, re, csv, urllib.parse

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
TAG = (sys.argv[1] if len(sys.argv) > 1 else "BI").upper()
DS = os.path.join(ROOT, "output", "%s服务器数据集.json" % TAG)
CONN = os.path.join(ROOT, "tools", "_connections_%s.json" % TAG.lower())
if not os.path.exists(CONN):
    CONN = os.path.join(ROOT, "tools", "_connections.json")   # FR 的旧文件名
OUT_CSV = os.path.join(ROOT, "output", "%s表名补全.csv" % TAG)
OUT_TXT = os.path.join(ROOT, "tools", "_qualify_%s.txt" % TAG.lower())

L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(L))


def parse_ns(url, schema, typ):
    """从 JDBC url + schema 推导默认命名空间（catalog.schema 或 database）"""
    url = (url or "").strip()
    schema = (schema or "").strip()
    typ = (typ or "").lower()
    if not url:
        return schema, "仅 schema 字段"
    u = url[5:] if url.lower().startswith("jdbc:") else url   # "jdbc:" 是 5 个字符
    # 统一取 host 之后、'?' 之前的路径段（兼容 mysql:loadbalance:// 多主机写法）
    m = re.search(r"//[^/]+/([^?]*)", u)
    tail = m.group(1) if m else ""
    segs = [s for s in tail.split("/") if s]

    if typ in ("trino", "presto"):
        if len(segs) >= 2:
            return "%s.%s" % (segs[0], segs[1]), "url: catalog/schema"
        if len(segs) == 1:
            # url 只给了 catalog，schema 常在 schema 字段里
            return ("%s.%s" % (segs[0], schema) if schema else segs[0]), "url catalog + schema 字段"
        return schema, "仅 schema"
    if typ == "starrocks":
        if segs:
            p = segs[0]
            return (p if "." in p else "default_catalog." + p), "url: catalog.schema"
        return schema, "仅 schema"
    if typ == "mysql":
        return (segs[0] if segs else schema), "url: database"
    if typ in ("postgresql", "hw-libr-a", "gaussdb"):
        return (schema or (segs[0] if segs else "public")), "schema 字段"
    if typ in ("dm", "oracle"):
        return (schema or (segs[0] if segs else "")), "schema 字段"
    if typ == "sqlite":
        return "", "本地文件库"
    if typ in ("elastic", "elasticsearch"):
        return "", "检索库（非 SQL 表）"
    return (schema or (segs[0] if segs else "")), "schema/路径"


# ---------------- 构建连接 → 命名空间
cj = json.load(io.open(CONN, encoding="utf-8"))
conn_ns = {}
for x in (cj.get("data") or []):
    name = x.get("connectionName")
    try:
        inner = json.loads(x.get("connectionData") or "{}")
    except Exception:
        inner = {}
    ns, how = parse_ns(inner.get("url"), inner.get("schema"), inner.get("database"))
    conn_ns[name] = {"ns": ns, "type": inner.get("database") or "",
                     "url": inner.get("url") or "", "how": how}

log("=" * 100)
log("%s 表名补全（依据数据连接默认命名空间）" % TAG)
log("=" * 100)
log("连接数: %d" % len(conn_ns))
log("\n命名空间解析（前 20）:")
log("  %-30s %-11s %-34s %s" % ("连接名", "类型", "默认命名空间", "依据"))
for k, v in list(conn_ns.items())[:20]:
    log("  %-30s %-11s %-34s %s" % (str(k)[:30], v["type"][:11], str(v["ns"])[:34], v["how"]))

# ---------------- 逐数据集补全
d = json.load(io.open(DS, encoding="utf-8"))
rows = []
stat = {"total": 0, "bare": 0, "qualified": 0, "no_conn": 0, "empty_ns": 0, "already_ok": 0}
by_table = {}

for x in d["datasets"]:
    conn = x.get("database") or ""
    nsinfo = conn_ns.get(conn)
    ns = nsinfo["ns"] if nsinfo else ""
    for raw in x.get("tables", []):
        stat["total"] += 1
        parts = raw.split(".")
        n = len(parts)
        resolved, conf, note = raw, "", ""
        if n >= 3:
            resolved, conf, note = raw, "完整(3段+)", "无需补全"
            stat["already_ok"] += 1
        elif n == 2:
            # 可能是 schema.table 或 catalog.table；若连接 ns 有 catalog 则补 catalog
            if ns and ns.count(".") == 1 and not raw.lower().startswith(ns.split(".")[0].lower()):
                resolved, conf, note = "%s.%s" % (ns.split(".")[0], raw), "推断(补catalog)", "2段→3段"
                stat["qualified"] += 1
            else:
                resolved, conf, note = raw, "按原样(2段)", "可能已含schema"
                stat["already_ok"] += 1
        else:  # 1 段
            stat["bare"] += 1
            if not nsinfo:
                resolved, conf, note = raw, "无法补全", "连接未在清单中"
                stat["no_conn"] += 1
            elif not ns:
                resolved, conf, note = raw, "无法补全", "连接无默认库"
                stat["empty_ns"] += 1
            else:
                resolved, conf, note = "%s.%s" % (ns, raw), "高", "补默认命名空间"
                stat["qualified"] += 1
        rows.append({"raw": raw, "parts": n, "dataset": x["name"], "connection": conn,
                     "conn_type": nsinfo["type"] if nsinfo else "",
                     "ns": ns, "resolved": resolved, "confidence": conf, "note": note})
        by_table.setdefault(resolved.lower(), {"resolved": resolved, "raw": set(),
                                               "datasets": set(), "conn": set()})
        e = by_table[resolved.lower()]
        e["raw"].add(raw); e["datasets"].add(x["name"]); e["conn"].add(conn)

log("\n" + "=" * 100)
log("一、统计")
log("=" * 100)
log("  表引用总数      : %d" % stat["total"])
log("  裸表名(1段)     : %d" % stat["bare"])
log("  其中已补全      : %d" % stat["qualified"])
log("  无法补全        : %d（连接未登记 %d / 连接无默认库 %d）" % (
    stat["no_conn"] + stat["empty_ns"], stat["no_conn"], stat["empty_ns"]))
log("  已是完整/2段    : %d" % stat["already_ok"])
log("  去重后表数      : %d" % len(by_table))

log("\n" + "=" * 100)
log("二、需要补全的表（裸表名 → 补全后）")
log("=" * 100)
log("  %-34s %-30s %-44s %s" % ("原表名", "连接", "补全后", "数据集"))
shown = 0
for r in rows:
    if r["parts"] == 1:
        log("  %-34s %-30s %-44s %s" % (r["raw"][:34], str(r["connection"])[:30],
                                        r["resolved"][:44], r["dataset"][:26]))
        shown += 1
if shown == 0:
    log("  （无裸表名，全部已带命名空间）")

log("\n" + "=" * 100)
log("三、补全后的表清单（去重）")
log("=" * 100)
log("  %-52s %6s  %s" % ("表名（补全后）", "数据集数", "连接"))
for k, v in sorted(by_table.items(), key=lambda kv: (-len(kv[1]["datasets"]), kv[0])):
    log("  %-52s %6d  %s" % (v["resolved"][:52], len(v["datasets"]),
                            ", ".join(sorted(v["conn"]))[:40]))

with io.open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["原表名", "段数", "数据集", "连接", "连接类型", "连接默认命名空间",
                "补全后表名", "置信度", "说明"])
    for r in rows:
        w.writerow([r["raw"], r["parts"], r["dataset"], r["connection"], r["conn_type"],
                    r["ns"], r["resolved"], r["confidence"], r["note"]])

log("\n产物: %s" % OUT_CSV)
