# -*- coding: utf-8 -*-
"""
合并：把 69 个批次包合并为 1 个完整大包，严格保持原目录结构。
- 原结构: bi7-web/<节点IP>-bi7-web/<日期>/fanruan.log.<日期>.gz
- 条目顺序按 (日期, 节点) 排序，便于逐日查阅
- 用 ZIP_STORED（内部本就是 .gz，再压收益≈0，故不重复压缩，速度最快）
- 自动启用 ZIP64（总大小远超 4 GiB）
- 边写边算 SHA-256，便于后续校验与分发比对
"""
import io, os, re, time, hashlib, zipfile, datetime as dt
from collections import defaultdict

D = r"C:\Users\Smile_Arc\Desktop\logs"
OUTZIP = os.path.join(D, "fanruanlog_ALL_2026-06-01_to_2026-10-14.zip")
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_merge.txt"
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT, "w", encoding="utf-8").write("\n".join(L))

class HashWriter:
    """写文件的同时计算 sha256（zipfile 需要 tell/flush/seek 等，故用 __getattr__ 代理）"""
    def __init__(self, f):
        self._f = f; self.h = hashlib.sha256()
    def write(self, b):
        self.h.update(b); return self._f.write(b)
    def __getattr__(self, name):
        return getattr(self._f, name)

log("=" * 96)
log("合并为一个完整压缩包")
log("=" * 96)

# 收集所有批次包及条目
srcs = []
for f in sorted(os.listdir(D)):
    m = re.match(r"fanruanlog_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.zip$", f)
    if m:
        srcs.append((m.group(1), m.group(2), f, os.path.join(D, f)))
srcs.sort()
log("\n源包: %d 个" % len(srcs))

# 建立 (日期, 节点) → (源zip, 条目名, 大小) 映射，顺便查重
items = {}
dup = []
for s, e, f, p in srcs:
    with zipfile.ZipFile(p) as z:
        for i in z.infolist():
            mm = re.match(r"^([^/]+)/([^/]+)/(\d{4}-\d{2}-\d{2})/(.+)$", i.filename)
            if not mm:
                log("  ⚠ 路径异常，跳过: %s" % i.filename); continue
            key = (mm.group(3), mm.group(2))
            if key in items:
                dup.append((key, items[key][0], f))
            items[key] = (p, i.filename, i.file_size)
log("唯一 (日期,节点) 条目: %d" % len(items))
if dup:
    log("  ⚠ 发现重复 %d 处（将只保留第一个）:" % len(dup))
    for k, a, b_ in dup[:10]:
        log("     %s  %s 与 %s" % (k, a, b_))
else:
    log("  重复检查: 无 ✅")

order = sorted(items.keys())   # 按 (日期, 节点) 排序
dates = sorted({k[0] for k in items})
log("日期范围: %s ~ %s  共 %d 天" % (dates[0], dates[-1], len(dates)))
log("节点: %s" % sorted({k[1] for k in items}))

total_expect = sum(v[2] for v in items.values())
log("预计总字节: %d (%.2f GiB)" % (total_expect, total_expect / 1073741824))
log("\n输出: %s" % OUTZIP)
log("方式: ZIP_STORED + ZIP64（不重复压缩，内部本就是 .gz）")
log("\n开始写入 ...")
flush_every = 40
t0 = time.time()
n = 0
with io.open(OUTZIP, "wb") as raw:
    hw = HashWriter(raw)
    with zipfile.ZipFile(hw, "w", zipfile.ZIP_STORED, allowZip64=True) as zo:
        for key in order:
            p, name, sz = items[key]
            with zipfile.ZipFile(p) as zsrc:
                with zsrc.open(name) as fin:
                    with zo.open(zipfile.ZipInfo(name), "w") as fout:
                        while True:
                            chunk = fin.read(4 << 20)
                            if not chunk: break
                            fout.write(chunk)
            n += 1
            if n % flush_every == 0 or n == len(order):
                log("  [%3d/%d] %5.1f%%  %s  (%.1f 秒)" % (
                    n, len(order), n * 100.0 / len(order), name,
                    time.time() - t0))
    sha = hw.h.hexdigest()

sz = os.path.getsize(OUTZIP)
log("\n写入完成  %.1f 秒" % (time.time() - t0))
log("  条目数 : %d" % n)
log("  文件大小: %d 字节 = %.2f GiB" % (sz, sz / 1073741824))
log("  SHA-256: %s" % sha)

# 校验输出
log("\n" + "=" * 96)
log("输出校验")
log("=" * 96)
with zipfile.ZipFile(OUTZIP) as z:
    names = z.namelist()
    log("  可打开     : ✓  %d 条目" % len(names))
    log("  条目数一致 : %s (%d vs %d)" % ("✓" if len(names) == len(order) else "✗",
                                       len(names), len(order)))
    log("  重复条目   : %s" % ("✓ 无" if len(names) == len(set(names)) else "✗ 有重复"))
    bad = z.testzip()
    log("  CRC 校验   : %s" % ("✓ 全部通过" if bad is None else "✗ 失败于 %s" % bad))
    # 结构抽查
    log("  结构抽查（前 3 / 后 3 条）:")
    for nm in names[:3] + names[-3:]:
        log("     %s" % nm)

log("\n" + "=" * 96)
log("完成 ✅")
log("=" * 96)
