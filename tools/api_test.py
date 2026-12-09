# -*- coding: utf-8 -*-
import json, io, datetime, requests, traceback

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\api_test.txt"
buf = []
def w(*a):
    buf.append(" ".join(str(x) for x in a))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf))

try:
    BASE = "http://10.0.0.10"
    S = requests.Session(); S.trust_env = False
    r0 = S.post(BASE + "/ops/decision/login",
                json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)
    w(f"login HTTP {r0.status_code} cookies={list(S.cookies.keys())}")

    START = int(datetime.datetime(2026, 9, 5).timestamp() * 1000)
    END = int(datetime.datetime(2026, 9, 11, 23, 59, 59).timestamp() * 1000)

    w("=" * 80)
    w("1) POST /skywalking_oap/query/metrics/instance  (周窗口)")
    for gid in ("fanruan260524180643", "fanruan260524174632"):
        try:
            r = S.post(f"{BASE}/skywalking_oap/query/metrics/instance?groupId={gid}",
                       json={"startTime": START, "endTime": END, "groupId": gid, "workType": ""},
                       timeout=90)
            w(f"  [{gid}] HTTP {r.status_code}: {r.text[:800]}")
        except Exception as e:
            w(f"  [{gid}] EXC {type(e).__name__}: {e}")

    w("")
    w("=" * 80)
    w("2) GET /ops/decision/ops/load/schedule/pressure")
    try:
        r = S.get(f"{BASE}/ops/decision/ops/load/schedule/pressure", timeout=90)
        j = r.json(); vals = j["data"]["values"]
        ts = [v["value"][0] for v in vals]; sc = [v["value"][1] for v in vals]
        w(f"  HTTP {r.status_code} 点数={len(vals)}")
        w(f"  范围 {datetime.datetime.fromtimestamp(ts[0]/1000)} ~ {datetime.datetime.fromtimestamp(ts[-1]/1000)}")
        w(f"  max={max(sc)} avg={round(sum(sc)/len(sc),1)} 末值={sc[-1]}")
        w(f"  原始首200字: {r.text[:200]}")
    except Exception as e:
        w(f"  EXC {type(e).__name__}: {e}")

    w("")
    w("=" * 80)
    w("3) 带时间参数的调度压力")
    for qs in ("start=%d&end=%d" % (START, END),
               "startTime=%d&endTime=%d" % (START, END)):
        try:
            r = S.get(f"{BASE}/ops/decision/ops/load/schedule/pressure?{qs}", timeout=90)
            j = r.json(); vals = j["data"]["values"]
            ts = [v["value"][0] for v in vals]
            w(f"  [{qs[:44]}] HTTP {r.status_code} 点数={len(vals)} "
              f"范围 {datetime.datetime.fromtimestamp(ts[0]/1000)} ~ {datetime.datetime.fromtimestamp(ts[-1]/1000)}")
        except Exception as e:
            w(f"  [{qs[:44]}] EXC {type(e).__name__}: {e}")

    w("")
    w("=" * 80)
    w("4) GET /ops/decision/ops/load/schedule/pressure/detail 维度名")
    try:
        r = S.get(f"{BASE}/ops/decision/ops/load/schedule/pressure/detail", timeout=90)
        j = r.json()
        for s in j["data"]["values"]:
            d = s["data"]; ts = [p[0] for p in d]
            w(f"  key={s['key']:<42} 点数={len(d)} "
              f"{datetime.datetime.fromtimestamp(ts[0]/1000)}~{datetime.datetime.fromtimestamp(ts[-1]/1000)} max={max(p[1] for p in d)}")
    except Exception as e:
        w(f"  EXC {type(e).__name__}: {e}")

except Exception:
    w("FATAL:\n" + traceback.format_exc())
