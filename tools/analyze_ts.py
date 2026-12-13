# -*- coding: utf-8 -*-
"""分析 pushgateway 快照的时间戳，判断是瞬时还是聚合"""
import re, sys, collections, datetime

# 仅分析已导出的本地指标快照，禁止在脚本中保存访问凭据。
if len(sys.argv) != 2:
    raise SystemExit(f"用法：python {sys.argv[0]} <本地指标快照.txt>")
with open(sys.argv[1], encoding="utf-8-sig") as snapshot:
    raw = snapshot.read()

ts_list = []
series_times = collections.defaultdict(set)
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
    series_times[m.group(1), tuple(sorted(d.items()))].add(ts)
    job_ts[d.get('job','?')].append(ts)

def fmt(ms):
    return datetime.datetime.fromtimestamp(ms/1000).strftime('%Y-%m-%d %H:%M:%S')

print(f"样本数: {len(ts_list)}")
if not ts_list:
    raise SystemExit("快照中没有带毫秒时间戳的有效样本。")
print(f"最早推送: {fmt(min(ts_list))}")
print(f"最晚推送: {fmt(max(ts_list))}")
print(f"跨度(秒): {(max(ts_list)-min(ts_list))/1000:.1f}")
print(f"当前时间: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

print("\n===== 各 job 的推送时间范围 =====")
for job in sorted(job_ts):
    t = job_ts[job]
    print(f"  {job}: {fmt(min(t))} ~ {fmt(max(t))}  ({len(set(t))} 个不同时间戳, {len(t)} 系列)")

multiple = sum(len(times) > 1 for times in series_times.values())
print(f"共 {len(series_times)} 个时间序列，其中 {multiple} 个包含多个时间点。")
