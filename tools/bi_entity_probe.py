# -*- coding: utf-8 -*-
"""FineBI 资源导出包结构探测"""
import io, os, json, re, zipfile, shutil, sys

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(ROOT, "parsed", "bi_resource")
T = os.path.join(ROOT, "tools", "_bi_probe.txt")
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(T, "w", encoding="utf-8").write("\n".join(L))

# 若未解包则先解包
if not os.path.isdir(OUT):
    with zipfile.ZipFile(r"C:\Users\Smile_Arc\Desktop\resource.zip") as z:
        z.extractall(OUT)

files = []
for r, _, fs in os.walk(OUT):
    for f in sorted(fs):
        if f.endswith(".json"):
            files.append(os.path.join(r, f))
for f in files:
    p = f
    if not os.path.exists(p):
        continue
    s = io.open(p, encoding="utf-8", errors="replace").read()
    log("=" * 96)
    log("%s  (%d 字符)" % (f, len(s)))
    log("=" * 96)
    for kw in ("SELECT", "select", "sqlText", "SqlData", "businessTableBean",
               "tableType", "dataTableBean", "hyperlink", "jump"):
        log("  %-20s %d" % (kw, len(re.findall(re.escape(kw), s))))

    d = json.load(io.open(p, encoding="utf-8"))
    # 列出 list 型顶层键及规模
    log("  顶层 list 键:")
    for k, v in d.items():
        if isinstance(v, list):
            n = len(v)
            inner = 0
            if v and isinstance(v[0], dict):
                for kk, vv in v[0].items():
                    if isinstance(vv, list):
                        inner = len(vv); inn = kk; break
            log("    %-28s %d 项%s" % (k, n, ("（内层 %s %d）" % (inn, inner)) if inner else ""))

    # 数据表定义
    tb = d.get("tableMigrationBeans") or []
    if tb:
        inner = []
        for x in tb:
            inner += (x.get("tableMigrationBeans") or [])
        log("\n  数据表总数: %d" % len(inner))
        if inner:
            b0 = inner[0].get("businessTableBean") or {}
            log("  首个 businessTableBean 键: %s" % list(b0.keys()))
            log("  首个样本(前 500 字): %s" % json.dumps(b0, ensure_ascii=False)[:500])
log("\n已写出: %s" % T)
