# -*- coding: utf-8 -*-
"""扫描 9 月各候选指标的峰值，寻找与仪表板「并发用户峰值」吻合的指标
仪表板参考：节点 .10=24, .138=21, .183=21；集群曲线峰值 ≈34
"""
import datetime
import requests

BASE = "http://10.0.0.10/ops/prometheus/api/v1"
S = requests.Session()
S.post("http://10.0.0.10/ops/decision/login",
       json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)

START = int(datetime.datetime(2026, 9, 1).timestamp())
END = int(datetime.datetime(2026, 9, 13, 17, 10).timestamp())
DUR = END - START
BI = "fanruan260524180643"

CAND = [
    "dec_user_count", "dec_session_live_count", "dec_session_new_count", "dec_session_close_count",
    "connection_running_count", "connection_max_count", "connection_waiting_count",
    "connection_idle_count", "connection_wait_time",
    "base_selector_running_count", "base_selector_max_count", "base_selector_waiting_node_count",
    "etl_selector_running_count", "etl_selector_max_count", "etl_selector_waiting_node_count",
    "relation_selector_running_count", "relation_selector_max_count",
    "running_task_count", "queuing_task_count", "done_task_count",
    "delegate_thread_pool_count", "restrict_waiting_count",
    "running_dag_count", "running_dag_schedule_count",
    "direct_not_limit_timeout_running", "direct_not_limit_timeout_new", "direct_tier_executor_running",
    "request_exec", "schedule_export",
    "big_query_task_count", "big_etl_task_count", "chart_group_data_pool",
    "excel_init_cell", "exec_init_cell", "polars_transaction_count",
    "platform_authority", "memory_tracking_total",
]


def sep_peak(metric):
    q = f'max by(instance,type) (max_over_time(({metric}{{job=~"{BI}_app_.*"}})[{DUR}s:5m]))'
    try:
        r = S.get(BASE + "/query", params={"query": q, "time": END}, timeout=180).json()
    except Exception as e:
        return f"EXC {e}"
    if r.get("status") != "success":
        return f"ERR {r.get('error')}"
    return {(s["metric"].get("instance"), s["metric"].get("type", "-")): float(s["value"][1]) for s in r["data"]["result"]}


print(f"{'指标':<32}{'.10':>9}{'.138':>9}{'.183':>9}   匹配?")
print(f"{'仪表板 并发用户峰值':<32}{24:>9}{21:>9}{21:>9}")
for m in CAND:
    d = sep_peak(m)
    if isinstance(d, str):
        print(f"{m:<32} {d}")
        continue
    # 合并同 instance 不同 type
    per = {}
    for (inst, typ), v in d.items():
        if inst is None:
            continue
        ip = inst.split(":")[0]
        per.setdefault(ip, []).append((typ, v))
    line = f"{m:<32}"
    for ip in ("10.136.13.10", "10.136.13.138", "10.136.13.183"):
        items = per.get(ip, [])
        if not items:
            line += f"{'-':>9}"
        elif len(items) == 1:
            line += f"{items[0][1]:>9.1f}"
        else:
            best = max(items, key=lambda x: x[1])
            line += f"{best[1]:>7.0f}/{best[0][:6]}"
    print(line)
