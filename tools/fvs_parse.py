# -*- coding: utf-8 -*-
"""
解析 .fvs 模板：
  A. 提取所有数据集 SQL（含连接名、分页 SQL）
  B. 从 SQL 解析引用的表（FROM / JOIN，处理 CTE、子查询、schema 前缀）
  C. 提取跳转到其它模板的路径（JSON url / ReportletName / 超链接）
输出：TXT 报告 + JSON 结构化结果
"""
import io, os, re, json, html, sys
from collections import defaultdict, OrderedDict

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
NAME = sys.argv[1] if len(sys.argv) > 1 else "销售总览"
SRC_DIR = os.path.join(ROOT, "parsed", "%s_fvs" % NAME)
TPL = os.path.join(SRC_DIR, "editor.tpl")
OUT_TXT = os.path.join(ROOT, "output", "%s_解析报告.txt" % NAME)
OUT_JSON = os.path.join(ROOT, "output", "%s_解析.json" % NAME)
OUT_SQL = os.path.join(ROOT, "output", "%s_数据集SQL.sql" % NAME)
OUT_CSV = os.path.join(ROOT, "output", "%s_表清单.csv" % NAME)

L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(L))

def read(p):
    return io.open(p, encoding="utf-8", errors="replace").read()

# ============================================================ A. 数据集
CDATA = r"<!\[CDATA\[(.*?)\]\]>"

def parse_datasets(tpl_text):
    """返回 [{name, cls, conn, sql, page_sql, extra}]"""
    out = []
    # 逐个 <TableData ...> ... </TableData> 块
    for m in re.finditer(r"<TableData\b([^>]*)>(.*?)</TableData>", tpl_text, re.S):
        attrs, body = m.group(1), m.group(2)
        name = (re.search(r'\bname="([^"]*)"', attrs) or [None, ""])[1]
        cls = (re.search(r'\bclass="([^"]*)"', attrs) or [None, ""])[1]
        conn = ""
        mc = re.search(r"<DatabaseName>\s*" + CDATA + r"\s*</DatabaseName>", body, re.S)
        if mc:
            conn = mc.group(1).strip()
        sql = ""
        mq = re.search(r"<Query>\s*" + CDATA + r"\s*</Query>", body, re.S)
        if mq:
            sql = mq.group(1).strip()
        page = ""
        mp = re.search(r"<PageQuery>\s*" + CDATA + r"\s*</PageQuery>", body, re.S)
        if mp:
            page = mp.group(1).strip()
        extra = ""
        derived = ""
        if "RecursionTableData" in cls:
            md = re.search(r"<originalTableDataName>\s*" + CDATA + r"\s*</originalTableDataName>",
                           body, re.S)
            if md:
                derived = md.group(1).strip()
            keys = re.findall(r"<([A-Za-z][\w]*)>", body)
            extra = "递归数据集，派生自「%s」，内部字段: %s" % (
                derived or "?", ",".join(sorted(set(keys))[:8]))
        out.append({"name": name, "class": cls, "connection": conn,
                    "sql": sql, "page_sql": page, "note": extra,
                    "derived_from": derived})
    return out

# ============================================================ B. 表解析
SQL_KEYWORDS = {
    "select", "from", "where", "and", "or", "not", "on", "as", "case", "when",
    "then", "else", "end", "group", "by", "order", "having", "limit", "offset",
    "union", "all", "distinct", "left", "right", "inner", "outer", "cross",
    "full", "join", "with", "in", "exists", "between", "like", "is", "null",
    "dual", "values", "set", "into", "update", "delete", "insert",
}

def strip_sql_noise(sql):
    """去掉字符串常量与注释，避免把字面量里的 from 当关键字。"""
    s = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    s = re.sub(r"--[^\n]*", " ", s)
    s = re.sub(r"'(?:[^'\\]|\\.|'')*'", "''", s)      # 单引号字符串
    s = re.sub(r'"(?:[^"\\]|\\.)*"', '""', s)          # 双引号（MySQL 可能是标识符，保留名字）
    return s

def find_cte_names(sql):
    """识别 CTE 名：`name AS (` 形式（WITH/TE 链式定义）。
    注意：不能只抓 WITH 到第一个 SELECT —— CTE 体内就有 SELECT，会漏掉后续 CTE。
    把所有 `标识符 AS (` 都算作 CTE 名，再做表名排除。"""
    return {m.group(1).lower() for m in re.finditer(r"(?i)([A-Za-z_][\w$]*)\s+as\s*\(", sql)}

def extract_tables(sql):
    """从 SQL 提取表名（schema.table 形式保留 schema）。"""
    if not sql.strip():
        return []
    s = strip_sql_noise(sql)
    ctes = find_cte_names(s)
    found = []
    # FROM / JOIN 后紧跟标识符；若紧跟 '(' 则是子查询，跳过
    pat = re.compile(r"(?is)\b(?:from|join)\s+([`\"\[]?[A-Za-z_][\w$]*[`\"\]]?(?:\s*\.\s*[`\"\[]?[A-Za-z_][\w$]*[`\"\]]?)?)")
    for m in pat.finditer(s):
        raw = m.group(1)
        t = re.sub(r"[`\"\[\]\s]", "", raw).strip()
        if not t:
            continue
        low = t.lower()
        if low in SQL_KEYWORDS or low in ctes:
            continue
        if low.startswith("select"):
            continue
        found.append(t)
    # 去重保序
    seen, res = set(), []
    for t in found:
        if t.lower() not in seen:
            seen.add(t.lower()); res.append(t)
    return res

# ============================================================ C. 跳转
def parse_jumps(src_dir):
    """返回 [{path, source, kind, detail}]"""
    res = []
    seen = set()

    def add(path, source, kind, detail=""):
        p = (path or "").strip()
        if not p:
            return
        key = (p, source)
        if key in seen:
            return
        seen.add(key)
        res.append({"path": p, "source": source, "kind": kind, "detail": detail})

    for f in sorted(os.listdir(src_dir)):
        p = os.path.join(src_dir, f)
        if not os.path.isfile(p):
            continue
        ext = os.path.splitext(f)[1].lower()
        if ext not in (".tpl", ".ec", ".chart", ".json"):
            continue
        s = read(p)
        # ① JSON 形式： "pathType":"template","value":"<路径>"（editor.tpl 里被 HTML 转义）
        un = html.unescape(s)
        for m in re.finditer(r'"pathType"\s*:\s*"template"\s*,\s*"value"\s*:\s*"([^"]+)"', un):
            add(m.group(1), f, "JSON url(pathType=template)")
        # ② ReportletName（.ec 超链接）
        for m in re.finditer(r"<ReportletName\b[^>]*>\s*" + CDATA + r"\s*</ReportletName>", s, re.S):
            add(m.group(1), f, "ReportletName CDATA")
        # ③ 兜底：任何以 / 开头、以报表后缀结尾的字符串
        for m in re.finditer(r"[\"'>]([/][^\"'<>\s]{2,200}?\.(?:fvs|cpt|frm))", un):
            add(m.group(1), f, "路径字面量（兜底）")
    return res

# ============================================================ 主流程
log("=" * 100)
log("模板解析报告：%s" % NAME)
log("=" * 100)
if not os.path.exists(TPL):
    log("找不到 editor.tpl: %s" % TPL); sys.exit(1)

tpl = read(TPL)
log("源目录: %s" % SRC_DIR)
log("editor.tpl: %d 字节" % len(tpl.encode("utf-8")))

# ---- A
ds = parse_datasets(tpl)
log("\n" + "=" * 100)
log("一、数据集与 SQL（共 %d 个）" % len(ds))
log("=" * 100)
log("  连接名分布: %s" % ", ".join(
    "%s×%d" % (k, v) for k, v in
    __import__("collections").Counter(d["connection"] for d in ds).items()))
log("  类型分布  : %s" % ", ".join(
    "%s×%d" % (k.split(".")[-1], v) for k, v in
    __import__("collections").Counter(d["class"] for d in ds).items()))

table_usage = defaultdict(list)     # table -> [dataset names]
ds_rows = []
by_name = {d["name"]: d for d in ds}
for d in ds:
    # 递归/派生数据集无自身 SQL → 继承源数据集的表依赖
    if not d["sql"].strip() and d.get("derived_from"):
        src = by_name.get(d["derived_from"])
        d["inherited_tables"] = extract_tables(src["sql"]) if src else []
    else:
        d["inherited_tables"] = []

sql_dump = ["-- %s 数据集 SQL 全集" % NAME,
            "-- 提取自 editor.tpl；连接均为 %s" % (ds[0]["connection"] if ds else "-"),
            "-- 生成时间: 见文件系统时间；共 %d 个数据集" % len(ds), ""]
for i, d in enumerate(ds, 1):
    tables = extract_tables(d["sql"])
    inherited = False
    if not tables and d.get("inherited_tables"):
        tables = d["inherited_tables"]
        inherited = True
    for t in tables:
        table_usage[t].append(d["name"])
    ds_rows.append({"index": i, "name": d["name"], "connection": d["connection"],
                    "class": d["class"], "sql_len": len(d["sql"]),
                    "tables": tables, "sql": d["sql"],
                    "page_sql": d["page_sql"], "note": d["note"]})
    log("\n[%02d] %s" % (i, d["name"]))
    log("     连接: %s   类型: %s   SQL 长度: %d  分页SQL: %s" % (
        d["connection"] or "(无)", d["class"].split(".")[-1], len(d["sql"]),
        "有" if d["page_sql"] else "无"))
    if d["note"]:
        log("     备注: %s" % d["note"])
    if tables:
        log("     引用表: %s%s" % (", ".join(tables),
                                ("  ←（继承自「%s」，本数据集无自身 SQL）" % d["derived_from"])
                                if inherited else ""))
    elif d["sql"].strip():
        log("     引用表: （无表依赖：纯计算/仅常量与函数，SQL 中无 FROM）")
    else:
        log("     引用表: （非 SQL 数据集）")
    # 写入 .sql 文件
    sql_dump.append("-- " + "=" * 92)
    sql_dump.append("-- [%02d] %s   连接: %s   类型: %s" % (
        i, d["name"], d["connection"] or "-", d["class"].split(".")[-1]))
    if tables:
        sql_dump.append("-- 引用表: %s" % ", ".join(tables))
    if d["note"]:
        sql_dump.append("-- 备注: %s" % d["note"])
    sql_dump.append("-- " + "=" * 92)
    sql_dump.append(d["sql"].strip() if d["sql"].strip() else "-- （无 SQL）")
    if d["page_sql"]:
        sql_dump.append("")
        sql_dump.append("-- PageQuery（分页）:")
        sql_dump.append(d["page_sql"].strip())
    sql_dump.append("")

# ---- B
log("\n" + "=" * 100)
log("二、去重后的表清单（按被引用次数排序）")
log("=" * 100)
if table_usage:
    rows = sorted(table_usage.items(), key=lambda kv: (-len(kv[1]), kv[0].lower()))
    log("%-46s %6s  %s" % ("表名", "次数", "被哪些数据集使用"))
    log("-" * 100)
    for t, users in rows:
        log("%-46s %6d  %s" % (t, len(users), ", ".join(users)))
    log("-" * 100)
    log("合计: %d 张不同的表" % len(rows))
    # 按 schema 归类
    by_schema = defaultdict(list)
    for t in table_usage:
        if "." in t:
            sch = t.split(".", 1)[0]
        else:
            sch = "(无 schema 前缀)"
        by_schema[sch].append(t)
    log("\n按 schema 归类:")
    for sch in sorted(by_schema):
        log("  %-24s %d 张: %s" % (sch, len(by_schema[sch]), ", ".join(sorted(by_schema[sch]))))
else:
    log("(未识别到任何表)")

# ---- C
jumps = parse_jumps(SRC_DIR)
log("\n" + "=" * 100)
log("三、跳转到的其它模板（共 %d 条引用）" % len(jumps))
log("=" * 100)
uniq_paths = OrderedDict()
for j in jumps:
    uniq_paths.setdefault(j["path"], []).append(j)
log("去重后 %d 个不同目标：\n" % len(uniq_paths))
log("%-58s %6s  %s" % ("目标路径", "引用数", "来源"))
log("-" * 100)
for path, refs in uniq_paths.items():
    srcs = sorted({r["source"] for r in refs})
    log("%-58s %6d  %s" % (path[:58], len(refs), ", ".join(srcs)))
log("-" * 100)
log("\n按来源文件明细：")
for j in jumps:
    log("  [%-42s] %-28s %s" % (j["source"], j["kind"], j["path"]))
if not jumps:
    log("  (未发现跳转)")

# ---- 汇总
log("\n" + "=" * 100)
log("四、汇总")
log("=" * 100)
log("  数据集        : %d 个（SQL 数据集 %d）" % (
    len(ds), sum(1 for d in ds if d["sql"].strip())))
log("  数据表        : %d 张" % len(table_usage))
log("  跳转目标模板  : %d 个（引用 %d 次）" % (len(uniq_paths), len(jumps)))

# ---- JSON
io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps({
    "template": NAME,
    "datasets": ds_rows,
    "tables": [{"table": t, "count": len(u), "datasets": u}
               for t, u in sorted(table_usage.items(), key=lambda kv: (-len(kv[1]), kv[0].lower()))],
    "jumps": jumps,
    "unique_jump_paths": list(uniq_paths.keys()),
}, ensure_ascii=False, indent=2))

# ---- SQL 全集
io.open(OUT_SQL, "w", encoding="utf-8").write("\n".join(sql_dump))

# ---- 表清单 CSV
import csv
with io.open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["表名", "schema", "引用次数", "被哪些数据集使用"])
    for t, users in sorted(table_usage.items(), key=lambda kv: (-len(kv[1]), kv[0].lower())):
        sch = t.split(".", 1)[0] if "." in t else ""
        w.writerow([t, sch, len(users), "; ".join(users)])

log("\nTXT 报告 : %s" % OUT_TXT)
log("SQL 全集 : %s  (%d 字节)" % (OUT_SQL, len("\n".join(sql_dump).encode("utf-8"))))
log("表清单   : %s" % OUT_CSV)
log("JSON 结果: %s" % OUT_JSON)
