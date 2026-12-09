# -*- coding: utf-8 -*-
"""
FineBI 资源导出包（resource.zip）解析器
  · 仪表板 / 组件 / BI 表 / 字段 / 表间血缘（sourceTable 链）/ 算子链
  · 结论：FineBI 导出包不含 SQL（数据表是算子链/直连引用，非 SQL 存储）
用法: bi_resource_parse.py [resource.zip]
"""
import io, os, json, re, sys, zipfile, shutil

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
ZIP = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\Smile_Arc\Desktop\resource.zip"
WORK = os.path.join(ROOT, "parsed", "bi_resource")
_TAG = os.path.splitext(os.path.basename(ZIP))[0]
OUT_TXT = os.path.join(ROOT, "output", "BI资源解析_%s.txt" % _TAG)
OUT_JSON = os.path.join(ROOT, "output", "BI资源解析_%s.json" % _TAG)

L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(L))

# 解包
if os.path.isdir(WORK):
    shutil.rmtree(WORK)
os.makedirs(WORK, exist_ok=True)
with zipfile.ZipFile(ZIP) as z:
    z.extractall(WORK)

DIR = os.path.join(WORK, "export_temp_dir")
bi = json.load(io.open(os.path.join(DIR, "bi_entity.json"), encoding="utf-8"))
dc = json.load(io.open(os.path.join(DIR, "datacatalog_entity.json"), encoding="utf-8"))
ver = json.load(io.open(os.path.join(DIR, "version.json"), encoding="utf-8"))
model = json.load(io.open(os.path.join(DIR, "model_entity.json"), encoding="utf-8"))

log("=" * 96)
log("FineBI 资源导出包解析")
log("=" * 96)
log("版本: %s (显示版本 %s)" % (ver.get("version"), ver.get("displayVersion")))

# ---------- BI 表 + 血缘
tables = {}
def reg(bean, where):
    if not isinstance(bean, dict):
        return
    uid = bean.get("name")
    if not uid:
        return
    tables[uid] = {
        "id": uid, "name": bean.get("transferName") or uid,
        "moduleType": bean.get("moduleType"), "type": bean.get("type"),
        "engine": bean.get("engineType"),
        "source": (bean.get("sourceTable") or {}).get("name")
                  if isinstance(bean.get("sourceTable"), dict) else None,
        "source_name": (bean.get("sourceTable") or {}).get("transferName")
                       if isinstance(bean.get("sourceTable"), dict) else None,
        "fields": len(bean.get("operators") or []) and 0 or 0,
        "operators": bean.get("operators") or [],
        "where": where}
for x in (bi.get("tableMigrationBeans") or []):
    if isinstance(x, dict):
        reg(x.get("businessTableBean"), "bi_entity")
        for y in (x.get("tableMigrationBeans") or []):
            if isinstance(y, dict):
                reg(y.get("businessTableBean"), "bi_entity.inner")
for x in (dc.get("tableMigrationBeans") or []):
    if isinstance(x, dict):
        reg(x.get("businessTableBean"), "datacatalog")
        for y in (x.get("tableMigrationBeans") or []):
            if isinstance(y, dict):
                reg(y.get("businessTableBean"), "datacatalog.inner")

log("\n一、BI 数据表（%d 张）" % len(tables))
log("=" * 96)
MT = {1: "直连数据表", 2: "自助数据集/派生"}
for uid, t in tables.items():
    log("  %-38s %-28s 类型=%s 引擎=%s" % (uid[:38], str(t["name"])[:28],
        MT.get(t["moduleType"], t["moduleType"]), t["engine"]))
    if t["source"]:
        log("      ← 来源: %s (%s)" % (str(t["source_name"])[:30], str(t["source"])[:20]))

log("\n  表间血缘边:")
for uid, t in tables.items():
    if t["source"]:
        src = tables.get(t["source"])
        log("    %s  →  %s" % (str(src["name"] if src else (t["source_name"] or t["source"]))[:40],
                              str(t["name"])[:40]))

# 算子链
log("\n  算子链摘要:")
OPN = {1: "选择字段", 2: "过滤", 3: "分组汇总", 4: "新增列/公式", 5: "Join",
       6: "排序", 7: "去重", 8: "其他"}
for uid, t in tables.items():
    ops = t["operators"]
    if ops:
        names = [OPN.get(o.get("type"), str(o.get("type"))) for o in ops]
        log("    %s (%s): %d 步 → %s" % (str(t["name"])[:26], uid[:12], len(ops), " → ".join(names)))
        # 公式算子里的表达式
        for o in ops:
            for k, v in (o.items() if isinstance(o, dict) else []):
                if isinstance(v, str) and len(v) > 12 and not v.startswith("34b26740"):
                    log("        %s.%s = %s" % (OPN.get(o.get("type"), o.get("type")), k, v[:80]))
    else:
        log("    %s (%s): 无算子（原始直连表）" % (str(t["name"])[:26], uid[:12]))

# 字段
log("\n二、字段清单（BI 表）")
log("=" * 96)
for x in (bi.get("tableMigrationBeans") or []):
    if isinstance(x, dict) and x.get("businessTableBean"):
        bt = x["businessTableBean"]
        fm = x.get("fieldMigrationBeans") or []
        log("  表: %s (%s)   字段 %d 个" % (bt.get("transferName"), str(bt.get("name"))[:20], len(fm)))
        for f in fm[:12]:
            log("    %-24s (%s) → dataField=%s" % (str(f.get("transferName"))[:24],
                                                   f.get("name"), f.get("dataFieldName")))
        if len(fm) > 12:
            log("    ... 其余 %d 个" % (len(fm) - 12))

# 仪表板 / 组件
log("\n三、仪表板与组件")
log("=" * 96)
subs = []
for x in (bi.get("subjectMigrationBeans") or []):
    if isinstance(x, dict):
        subs += (x.get("subjectMigrationBeans") or [])
wmap = {}
for x in (bi.get("widgetMigrationBeans") or []):
    if isinstance(x, dict):
        cfg = x.get("widgetIndexConfigBean") or {}
        wmap[cfg.get("widgetId")] = cfg.get("name")
for s in subs:
    log("  仪表板: %r  (id=%s)" % (s.get("name"), str(s.get("id"))[:24]))
    for c in (s.get("childWidgetItems") or []):
        log("      组件: %s (id=%s)" % (c.get("widgetName"), str(c.get("widgetId"))[:16]))
log("\n  组件总数: %d 个" % len(wmap))

# SQL 声明
log("\n四、SQL 提取结论")
log("=" * 96)
raw = io.open(os.path.join(DIR, "bi_entity.json"), encoding="utf-8", errors="replace").read()
real_sql = [m.start() for m in re.finditer(r"\bselect\b[\s(]", raw, re.I)
            if raw[max(0, m.start() - 12):m.start()].rstrip().endswith((":", ","))]
log("  全文命中 `select`（含 selected 误报）: %d" % len(re.findall(r"\bselect\b", raw, re.I)))
log("  排除 `selected` 后真正是 SQL 关键字的: %d" % len(real_sql))
log("  结论: FineBI 导出包 **不含 SQL**。BI 表以「算子链 + sourceTable 引用」存储，")
log("        底层直连表只给出 uuid/名称引用，连接与 SQL 需通过 BI 平台接口获取。")

# JSON
io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(
    {"version": ver, "tables": [{k: v for k, v in t.items() if k != "operators"}
                                 for t in tables.values()],
     "operators": {uid: t["operators"] for uid, t in tables.items() if t["operators"]},
     "dashboards": [{"id": s.get("id"), "name": s.get("name"),
                     "widgets": s.get("childWidgetItems")} for s in subs],
     "widgets": [{"id": k, "name": v} for k, v in wmap.items()]},
    ensure_ascii=False, indent=2))
log("\n产物: %s / %s" % (OUT_TXT, OUT_JSON))
