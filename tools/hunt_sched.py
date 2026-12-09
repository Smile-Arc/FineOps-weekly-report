# -*- coding: utf-8 -*-
"""列出全部指标名，搜索调度/压力相关；并计算 9.5-9.11 周峰值做验证"""
import json, datetime, re
import requests

BASE = "http://10.0.0.10/ops/prometheus/api/v1"
S = requests.Session()
S.post("http://10.0.0.10/ops/decision/login",
       json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)

names = S.get(BASE + "/label/__name__/values", timeout=60).json()["data"]
print("指标总数:", len(names))
KW = ['sched', 'pressure', 'load', 'selector', 'queue', 'task', 'thread', 'pool', 'overload', 'stress', 'busy']
for kw in KW:
    hits = [n for n in names if kw in n.lower()]
    if hits:
        print(f"\n--- 含 '{kw}' ({len(hits)}) ---")
        for h in hits:
            print("   ", h)
