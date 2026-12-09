# -*- coding: utf-8 -*-
"""核实：并发用户峰值 / HTTP线程数 对应的指标"""
import datetime
import requests

BASE = "http://10.0.0.10/ops/prometheus/api/v1"
S = requests.Session()
S.post("http://10.0.0.10/ops/decision/login",
       json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)
BI = "FineBI XC正式环境"
FR = "FineReport XC正式环境"


def q(expr, t=None, timeout=180):
    p = {"query": expr}
    if t is not None:
        p["time"] = t
    r = S.get(BASE + "/query", params=p, timeout=timeout).json()
    if r.get("status") != "success":
        return f"ERR {r.get('error')}"
    return r["data"]["result"]


def show(title, expr, t=None, limit=15):
    print(f"\n### {title}\n   {expr}")
    r = q(expr, t)
    if isinstance(r, str):
        print("   ", r); return
    for s in r[:limit]:
        m = {k: v for k, v in s["metric"].items() if k in ("instance", "target_belong_app", "name", "type", "job", "monitor_name", "pod", "container")}
        print("   ", m, "=", s["value"][1])


# ---- 1. 列出与 用户/会话/并发 相关的指标名 ----
names = S.get(BASE + "/label/__name__/values", timeout=60).json()["data"]
for kw in ("user", "session", "concur", "online", "qpm", "apdex", "sky", "thread"):
    hits = [n for n in names if kw in n.lower()]
    print(f"\n== 含 '{kw}' ({len(hits)}) ==")
    for h in hits:
        print("   ", h)

# ---- 2. 仪表板截图时点：2026-09-13 17:06:30 的 HTTP 线程数 ----
T = int(datetime.datetime(2026, 9, 13, 17, 6, 30).timestamp())
print(f"\n\n@@@@@ 截图时点 {datetime.datetime.fromtimestamp(T)} @@@@@")
for e in ['threadPool_tomcat_current', 'threadPool_tomcat_max_threads',
          'threadPool_tomcat_current_https', 'threadPool_tomcat_max_threads_https',
          'dec_user_count', 'dec_session_live_count']:
    show(e, f'{e}{{target_belong_app="{BI}"}}', T)

# ---- 3. 9月峰值（对应截图左图：9月并发用户峰值） ----
SEP_START = int(datetime.datetime(2026, 9, 1).timestamp())
SEP_END = int(datetime.datetime(2026, 9, 13, 17, 10).timestamp())
DUR = SEP_END - SEP_START
print(f"\n\n@@@@@ 9月(9.1~9.13) 峰值 @@@@@")
for e in ['dec_user_count', 'dec_session_live_count', 'dec_session_new_count']:
    show(f"{e} 9月峰值", f'max by(instance) (max_over_time(({e}{{target_belong_app="{BI}"}})[{DUR}s:5m]))')
