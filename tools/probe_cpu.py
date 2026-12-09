# -*- coding: utf-8 -*-
"""CPU 口径变体对比：找与样板最接近的算法"""
import datetime
import requests

BASE = "http://10.0.0.10/ops/prometheus/api/v1"
S = requests.Session()
S.post("http://10.0.0.10/ops/decision/login",
       json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)

START = int(datetime.datetime(2026, 9, 5).timestamp())
END = int(datetime.datetime(2026, 9, 11, 23, 59, 59).timestamp())
DUR = END - START

SAMPLE_CPU = {"10.136.13.183": 13, "10.136.13.138": 18.7, "10.136.13.10": 13,
              "10.136.13.160": 10.1, "10.136.13.21": 11.2, "10.136.13.184": 7.8,
              "10.136.13.80": 11.1}


def run(expr, fn="max_over_time", step="5m"):
    q = f'max by(instance) ({fn}(({expr})[{DUR}s:{step}]))'
    r = S.get(BASE + "/query", params={"query": q, "time": END}, timeout=180).json()
    if r.get("status") != "success":
        return {"ERR": r.get("error")}
    return {s["metric"]["instance"]: float(s["value"][1]) for s in r["data"]["result"]}


variants = {
    "峰值 5m-idle": ('100*(1-avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[5m])))', "max_over_time"),
    "峰值 15m-idle": ('100*(1-avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[15m])))', "max_over_time"),
    "峰值 30m-idle": ('100*(1-avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[30m])))', "max_over_time"),
    "均值 5m-idle": ('100*(1-avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[5m])))', "avg_over_time"),
    "均值 1h-idle": ('100*(1-avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[1h])))', "avg_over_time"),
    "峰值 含iowait5m": ('100*(1-avg by(instance)(rate(node_cpu_seconds_total{mode=~"idle|iowait"}[5m])))', "max_over_time"),
    "均值 含iowait5m": ('100*(1-avg by(instance)(rate(node_cpu_seconds_total{mode=~"idle|iowait"}[5m])))', "avg_over_time"),
}

ips = list(SAMPLE_CPU)
print(f"{'算法':<18}" + "".join(f"{ip[-3:]:>8}" for ip in ips) + "   偏差和")
print(f"{'样板值':<18}" + "".join(f"{SAMPLE_CPU[ip]:>8}" for ip in ips))
for name, (expr, fn) in variants.items():
    res = run(expr, fn)
    if "ERR" in res:
        print(f"{name:<18} ERR {res['ERR']}")
        continue
    row = "".join(f"{res.get(ip, float('nan')):>8.1f}" for ip in ips)
    diff = sum(abs(res.get(ip, 0) - SAMPLE_CPU[ip]) for ip in ips)
    print(f"{name:<18}{row}   {diff:>6.1f}")
