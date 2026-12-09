# -*- coding: utf-8 -*-
"""在 bundle 里找 recordIds 的真实用法（定位删除 op 的 payload 键）"""
import io, os, re

CACHE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\js_cache"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\del_keys.txt"
L = []
for fn in sorted(os.listdir(CACHE)):
    if not fn.endswith(".js"):
        continue
    txt = io.open(os.path.join(CACHE, fn), "rb").read().decode("utf-8", errors="ignore")
    n = 0
    for m in re.finditer(r'recordIds', txt):
        seg = txt[max(0, m.start() - 320):m.start() + 320].replace("\n", " ")
        if re.search(r'delete|Delete|remove|Remove', seg):
            L.append(f"\n### [{fn}] @{m.start()}\n{seg}")
            n += 1
            if n >= 6:
                break
    # 找 op 构造：command 里带 DeleteRecord 的对象字面量
    n2 = 0
    for m in re.finditer(r'command:\s*"?DeleteRecord', txt):
        seg = txt[max(0, m.start() - 260):m.start() + 460].replace("\n", " ")
        L.append(f"\n=== [{fn}] 构造处 @{m.start()}\n{seg}")
        n2 += 1
        if n2 >= 4:
            break
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(L))
