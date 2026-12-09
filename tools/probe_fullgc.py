# -*- coding: utf-8 -*-
"""FullGC 2分钟时长口径验证"""
import datetime
import requests

BASE = "http://10.0.0.10/ops/prometheus/api/v1"
S = requests.Session()
S.post("http://10.0.0.10/ops/decision/login",
       json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)
START = int(datetime.datetime(2026, 9, 5).timestamp())
END = int(datetime.datetime(2026, 9, 11, 23, 59, 59).timestamp())
DUR = END - START
APP = {"BI": "FineBI XC正式环境", "FR": "FineReport XC正式环境"}


def run(expr, step):
    q = f'max ((max_over_time(({expr})[{DUR}s:{step}])))'
    r = S.get(BASE + "/query", params={"query": q, "time": END}, timeout=180).json()
    if r.get("status") != "success":
        return f"ERR {r.get('error')}"
    res = r["data"]["result"]
    return round(float(res[0]["value"][1]), 3) if res else None


print("样板: BI=4.05s  FR=2.99s\n")
for name, tpl in [
    ("full_gc increase[2m]", 'increase(jvm_full_gc_collection_seconds_sum{a}[2m])'),
    ("full_gc increase[1m]", 'increase(jvm_full_gc_collection_seconds_sum{a}[1m])'),
    ("full_gc rate[2m]*120", 'rate(jvm_full_gc_collection_seconds_sum{a}[2m])*120'),
    ("all_gc increase[2m]", 'increase(jvm_gc_collection_seconds_sum{a}[2m])'),
    ("all_gc rate[2m]*120", 'rate(jvm_gc_collection_seconds_sum{a}[2m])*120'),
]:
    line = f"{name:<24}"
    for env in ("BI", "FR"):
        expr = tpl.format(a=f'{{target_belong_app="{APP[env]}"}}')
        for step in ("5m", "2m", "1m"):
            line += f"  {env}/{step}={run(expr, step)}"
    print(line)
