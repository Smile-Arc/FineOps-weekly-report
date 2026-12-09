# -*- coding: utf-8 -*-
"""验证 Prometheus 范围查询与数据保留"""
import json
import datetime
import requests

BASE = "http://10.0.0.10/ops/prometheus/api/v1"
S = requests.Session()
S.headers.update({"Content-Type": "application/json"})
r = S.post("http://10.0.0.10/ops/decision/login",
           json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)
print("login:", r.status_code, r.json().get("data", {}).get("accessToken", "")[:30])
print("cookies:", list(S.cookies.keys()))


def q(expr, t=None):
    p = {"query": expr}
    if t:
        p["time"] = t
    r = S.get(BASE + "/query", params=p, timeout=60)
    return r.json()


def qr(expr, start, end, step):
    p = {"query": expr, "start": start, "end": end, "step": step}
    r = S.get(BASE + "/query_range", params=p, timeout=120)
    return r.json()


now = int(datetime.datetime.now().timestamp())
print("\nnow =", now, datetime.datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S"))

# 1. query_range 最近 3 小时
st = now - 3 * 3600
res = qr('node_inodeinfo_usePercent', st, now, 300)
print("\n[query_range 3h] status:", res.get("status"), "error:", res.get("error"))
for s in res.get("data", {}).get("result", []):
    print("   ", s["metric"].get("instance"), s["metric"].get("job"), "points:", len(s["values"]), "last:", s["values"][-1] if s["values"] else None)

# 2. 数据保留测试：查询一周前是否有数据
for days in [1, 3, 7, 8, 15, 30]:
    t = now - days * 86400
    r2 = q('node_inodeinfo_usePercent', t)
    n = len(r2.get("data", {}).get("result", []))
    print(f"[{days}天前] 序列数: {n}")

# 3. 子查询 max_over_time 是否支持
res = q('max_over_time((node_inodeinfo_usePercent)[1d:5m])')
print("\n[子查询 max_over_time 1d] status:", res.get("status"), "err:", res.get("error"),
      "n:", len(res.get("data", {}).get("result", [])))

# 4. CPU 使用率表达式
expr = '100 * (1 - avg by(instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])))'
res = q(expr)
print("\n[CPU%] status:", res.get("status"), "err:", res.get("error"))
for s in res.get("data", {}).get("result", []):
    print("   ", s["metric"].get("instance"), s["value"])

# 5. 内存使用率表达式
expr2 = '100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)'
res = q(expr2)
print("\n[Mem%] status:", res.get("status"))
for s in res.get("data", {}).get("result", []):
    print("   ", s["metric"].get("instance"), s["metric"].get("job"), s["value"])

# 6. 时间范围查询能力
print("\n[buildinfo]", S.get(BASE + "/status/buildinfo", timeout=20).json())
print("[retention]", S.get(BASE + "/status/flags", timeout=20).json())
