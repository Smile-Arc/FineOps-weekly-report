# -*- coding: utf-8 -*-
"""FineBI 导出包解析 v2：SQL 定位 / 表间血缘 / 仪表板与组件 / 跳转"""
import io, os, json, re

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
DIR = os.path.join(ROOT, "parsed", "bi_resource", "export_temp_dir")
T = os.path.join(ROOT, "tools", "_bi_v2.txt")
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(T, "w", encoding="utf-8").write("\n".join(L))

d = json.load(io.open(os.path.join(DIR, "bi_entity.json"), encoding="utf-8"))
dc = json.load(io.open(os.path.join(DIR, "datacatalog_entity.json"), encoding="utf-8"))

# ① 精确找含 select 的字符串节点
log("=" * 96)
log("① 含 select 的字符串节点")
log("=" * 96)
found = []
def walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            walk(v, path + "." + str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, path + "[%d]" % i)
    elif isinstance(node, str) and re.search(r"\bselect\b", node, re.I):
        found.append((path, node))
walk(d)
log("命中 %d 处" % len(found))
for path, s in found[:6]:
    log("\n路径: %s   长度: %d" % (path, len(s)))
    log("  内容: %s" % s[:700].replace("\n", " "))

# ② BI 表 + 表间血缘
log("\n" + "=" * 96)
log("② BI 表与血缘（sourceTable 链）")
log("=" * 96)
tables = {}     # uuid -> {name, moduleType, type, engineType, sql?, source}
def reg(bean):
    if not isinstance(bean, dict):
        return
    uid = bean.get("name")
    if not uid:
        return
    tables[uid] = {"name": bean.get("transferName") or bean.get("name"),
                   "moduleType": bean.get("moduleType"),
                   "type": bean.get("type"),
                   "engineType": bean.get("engineType"),
                   "source": bean.get("sourceTable", {}).get("name") if isinstance(bean.get("sourceTable"), dict) else None,
                   "bean": bean}
for x in (d.get("tableMigrationBeans") or []):
    if isinstance(x, dict):
        b = x.get("businessTableBean")
        if b: reg(b)
        for y in (x.get("tableMigrationBeans") or []):
            reg(y.get("businessTableBean") if isinstance(y, dict) else None)
for x in (dc.get("tableMigrationBeans") or []):
    if isinstance(x, dict):
        b = x.get("businessTableBean")
        if b: reg(b)
        for y in (x.get("tableMigrationBeans") or []):
            reg(y.get("businessTableBean") if isinstance(y, dict) else None)
log("BI 表数: %d" % len(tables))
for uid, t in tables.items():
    log("  %-36s %-32s moduleType=%s type=%s engine=%s  ← 来源 %s" % (
        uid[:36], str(t["name"])[:32], t["moduleType"], t["type"], t["engineType"],
        (t["source"] or "无")[:36]))
log("\n血缘边:")
for uid, t in tables.items():
    if t["source"]:
        src = tables.get(t["source"])
        log("  %s  →  %s" % (str(src["name"])[:40] if src else (t["source"] or "?")[:40], str(t["name"])[:40]))

# ③ 仪表板与组件
log("\n" + "=" * 96)
log("③ 仪表板与组件")
log("=" * 96)
subs = []
for x in (d.get("subjectMigrationBeans") or []):
    if isinstance(x, dict):
        subs += (x.get("subjectMigrationBeans") or [])
for s in subs:
    log("  仪表板: id=%s  name=%r" % (str(s.get("id"))[:24], s.get("name")))
    for cid in (s.get("childWidgetItems") or []):
        log("      组件引用: %s" % cid)
wits = []
for x in (d.get("widgetMigrationBeans") or []):
    if isinstance(x, dict):
        cfg = x.get("widgetIndexConfigBean") or {}
        wits.append({"parentId": x.get("parentId"), **cfg})
log("\nwidget 数: %d" % len(wits))
from collections import Counter
tc = Counter(str(w.get("widgetType")) for w in wits)
log("组件类型: %s" % dict(tc))
for w in wits[:4]:
    log("\n  widgetId=%s type=%s keys=%s" % (
        str(w.get("widgetId"))[:20], w.get("widgetType"), list(w.keys())[:14]))

# ④ 跳转/超链接
log("\n" + "=" * 96)
log("④ 组件里的跳转 / 超链接 / 报表引用")
log("=" * 96)
s_all = io.open(os.path.join(DIR, "bi_entity.json"), encoding="utf-8", errors="replace").read()
for kw in (".fvs", ".frm", ".cpt", "hyperlink", "jump", "ReportletName", "previewId", "subjectId"):
    n = len(re.findall(re.escape(kw), s_all))
    if n:
        log("  %-14s %d" % (kw, n))
for m in list(re.finditer(r'"(previewId|subjectId|jumpId|linkId)"\s*:\s*"([^"]+)"', s_all))[:10]:
    log("    %s = %s" % (m.group(1), m.group(2)))
log("\n已写出: %s" % T)
