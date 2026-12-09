# -*- coding: utf-8 -*-
"""按 job 分组展示 instance，帮助定位 7 台服务器"""
import re, subprocess, collections

URL = "http://10.0.0.10/ops/pushgateway/metrics"
raw = subprocess.run(["curl","-s","-u","ops_sign_key:3cacf1dd89faa5e2","--max-time","90",URL],
                     capture_output=True, text=True, encoding="utf-8", errors="replace").stdout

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
