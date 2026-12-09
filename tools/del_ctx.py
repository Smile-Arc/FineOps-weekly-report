# -*- coding: utf-8 -*-
"""在已缓存的 JS 里找 data.addRecordV2 / data.deleteRecord 的真实调用上下文"""
import io, os, re

CACHE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\js_cache"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\del_ctx.txt"
L = []
pats = [r'data\.addRecordV2', r'data\.deleteRecord', r'data\.deleteRecords', r'data\.delRecord',
        r'DeleteRecordsByFilter', r'DeleteAllRecords']
for fn in sorted(os.listdir(CACHE)):
    if not fn.endswith(".js"):
        continue
    p = os.path.join(CACHE, fn)
    txt = io.open(p, "rb").read().decode("utf-8", errors="ignore")
    for pat in pats:
        for m in re.finditer(pat, txt):
            seg = txt[max(0, m.start() - 450):m.start() + 650].replace("\n", " ")
            L.append(f"\n### [{fn}] {pat} @{m.start()}\n{seg}")
            break          # 每个模式每个文件只取第一处，够看结构

# 另外找带 recordIds / recordId 的删除相关片段
KEY = re.compile(r'(recordIds|recordId)')
for fn in sorted(os.listdir(CACHE)):
    if not fn.endswith(".js"):
        continue
    txt = io.open(os.path.join(CACHE, fn), "rb").read().decode("utf-8", errors="ignore")
    cnt = 0
    for m in re.finditer(r'deleteRecord', txt):
        seg = txt[max(0, m.start() - 300):m.start() + 500].replace("\n", " ")
        if "recordId" in seg:
            L.append(f"\n~~~ [{fn}] deleteRecord+recordId @{m.start()}\n{seg}")
            cnt += 1
            if cnt >= 3:
                break
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(L))
