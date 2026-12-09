# -*- coding: utf-8 -*-
"""深挖 FineBI bi_entity.json：找 SQL、仪表板、组件、跳转"""
import io, os, json, re

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
P = os.path.join(ROOT, "parsed", "bi_resource", "export_temp_dir", "bi_entity.json")
T = os.path.join(ROOT, "tools", "_bi_entity.txt")
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(T, "w", encoding="utf-8").write("\n".join(L))

d = json.load(io.open(P, encoding="utf-8"))

# ① 递归找含 SQL 的节点
log("=" * 96)
log("① 含 SQL 文本的节点")
log("=" * 96)
SQLPAT = re.compile(r"\bselect\b[^;]{20,}", re.I | re.S)
hits = []
def walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            walk(v, path + "/" + str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, path + "[%d]" % i)
    elif isinstance(node, str):
        if len(node) > 60 and SQLPAT.search(node):
            hits.append((path, node))
walk(d)
for path, s in hits[:5]:
    log("\n路径: %s   长度: %d" % (path, len(s)))
    log("  前 600 字: %s" % s[:600].replace("\n", " "))

# ② 仪表板
log("\n" + "=" * 96)
log("② 仪表板（subject）")
log("=" * 96)
sm = d.get("subjectMigrationBeans") or []
def flatten(x):
    if isinstance(x, dict) and isinstance(x.get("subjectMigrationBeans"), list):
        return x["subjectMigrationBeans"]
    return x if isinstance(x, list) else []
subs = []
for x in sm:
    subs += flatten(x)
log("subject 数: %d" % len(subs))
for s in subs:
    if isinstance(s, dict):
        log("  id=%s name=%r type=%s keys=%s" % (
            str(s.get("id"))[:20], s.get("name"), s.get("type"),
            list(s.keys())[:14]))

# ③ 组件
log("\n" + "=" * 96)
log("③ 组件（widget）")
log("=" * 96)
wm = d.get("widgetMigrationBeans") or []
wits = []
for x in wm:
    if isinstance(x, dict):
        for k, v in x.items():
            if isinstance(v, list):
                wits += v
log("widget 数: %d" % len(wits))
types = {}
for w in wits:
    if isinstance(w, dict):
        inner = w.get("widgetIndexConfigBean") or w
        t = inner.get("widgetType") or inner.get("type")
        types[t] = types.get(t, 0) + 1
log("组件类型分布: %s" % types)

# ④ BI 表定义
log("\n" + "=" * 96)
log("④ BI 表定义")
log("=" * 96)
tb = d.get("tableMigrationBeans") or []
for x in tb:
    if not isinstance(x, dict):
        continue
    log("外层键: %s" % list(x.keys()))
    for k, v in x.items():
        if isinstance(v, list):
            log("  %s: %d 项" % (k, len(v)))
            if v and isinstance(v[0], dict):
                log("    首项键: %s" % list(v[0].keys()))
                log("    首项: %s" % json.dumps(v[0], ensure_ascii=False)[:400])

log("\n已写出: %s" % T)
