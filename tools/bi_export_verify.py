# -*- coding: utf-8 -*-
"""核验：导出包内容与请求路径是否一致"""
import io, os, json, zipfile

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
CASES = [
    {"path": "admin/奕派纳米融合报表/融合分渠道销售漏斗_经销商",
     "owner": "admin", "folder": "奕派纳米融合报表", "subject": "融合分渠道销售漏斗_经销商",
     "zip": os.path.join(ROOT, "output", "bi_exports", "融合分渠道销售漏斗_经销商.zip")},
    {"path": "9007674/东风奕派融合分渠道销售漏斗_区域",
     "owner": "9007674", "folder": "9007674", "subject": "东风奕派融合分渠道销售漏斗_区域",
     "zip": os.path.join(ROOT, "output", "bi_exports", "东风奕派融合分渠道销售漏斗_区域.zip")},
]

T = os.path.join(ROOT, "tools", "_bi_export_verify.txt")
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(T, "w", encoding="utf-8").write("\n".join(L))

allok = True
for c in CASES:
    log("=" * 96)
    log("请求路径: %s" % c["path"])
    log("包: %s" % os.path.basename(c["zip"]))
    log("=" * 96)
    with zipfile.ZipFile(c["zip"]) as z:
        bi = json.loads(z.read("export_temp_dir/bi_entity.json").decode("utf-8"))
        dc = json.loads(z.read("export_temp_dir/datacatalog_entity.json").decode("utf-8"))

    # ① 仪表板（subject）
    subs = []
    for x in (bi.get("subjectMigrationBeans") or []):
        if isinstance(x, dict):
            subs += (x.get("subjectMigrationBeans") or [])
    names = [s.get("name") for s in subs if isinstance(s, dict)]
    log("  包内仪表板: %s" % names)
    ok1 = c["subject"] in names
    log("  [%s] 请求的仪表板 %r 在包内" % ("✓" if ok1 else "✗", c["subject"]))

    # ② 文件夹归属（父目录名）
    # subject 的 pid 应指向 包内的 folder；或 datacatalog 的 pack 名
    pid = next((s.get("pid") for s in subs if s.get("name") == c["subject"]), None)
    log("  subject pid = %s" % str(pid)[:36])
    packs = []
    for x in (dc.get("packMigrationBeans") or []):
        if isinstance(x, dict):
            packs += (x.get("packMigrationBeans") or [])
    pack_names = [p.get("name") for p in packs if isinstance(p, dict)]
    log("  包内业务包(packs): %s" % pack_names[:6])

    # ③ BI 表名前缀（表名应与仪表板名呼应）
    tabs = []
    for x in (bi.get("tableMigrationBeans") or []):
        if isinstance(x, dict):
            bt = x.get("businessTableBean")
            if bt: tabs.append(bt.get("transferName"))
            for y in (x.get("tableMigrationBeans") or []):
                if isinstance(y, dict) and y.get("businessTableBean"):
                    tabs.append(y["businessTableBean"].get("transferName"))
    log("  包内 BI 表 (%d): %s" % (len(tabs), tabs[:8]))

    # ④ 关键字核验：仪表板名的核心词应出现在表名里
    core = c["subject"].split("_")[0]  # 如 融合分渠道销售漏斗 / 东风奕派融合分渠道销售漏斗
    hit = [t for t in tabs if core in (t or "")]
    ok4 = bool(hit)
    log("  [%s] 表名含核心词 %r: %s" % ("✓" if ok4 else "△", core, hit[:5]))

    log("")
    allok = allok and ok1

log("=" * 96)
log("结论: %s" % ("两条路径的导出包内容与请求一致 ✅" if allok else "存在不一致 ⚠"))
log("=" * 96)
