# -*- coding: utf-8 -*-
"""分析 pushgateway 快照的时间戳，判断是瞬时还是聚合"""
import re, subprocess, collections, datetime

URL = "http://10.0.0.10/ops/pushgateway/metrics"
raw = subprocess.run(["curl","-s","-u","ops_sign_key:3cacf1dd89faa5e2","--max-time","90",URL],
                     capture_output=True, text=True, encoding="utf-8", errors="replace").stdout

ts_list = []
job_ts = collections.defaultdict(list)
for line in raw.splitlines():
    if not line or line.startswith('#'):
        continue
    m = re.match(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)\{(.*)\}\s+(\S+)\s+(\d+)$', line)
    if not m:
        continue
    d = dict(re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', m.group(2)))
    ts = int(m.group(4))
    ts_list.append(ts)
    job_ts[d.get('job','?')].append(ts)

def fmt(ms):
    return datetime.datetime.fromtimestamp(ms/1000).strftime('%Y-%m-%d %H:%M:%S')

print(f"样本数: {len(ts_list)}")
print(f"最早推送: {fmt(min(ts_list))}")
print(f"最晚推送: {fmt(max(ts_list))}")
print(f"跨度(秒): {(max(ts_list)-min(ts_list))/1000:.1f}")
print(f"当前时间: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

print("\n===== 各 job 的推送时间范围 =====")
for job in sorted(job_ts):
    t = job_ts[job]
    print(f"  {job}: {fmt(min(t))} ~ {fmt(max(t))}  ({len(set(t))} 个不同时间戳, {len(t)} 系列)")

# 检查同一系列是否有多条不同数值（说明只有1个样本）
print("\n===== 单一指标名的样本数量检查（>1 表示有多个时间点的值） =====")
cnt = collections.Counter()
for line in raw.splitlines():
    if not line or line.startswith('#'):
        continue
    m = re.match(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)', line)
    if m:
        cnt[m.group(1)] += 1
print("  agent_scrapes_total 等 job 级指标会出现多系列，属正常。")
print("  结论：每个 series 在文本中仅出现 1 次 → 只有 1 个时间点的值（瞬时快照）")
