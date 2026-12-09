# -*- coding: utf-8 -*-
"""交付校验：结构检查（快）+ 全量 CRC 校验（慢）"""
import io, os, re, zipfile, datetime as dt, time

D = r"C:\Users\Smile_Arc\Desktop\logs"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_verify_logs.txt"
EOCD = b"PK\x05\x06"
HARD = 1073741824
L = []
def log(s=""):
    print(s); L.append(str(s)); flush_out()
def flush_out():
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))

files = sorted(f for f in os.listdir(D) if f.endswith(".zip"))
recs = []
for f in files:
    m = re.match(r"fanruanlog_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.zip$", f)
    if m:
        recs.append((m.group(1), m.group(2), f, os.path.join(D, f)))
recs.sort()

log("=" * 96)
log("桌面 logs 交付校验   %s" % dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
log("=" * 96)
log("zip 文件数: %d" % len(files))

# ---------- 阶段1：结构检查（读中央目录即可，快） ----------
log("\n【阶段1/2】结构检查（EOCD + 可打开 + 条目数）")
log("-" * 96)
bad = []
tot = 0
t0 = time.time()
for s, e, f, p in recs:
    sz = os.path.getsize(p)
    tot += sz
    d0 = dt.date.fromisoformat(s); d1 = dt.date.fromisoformat(e)
    days = (d1 - d0).days + 1
    with io.open(p, "rb") as fh:
        fh.seek(max(0, sz - 66000)); tail = fh.read()
    if EOCD not in tail:
        bad.append((f, "缺 EOCD（截断）")); log("  ✗ %s  缺 EOCD" % f); continue
    if sz >= HARD:
        bad.append((f, "达到 1GiB")); log("  ✗ %s  达 1GiB" % f); continue
    try:
        z = zipfile.ZipFile(p)
        names = z.namelist()
        # 校验条目结构：每节点每天一个 .gz
        okpat = all(re.search(r"fanruan\.log\.\d{4}-\d{2}-\d{2}\.gz$", n) for n in names)
        log("  ✓ %-46s %9.1f MiB  %2d 条目  %d 天" % (f, sz / 1048576, len(names), days))
        if not okpat:
            log("      ⚠ 存在命名异常的条目: %s" % [n for n in names if not
                re.search(r"fanruan\.log\.\d{4}-\d{2}-\d{2}\.gz$", n)][:3])
    except Exception as ex:
        bad.append((f, str(ex))); log("  ✗ %s  打不开: %s" % (f, ex))

log("\n  结构检查结论: %s" % ("全部通过" if not bad else "异常 %d 个: %s" % (len(bad), bad)))
log("  合计 %.2f GiB   用时 %.1f 秒" % (tot / 1073741824, time.time() - t0))

# ---------- 阶段2：全量 CRC ----------
log("\n【阶段2/2】全量 CRC 校验（testzip，逐个解压校验，慢）")
log("-" * 96)
crc_bad = []
t0 = time.time()
for i, (s, e, f, p) in enumerate(recs, 1):
    try:
        z = zipfile.ZipFile(p)
        r = z.testzip()
        if r is None:
            log("  [%2d/%d] ✓ %s" % (i, len(recs), f))
        else:
            crc_bad.append((f, r)); log("  [%2d/%d] ✗ %s  CRC 失败于 %s" % (i, len(recs), f, r))
    except Exception as ex:
        crc_bad.append((f, str(ex))); log("  [%2d/%d] ✗ %s  异常 %s" % (i, len(recs), f, ex))
log("\n  CRC 结论: %s   用时 %.1f 秒" % ("全部通过" if not crc_bad else "异常 %s" % crc_bad,
                                       time.time() - t0))

# ---------- 阶段3：覆盖度 ----------
log("\n【覆盖度】目标 2026-06-01 ~ 2026-10-14")
log("-" * 96)
cover = {}
for s, e, f, p in recs:
    cur = dt.date.fromisoformat(s); d1 = dt.date.fromisoformat(e)
    while cur <= d1:
        cover.setdefault(cur.isoformat(), []).append(f); cur += dt.timedelta(days=1)
want = []; cur = dt.date(2026, 6, 1)
while cur <= dt.date(2026, 10, 14):
    want.append(cur.isoformat()); cur += dt.timedelta(days=1)
missing = [d for d in want if d not in cover]
dup = {d: v for d, v in cover.items() if len(v) > 1}
log("  目标天数 %d   已覆盖 %d   缺失 %s   重复 %s" % (
    len(want), len([d for d in want if d in cover]),
    missing if missing else "无", list(dup) if dup else "无"))

log("\n" + "=" * 96)
log("【总校验结论】%s" % ("全部通过 ✅" if (not bad and not crc_bad and not missing and not dup)
                        else "存在问题，见上"))
log("=" * 96)
