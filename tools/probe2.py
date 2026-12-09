# -*- coding: utf-8 -*-
"""验证周峰值口径 + 排查调度压力候选指标"""
import datetime
import requests

BASE = "http://10.0.0.10/ops/prometheus/api/v1"
S = requests.Session()
S.post("http://10.0.0.10/ops/decision/login",
       json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)


def q(expr, t=None, timeout=120):
    p = {"query": expr}
    if t:
        p["time"] = t
    return S.get(BASE + "/query", params=p, timeout=timeout).json()


def val(expr):
    r = q(expr)
    if r.get("status") != "success":
        return f"ERR {r.get('error')}"
    out = []
    for s in r["data"]["result"]:
        m = {k: v for k, v in s["metric"].items() if k in ("instance", "target_belong_app", "name", "type", "pod", "container")}
        out.append((m, s["value"][1]))
    return out


print("########## 调度压力候选指标当前值 ##########")
for e in ['schedule_export', 'running_dag_schedule_count', 'queuing_task_count', 'running_task_count',
          'done_task_count', 'submit_task_tx_queue_size', 'base_selector_running_count',
          'base_selector_max_count', 'base_selector_waiting_node_count', 'etl_selector_running_count',
          'etl_selector_max_count', 'relation_selector_running_count', 'relation_selector_max_count',
          'cpu_sustained_overload', 'dec_load_score']:
    r = val(e)
    print(f"\n-- {e} --")
    if isinstance(r, str):
        print("   ", r)
    else:
        for m, v in r[:12]:
            print("   ", m, "=", v)

print("\n\n########## 9.5-9.11 周峰值抽样验证 ##########")
START = int(datetime.datetime(2026, 9, 5, 0, 0, 0).timestamp())
END = int(datetime.datetime(2026, 9, 11, 23, 59, 59).timestamp())
print("window:", datetime.datetime.fromtimestamp(START), "~", datetime.datetime.fromtimestamp(END))


def peak(expr, rng="7d", step="5m"):
    return val(f'max_over_time(({expr})[{rng}:{step}])')


def avg(expr, rng="7d", step="5m"):
    return val(f'avg_over_time(({expr})[{rng}:{step}])')


print("\n-- CPU峰值% --")
for m, v in peak('100*(1 - avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[5m])))'):
    print("   ", m.get("instance"), round(float(v), 2))
print("\n-- CPU均值% --")
for m, v in avg('100*(1 - avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[5m])))'):
    print("   ", m.get("instance"), round(float(v), 2))
print("\n-- 内存峰值% --")
for m, v in peak('100*(1 - node_memory_MemAvailable_bytes/node_memory_MemTotal_bytes)'):
    print("   ", m.get("instance"), round(float(v), 2))
print("\n-- 数据盘使用率峰值% --")
for m, v in peak('100*(1 - node_filesystem_avail_bytes{fstype="xfs"}/node_filesystem_size_bytes{fstype="xfs"})'):
    print("   ", m.get("instance"), round(float(v), 2))
print("\n-- Inode峰值% --")
for m, v in peak('node_inodeinfo_usePercent'):
    print("   ", m.get("instance"), round(float(v), 2))
print("\n-- dec_user_count 峰值 --")
for m, v in peak('dec_user_count'):
    print("   ", m.get("instance"), m.get("target_belong_app"), v)
