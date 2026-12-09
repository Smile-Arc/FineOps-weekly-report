# -*- coding: utf-8 -*-
"""技能辅助脚本 ROOT → cwd"""
import io, os
SK = r"C:\Users\Smile_Arc\.workbuddy\skills\fineops-template-lineage"
for fn in ("fr_datasets.py", "dataset_audit.py"):
    p = os.path.join(SK, "scripts", fn)
    s = io.open(p, encoding="utf-8").read()
    old = 'ROOT = r"C:\\Users\\Smile_Arc\\WorkBuddy\\2026-09-13-16-39-01"'
    if old in s:
        s = s.replace(old, 'ROOT = os.getcwd()')
        io.open(p, "w", encoding="utf-8").write(s)
        print(fn, "ROOT 已改为 cwd")
    else:
        print(fn, "模式未匹配（跳过）")
