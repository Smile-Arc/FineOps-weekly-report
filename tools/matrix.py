# -*- coding: utf-8 -*-
"""完整性矩阵：逐包解析 节点×日期，检测缺漏/重复/节点出现时间"""
import io, os, re, zipfile, datetime as dt, json
from collections import defaultdict

D = r"C:\Users\Smile_Arc\Desktop\logs"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_matrix.txt"
L = []
def log(s=""):
    print(s); L.append(str(s))
def flush():
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))

files = sorted(f for f in os.listdir(D) if f.endswith(".zip"))
recs = []
for f in files:
    m = re.match(r"fanruanlog_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.zip$", f)
    if m:
        recs.append((m.group(1), m.group(2), f, os.path.join(D, f)))
recs.sort()

log("=" * 100)
log("完整性矩阵：节点 × 日期")
log("=" * 100)
log("包数: %d" % len(recs))

# (date, node) -> [(zipfile, entryname, size)]
cell = defaultdict(list)
pat = re.compile(r"^(?P<svc>[^/]+)/(?P<node>[^/]+)/(?P<date>\d{4}-\d{2}-\d{2})/"
                 r"(?P<fname>.+)$")
anomalies = []

for s, e, f, p in recs:
    try:
        z = zipfile.ZipFile(p)
    except Exception as ex:
        anomalies.append((f, "打不开: %s" % ex)); continue
    for info in z.infolist():
        m = pat.match(info.filename)
        if not m:
            anomalies.append((f, "路径异常: %s" % info.filename)); continue
        d = m.group("date"); node = m.group("node")
        # 区间校验：文件日期必须落在该包声明的区间内
        if not (s <= d <= e):
            anomalies.append((f, "条目日期 %s 不在区间 %s~%s" % (d, s, e)))
        cell[(d, node)].append((f, info.filename, info.file_size))

dates = sorted({k[0] for k in cell})
nodes = sorted({k[1] for k in cell})
log("\n日期范围: %s ~ %s  共 %d 天" % (dates[0], dates[-1], len(dates)))
log("节点: %s" % nodes)

# 各节点首末出现日期
log("\n【各节点日志起止】")
for n in nodes:
    ds = sorted(d for (d, nn) in cell if nn == n)
    log("  %-30s 首 %s   末 %s   共 %d 天" % (n, ds[0], ds[-1], len(ds)))

# 每天应有哪些节点：以「已出现的节点集合」为基准，逐日检查
log("\n【逐日节点数】")
log("  日期          节点数  节点列表")
prev = set()
for d in dates:
    cur = {n for (dd, n) in cell if dd == d}
    mark = ""
    if cur != prev:
        added = cur - prev; removed = prev - cur
        if added: mark += "  ← 新增 %s" % sorted(added)
        if removed: mark += "  ← 消失 %s" % sorted(removed)
    log("  %s    %d     %s%s" % (d, len(cur), ",".join(sorted(x.split("-")[0] for x in cur)), mark))
    prev = cur

# 重复检测
dups = {k: v for k, v in cell.items() if len(v) > 1}
log("\n【重复条目检测】(同一 节点+日期 出现在多个包/多个条目)")
if dups:
    for k, v in sorted(dups.items()):
        log("  ⚠ %s %s :" % k)
        for f, name, sz in v:
            log("       %s  %s  %d 字节" % (f, name, sz))
else:
    log("  无重复 ✅")

# 逐日按节点期望值校验（节点一旦出现，之后每天都应有）
log("\n【缺漏检测】以「节点首现日期之后每天都应有」为规则")
miss = []
for n in nodes:
    ds = sorted(d for (d, nn) in cell if nn == n)
    first = ds[0]
    for d in dates:
        if d >= first and (d, n) not in cell:
            miss.append((d, n))
if miss:
    for d, n in miss:
        log("  ⚠ 缺 %s / %s" % (d, n))
else:
    log("  无缺漏 ✅")

log("\n【异常条目】")
if anomalies:
    for f, w in anomalies[:30]:
        log("  ⚠ %s : %s" % (f, w))
else:
    log("  无 ✅")

# 汇总
tot_entries = sum(len(v) for v in cell.values())
tot_bytes = sum(sz for v in cell.values() for _, _, sz in v)
log("\n【汇总】")
log("  唯一 (日期,节点) 组合: %d" % len(cell))
log("  条目总数: %d" % tot_entries)
log("  解压后总字节: %d (%.2f GiB)" % (tot_bytes, tot_bytes / 1073741824))
log("  天数: %d" % len(dates))

flush()
log("\n已写出: %s" % OUT)
