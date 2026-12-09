# -*- coding: utf-8 -*-
"""抓取 pushgateway /metrics，统计指标名与常见标签，判断可用性"""
import re
import subprocess
import collections

URL = "http://10.0.0.10/ops/pushgateway/metrics"

raw = subprocess.run(
    ["curl", "-s", "-u", "ops_sign_key:3cacf1dd89faa5e2", "--max-time", "60", URL],
    capture_output=True, text=True, encoding="utf-8", errors="replace"
).stdout

print("total bytes:", len(raw))

metric_names = collections.Counter()
label_keys = collections.Counter()
label_vals = collections.defaultdict(collections.Counter)

for line in raw.splitlines():
    if not line or line.startswith('#'):
        continue
    m = re.match(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)\{(.*)\}\s+(\S+)\s+(\d+)$', line)
    if not m:
        m2 = re.match(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)\s+(\S+)\s+(\d+)$', line)
        if m2:
            metric_names[m2.group(1)] += 1
        continue
    name, labels, val, ts = m.groups()
    metric_names[name] += 1
    for kv in re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', labels):
        label_keys[kv[0]] += 1
        label_vals[kv[0]][kv[1]] += 1

print("\n===== 指标名数量统计 (共 %d 个不同指标名, 系列总数 %d) =====" % (len(metric_names), sum(metric_names.values())))
for k, v in sorted(metric_names.items()):
    print(f"  {k}: {v}")

print("\n===== 标签键统计 =====")
for k, v in label_keys.most_common():
    print(f"  {k}: {v}")

print("\n===== target_belong_app 取值 =====")
for k, v in label_vals.get('target_belong_app', {}).most_common():
    print(f"  {k}: {v}")

print("\n===== job 取值 =====")
for k, v in label_vals.get('job', {}).most_common():
    print(f"  {k}: {v}")

print("\n===== instance 取值 (前60) =====")
for k, v in label_vals.get('instance', {}).most_common(60):
    print(f"  {k}: {v}")
