# -*- coding: utf-8 -*-
"""按"已知仪表板值+时刻"反查对应的 Prometheus 指标
参考值：
  调度压力 @ 2026-09-13 17:30 = 56 (%)
  并发用户峰值 @ 2026-09-13 18:12 = 8
"""
import datetime
import requests

BASE = "http://10.0.0.10/ops/prometheus/api/v1"
S = requests.Session()
S.trust_env = False
S.post("http://10.0.0.10/ops/decision/login",
       json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)


def dump(t, match, lo, hi):
    r = S.get(BASE + "/query", params={"query": f'{{__name__=~".+",{match}}}', "time": t}, timeout=280).json()
    if r.get("status") != "success":
        print("ERR", r.get("error")); return
    res = r["data"]["result"]
    hits = []
    for s in res:
        try:
            v = float(s["value"][1])
        except Exception:
            continue
        if v == v and lo <= v <= hi:  # 非 NaN
            m = dict(s["metric"])
            nm = m.pop("__name__", "?")
            for k in ("ClusterID", "ClusterNodeID", "ClusterNodeName", "ServletURL", "IP", "Port"):
                m.pop(k, None)
            hits.append((nm, round(v, 3), m))
    # 只保留精确命中（相对误差<2%）
    print(f"\n===== {match} 值在 [{lo},{hi}] 的序列：{len(hits)} 条 =====")
    seen = set()
    for nm, v, m in hits:
        key = nm
        if key in seen:
            continue
        seen.add(key)
        print(f"   {nm:<42}{v:>10}   {m}")
        if len(seen) > 60:
            print("   ...(截断)"); break


T1730 = int(datetime.datetime(2026, 9, 13, 17, 30, 0).timestamp())
T1812 = int(datetime.datetime(2026, 9, 13, 18, 12, 0).timestamp())

print("########## 调度压力 @17:30 期望 56 ##########")
dump(T1730, 'target_belong_app="FineBI XC正式环境"', 54, 58)

print("\n\n########## 并发用户峰值 @18:12 期望 8 ##########")
dump(T1812, 'target_belong_app="FineBI XC正式环境"', 7.8, 8.2)
