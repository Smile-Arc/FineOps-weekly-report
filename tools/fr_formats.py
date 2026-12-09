# -*- coding: utf-8 -*-
"""下载 FR 集群三种格式样本，判断解析可行性"""
import io, os, sys, json, zipfile, re, gzip
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
import fvs_lib as L

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(ROOT, "tools", "_fr_formats.txt")
SAVE = os.path.join(ROOT, "output", "templates_FR_probe")
os.makedirs(SAVE, exist_ok=True)
L2 = []
def log(s=""):
    print(s); L2.append(str(s)); io.open(OUT, "w", encoding="utf-8").write("\n".join(L2))

SAMPLES = [
    ("第一张FVS模板.fvs", 1360172),
    ("GettingStarted.cpt", 23645),
    ("WorkBook1.cpt", 1950),
    ("整车物流发运.frm", 4408622),
]

s = L.FineOpsSession(cluster="fr", logfn=lambda x: None)
s.login()
log("FR 会话 OK projectId=%s" % s.project_id)

for name, expect in SAMPLES:
    res = name
    log("\n" + "=" * 96)
    log("样本: %s  (清单 size=%d)" % (name, expect))
    log("=" * 96)
    ok, fp, size, msg = L.download_template(s, res, SAVE)
    if not ok:
        log("  ✗ 下载失败: %s" % msg); continue
    log("  ✓ 下载 %d 字节 (%.1f KiB)%s" % (
        size, size / 1024.0, "" if not expect or size == expect else "  ⚠ 与清单不一致"))

    head = io.open(fp, "rb").read(64)
    log("  头 16 字节: %s" % head[:16].hex())
    log("  repr: %r" % head[:24])

    if zipfile.is_zipfile(fp):
        with zipfile.ZipFile(fp) as z:
            names = z.namelist()
        log("  格式: ZIP 容器，%d 条目" % len(names))
        from collections import Counter
        ext = Counter(os.path.splitext(n)[1].lower() or "(无)" for n in names)
        log("  条目类型: %s" % dict(ext))
        log("  前 15 条目: %s" % names[:15])
        # 是否 fvs 结构（有 editor.tpl）
        log("  含 editor.tpl: %s  含 store.json: %s" % (
            "editor.tpl" in names, "store.json" in names))
    else:
        txt = None
        for enc in ("utf-8", "gbk", "latin-1"):
            try:
                txt = io.open(fp, encoding=enc, errors="strict").read(400)
                log("  文本可读 (%s)，前 200 字:" % enc)
                log("    %r" % txt[:200])
                break
            except Exception:
                continue
        if txt is None:
            log("  格式: 不可读文本（二进制/加密）")
        # 直方特征
        raw = io.open(fp, "rb").read()
        for kw in (b"<WorkBook", b"<Report", b"select", b"SELECT", b"<!DOCTYPE"):
            log("    含 %-12r : %d 次" % (kw, raw.count(kw)))
