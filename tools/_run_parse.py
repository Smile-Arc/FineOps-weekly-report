# -*- coding: utf-8 -*-
import io, os, subprocess, sys
ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
PY = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\versions\3.13.12\python.exe"
names = ["融合分渠道销售漏斗_经销商", "东风奕派融合分渠道销售漏斗_区域"]
for n in names:
    z = os.path.join(ROOT, "output", "bi_exports", n + ".zip")
    subprocess.run([PY, os.path.join(ROOT, "tools", "bi_resource_parse.py"), z],
                   capture_output=True)
for n in names:
    p = os.path.join(ROOT, "output", "BI资源解析_%s.txt" % n)
    s = io.open(p, encoding="utf-8").read()
    print("=" * 90)
    print("◆", n)
    i = s.find("一、BI 数据表"); j = s.find("二、字段清单")
    print(s[i:j])
    k = s.find("三、仪表板与组件")
    print(s[k:k + 420])
