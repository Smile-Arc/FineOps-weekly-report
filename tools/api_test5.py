# -*- coding: utf-8 -*-
import io, json, datetime, requests, traceback

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\api_test5.txt"
buf = []
def w(*a):
    buf.append(" ".join(str(x) for x in a))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf))

try:
    BASE = "http://10.0.0.10"
    S = requests.Session(); S.trust_env = False
    r0 = S.post(BASE + "/ops/decision/login",
                json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)
    tok = r0.json()["data"]["accessToken"]
    AUTH = {"Authorization": "Bearer " + tok, "X-Requested-With": "XMLHttpRequest",
            "Referer": "http://10.0.0.10/ops/decision", "Accept": "application/json, text/plain, */*"}

    w("=" * 80)
    w("C2) 调度压力：Bearer token + opsClusterId")
    CID = "3ba7b499-d9a6-4a4a-b2b5-ce5f54f1ea57"
    for qs in (f"?opsClusterId={CID}", f"?clusterId={CID}", f"?opsClusterId={CID}&clusterId={CID}"):
        r = S.get(f"{BASE}/ops/decision/ops/load/schedule/pressure{qs}", headers=AUTH, timeout=90)
        w(f"  [{qs[:50]}] HTTP {r.status_code} len={len(r.text)}  {r.text[:400]}")

    w("")
    w("  --- 也试试 cookie 带 clusterId ---")
    for ck in ({"opsClusterId": CID}, {"clusterId": CID}, {"opsClusterID": CID}):
        r = S.get(f"{BASE}/ops/decision/ops/load/schedule/pressure", headers=AUTH, cookies=ck, timeout=90)
        w(f"  [cookie {list(ck)[0]}] HTTP {r.status_code} len={len(r.text)}  {r.text[:300]}")

    w("")
    w("  --- 成功的话解析分值 ---")
    r = S.get(f"{BASE}/ops/decision/ops/load/schedule/pressure?opsClusterId={CID}", headers=AUTH, timeout=90)
    try:
        j = r.json(); vals = j["data"]["values"]
        ts = [v["value"][0] for v in vals]; sc = [v["value"][1] for v in vals]
        w(f"  点数={len(vals)} 范围 {datetime.datetime.fromtimestamp(ts[0]/1000)} ~ {datetime.datetime.fromtimestamp(ts[-1]/1000)}")
        w(f"  max={max(sc)} avg={round(sum(sc)/len(sc),1)} 末值={sc[-1]}")
    except Exception as e:
        w(f"  解析失败 {e}")

    # ---------- GC 合计 ----------
    w("")
    w("=" * 80)
    w("E) GC 合计（young+full）周内 2 分钟窗口统计 —— 修正语法")
    PROM = BASE + "/ops/prometheus/api/v1"
    START = int(datetime.datetime(2026, 9, 5).timestamp())
    END = int(datetime.datetime(2026, 9, 11, 23, 59, 59).timestamp())
    DUR = END - START

    def q(expr):
        r = S.get(PROM + "/query", params={"query": expr, "time": END}, timeout=250).json()
        if r.get("status") != "success":
            return "ERR " + str(r.get("error"))[:90]
        res = r["data"]["result"]
        return round(float(res[0]["value"][1]), 3) if res else None

    for env, app in (("BI", "FineBI XC正式环境"), ("FR", "FineReport XC正式环境")):
        step_expr = (f'sum by(instance) (increase(jvm_gc_collection_seconds_sum'
                     f'{{target_belong_app="{app}"}}[2m]))')
        w(f"  -- {env} --")
        for name, tpl in [
            ("p90", f'max(quantile_over_time(0.90,({step_expr})[{DUR}s:2m]))'),
            ("p95", f'max(quantile_over_time(0.95,({step_expr})[{DUR}s:2m]))'),
            ("p99", f'max(quantile_over_time(0.99,({step_expr})[{DUR}s:2m]))'),
            ("max", f'max(max_over_time(({step_expr})[{DUR}s:2m]))'),
            ("avg", f'avg(avg_over_time(({step_expr})[{DUR}s:2m]))'),
        ]:
            w(f"     {name:<6}{q(tpl)}")

except Exception:
    w("FATAL:\n" + traceback.format_exc())
