# -*- coding: utf-8 -*-
"""计算各节点各挂载点使用率 = 1 - avail/size"""
import re, sys, collections

# 仅分析已导出的本地指标快照，禁止在脚本中保存访问凭据。
if len(sys.argv) != 2:
    raise SystemExit(f"用法：python {sys.argv[0]} <本地指标快照.txt>")
with open(sys.argv[1], encoding="utf-8-sig") as snapshot:
    raw = snapshot.read()

avail, size, dev = {}, {}, {}
for line in raw.splitlines():
    if not line or line.startswith('#'):
        continue
    m = re.match(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)\{(.*)\}\s+(\S+)\s+(\d+)$', line)
    if not m:
        continue
    name = m.group(1)
    if name not in ('node_filesystem_avail_bytes', 'node_filesystem_size_bytes'):
        continue
    d = dict(re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', m.group(2)))
    key = (d.get('instance'), d.get('job'), d.get('mountpoint'), d.get('device'))
    v = float(m.group(3))
    (avail if name.endswith('avail_bytes') else size)[key] = v

rows = []
for k in size:
    if k in avail and size[k] > 0:
        used = (1 - avail[k]/size[k]) * 100
        rows.append((k[0], k[1], k[2], k[3], size[k], used))

print(f"{'instance':<17}{'mountpoint':<45}{'device':<30}{'size(GB)':>10}{'used%':>8}")
for inst, job, mp, dv, sz, used in sorted(rows):
    print(f"{inst:<17}{mp:<45}{dv:<30}{sz/1024**3:>10.1f}{used:>8.2f}")
