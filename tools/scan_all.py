# -*- coding: utf-8 -*-
"""全量扫描 BI 应用相关指标，找 9 月各节点峰值落在 10~60 区间的指标
（仪表板 并发用户峰值 各节点 24/21/21，集群 34）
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
JOB = "fanruan260524180643_app_schedule_exporter"

# 1. 取所有 series 名
series = S.get(BASE + "/series", params={"match[]": f'{{job="{JOB}"}}'}, timeout=180).json()["data"]
names = sorted({s["__name__"] for s in series})
print(f"该 job 下指标数: {len(names)}\n")

EXCLUDE_PREFIX = ("BI_F",)
EXCLUDE = {"scrape_duration_seconds", "scrape_samples_scraped", "scrape_samples_post_metric_relabeling",
           "scrape_series_added", "up"}

hits = []
for n in names:
    if n.startswith(EXCLUDE_PREFIX) or n in EXCLUDE:
        continue
    q = f'max by(instance) (max_over_time(({n}{{job="{JOB}"}})[{DUR}s:5m]))'
    try:
        r = S.get(BASE + "/query", params={"query": q, "time": END}, timeout=120).json()
    except Exception:
        continue
    if r.get("status") != "success":
        continue
    per = {}
    for s in r["data"]["result"]:
        ip = s["metric"].get("instance", "").split(":")[0]
        per[ip] = float(s["value"][1])
    if len(per) < 3:
        continue
    vals = [per.get(ip) for ip in ("10.136.13.10", "10.136.13.138", "10.136.13.183")]
    if any(v is None for v in vals):
        continue
    if all(10 <= v <= 60 for v in vals):
        hits.append((n, vals))

print("== 三节点峰值均落在 10~60 的指标 ==")
for n, v in sorted(hits, key=lambda x: abs(sum(x[1]) / 3 - 22)):
    print(f"   {n:<40}{v[0]:>8.0f}{v[1]:>8.0f}{v[2]:>8.0f}")
print(f"\n共 {len(hits)} 个候选（仪表板目标 24/21/21）")
