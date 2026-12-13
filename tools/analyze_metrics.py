# -*- coding: utf-8 -*-
"""离线读取指标快照，统计指标名与常见标签，判断可用性"""
import re
import sys
import collections

# 仅分析已导出的本地指标快照，禁止在脚本中保存访问凭据。
if len(sys.argv) != 2:
    raise SystemExit(f"用法：python {sys.argv[0]} <本地指标快照.txt>")
with open(sys.argv[1], encoding="utf-8-sig") as snapshot:
    raw = snapshot.read()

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
for k, v in label_vals['target_belong_app'].most_common():
    print(f"  {k}: {v}")

print("\n===== job 取值 =====")
for k, v in label_vals['job'].most_common():
    print(f"  {k}: {v}")

print("\n===== instance 取值 (前60) =====")
for k, v in label_vals['instance'].most_common(60):
    print(f"  {k}: {v}")
