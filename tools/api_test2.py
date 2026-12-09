# -*- coding: utf-8 -*-
import io, json, datetime, requests, traceback

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\api_test2.txt"
buf = []
def w(*a):
    buf.append(" ".join(str(x) for x in a))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf))

try:
    BASE = "http://10.0.0.10"
    S = requests.Session(); S.trust_env = False
    S.post(BASE + "/ops/decision/login",
           json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)

    START = int(datetime.datetime(2026, 9, 5).timestamp() * 1000)
    END = int(datetime.datetime(2026, 9, 11, 23, 59, 59).timestamp() * 1000)

    def svc(gid, table, st, en, step=1):
        r = S.post(f"{BASE}/skywalking_oap/query/metrics/service?groupId={gid}",
                   json={"startTime": st, "endTime": en, "groupId": gid,
                         "workType": "", "step": step, "metricTable": table}, timeout=120)
        if r.status_code != 200:
            return f"HTTP {r.status_code} {r.text[:200]}"
        try:
            j = r.json()
        except Exception:
            return "NOTJSON " + r.text[:200]
        return j.get("data")

    w("=" * 80)
    w("A) service_user_count （并发用户峰值，周窗口 9.5-9.11）")
    for gid, name in (("fanruan260524180643", "BI"), ("fanruan260524174632", "FR")):
        d = svc(gid, "service_user_count", START, END, step=30)
        if isinstance(d, str):
            w(f"  [{name}] {d}"); continue
        vals = [(x["date"], x["value"]) for x in d if x.get("value") is not None]
        if not vals:
            w(f"  [{name}] 无数据"); continue
        mx = max(v for _, v in vals)
        w(f"  [{name}] 点数={len(vals)}  峰值={mx}  峰值时刻={[t for t,v in vals if v==mx][:3]}")
        w(f"      末5点: {vals[-5:]}")

    w("")
    w("=" * 80)
    w("B) outside_service_cpm （并发请求峰值，周窗口）")
    for gid, name in (("fanruan260524180643", "BI"), ("fanruan260524174632", "FR")):
        d = svc(gid, "outside_service_cpm", START, END, step=30)
        if isinstance(d, str):
            w(f"  [{name}] {d}"); continue
        vals = [(x["date"], x["value"]) for x in d if x.get("value") is not None]
        w(f"  [{name}] 点数={len(vals)}  峰值={max(v for _,v in vals) if vals else None}")

    w("")
    w("=" * 80)
    w("C) 调度压力 —— 原始响应诊断")
    for url in (f"{BASE}/ops/decision/ops/load/schedule/pressure",
                f"{BASE}/ops/decision/ops/load/schedule/pressure/detail"):
        r = S.get(url, timeout=90)
        w(f"  GET {url}")
        w(f"    HTTP {r.status_code} ct={r.headers.get('Content-Type')} len={len(r.text)}")
        w(f"    BODY: {r.text[:700]}")

except Exception:
    w("FATAL:\n" + traceback.format_exc())
