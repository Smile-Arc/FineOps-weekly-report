# -*- coding: utf-8 -*-
"""提取周报所需关键指标的当前快照值"""
import re, subprocess, collections

URL = "http://10.0.0.10/ops/pushgateway/metrics"
raw = subprocess.run(["curl","-s","-u","ops_sign_key:3cacf1dd89faa5e2","--max-time","90",URL],
                     capture_output=True, text=True, encoding="utf-8", errors="replace").stdout

series = []  # (name, labels dict, value)
for line in raw.splitlines():
    if not line or line.startswith('#'):
        continue
    m = re.match(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)\{(.*)\}\s+(\S+)\s+(\d+)$', line)
    if not m:
        continue
    d = dict(re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', m.group(2)))
    series.append((m.group(1), d, float(m.group(3))))

def show(name, label_filter=None, limit=20):
    print(f"\n### {name}")
    n = 0
    for mn, d, v in series:
        if mn != name:
            continue
        if label_filter and not all(d.get(k) == val for k, val in label_filter.items()):
            continue
        key = {k: d[k] for k in ('instance','target_belong_app','mountpoint','device','name','type','job') if k in d}
        print(f"   {v}   {key}")
        n += 1
        if n >= limit:
            print("   ...")
            break
    if n == 0:
        print("   (无)")

print("=========== 服务器相关 ===========")
show('node_inodeinfo_usePercent', limit=15)
show('node_filesystem_avail_bytes', limit=30)
print("\n--- node_filesystem_size_bytes 出现的 mountpoint ---")
mps = collections.Counter()
for mn, d, v in series:
    if mn == 'node_filesystem_size_bytes':
        mps[(d.get('instance'), d.get('mountpoint'), d.get('fstype'))] += 1
for k in sorted(mps):
    print("   ", k)

print("\n=========== 应用相关 ===========")
for m in ['process_memory_use_percent','process_open_fds','process_max_fds','dec_load_score',
          'dec_user_count','dec_session_live_count','jvm_code_cache_current','jvm_code_cache_size',
          'jvm_metaspace_current','jvm_metaspace_size','finedb_connection_max','finedb_connection_used',
          'decision_finedb_connection_used','core_finedb_connection_used','plugin_finedb_connection_used',
          'total_finedb_connection_used','threadPool_tomcat_current','threadPool_tomcat_max_threads',
          'threadPool_tomcat_current_https','threadPool_tomcat_max_threads_https',
          'jvm_full_gc_collection_seconds_count','jvm_full_gc_collection_seconds_sum',
          'disk_use_project','disk_space_project','disk_use_root','disk_space_root','disk_use_logs','disk_space_logs']:
    show(m, limit=12)

print("\n=========== Redis 相关 ===========")
for m in ['redis_connection_used','redis_connection_max','redis_memory_used_bytes','redis_config_maxmemory','redis_connected_clients']:
    show(m, limit=8)
