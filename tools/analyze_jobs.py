# -*- coding: utf-8 -*-
"""按 job 分组展示 instance，帮助定位 7 台服务器"""
import re, sys, collections

# 仅分析已导出的本地指标快照，禁止在脚本中保存访问凭据。
if len(sys.argv) != 2:
    raise SystemExit(f"用法：python {sys.argv[0]} <本地指标快照.txt>")
with open(sys.argv[1], encoding="utf-8-sig") as snapshot:
    raw = snapshot.read()

job_inst = collections.defaultdict(collections.Counter)
job_app = collections.defaultdict(collections.Counter)

for line in raw.splitlines():
    if not line or line.startswith('#'):
        continue
    m = re.match(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)\{(.*)\}\s+(\S+)\s+(\d+)$', line)
    if not m:
        continue
    name, labels = m.group(1), m.group(2)
    d = dict(re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', labels))
    job = d.get('job','?')
    job_inst[job][d.get('instance','?')] += 1
    job_app[job][d.get('target_belong_app', d.get('type', d.get('name','?')))] += 1

print("========== 每个 job 的 instance ==========")
for job in sorted(job_inst):
    insts = job_inst[job]
    print(f"\n[{job}]  ({len(insts)} instances)")
    for i, c in sorted(insts.items()):
        print(f"    {i}  ({c})")

print("\n\n========== 每个 job 的 target_belong_app / type ==========")
for job in sorted(job_app):
    print(f"\n[{job}]")
    for i, c in sorted(job_app[job].items()):
        print(f"    {i}  ({c})")
