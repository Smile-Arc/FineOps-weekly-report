# -*- coding: utf-8 -*-
import io, json, datetime, requests, traceback

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\api_test4.txt"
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
    w(f"accessToken 前缀: {tok[:40]}...")
    w(f"cookies: {list(S.cookies.keys())}")

    url = f"{BASE}/ops/decision/ops/load/schedule/pressure"
    base_h = {"X-Requested-With": "XMLHttpRequest", "Referer": "http://10.0.0.10/ops/decision",
              "Accept": "application/json, text/plain, */*"}

    w("")
    w("=" * 80)
    w("C1) 各种 token 传递方式")
    trials = [
        ("Authorization: Bearer", {"Authorization": "Bearer " + tok}, None),
        ("Authorization: 裸token", {"Authorization": tok}, None),
        ("fine_auth_token 头", {"fine_auth_token": tok}, None),
        ("token 头", {"token": tok}, None),
        ("X-Auth-Token 头", {"X-Auth-Token": tok}, None),
        ("Access-Token 头", {"Access-Token": tok}, None),
        ("cookie fine_auth_token", {}, {"fine_auth_token": tok}),
        ("cookie accessToken", {}, {"accessToken": tok}),
        ("cookie ops_token", {}, {"ops_token": tok}),
        ("Transencryptlevel+token头", {"Transencryptlevel": "1", "token": tok}, None),
    ]
    for name, hh, ck in trials:
        h = dict(base_h); h.update(hh)
        try:
            r = S.get(url, headers=h, cookies=ck, timeout=60)
            txt = r.text[:160].replace("\n", " ")
            w(f"  {name:<28} HTTP {r.status_code} len={len(r.text)}  {txt}")
        except Exception as e:
            w(f"  {name:<28} EXC {type(e).__name__}")

    # ---------- GC 合计（young+full） ----------
    w("")
    w("=" * 80)
    w("E) GC 合计 = young + full，周内 2 分钟窗口统计")
    PROM = BASE + "/ops/prometheus/api/v1"
    START = int(datetime.datetime(2026, 9, 5).timestamp())
    END = int(datetime.datetime(2026, 9, 11, 23, 59, 59).timestamp())
    DUR = END - START

    def q(expr, t=END):
        r = S.get(PROM + "/query", params={"query": expr, "time": t}, timeout=250).json()
        if r.get("status") != "success":
            return "ERR " + str(r.get("error"))[:90]
        res = r["data"]["result"]
        return round(float(res[0]["value"][1]), 3) if res else None

    for env, app in (("BI", "FineBI XC正式环境"), ("FR", "FineReport XC正式环境")):
        base = f'sum by(instance,target_belong_app)(jvm_gc_collection_seconds_sum{{target_belong_app="{app}"}})'
        inner = f'increase({base}[2m])'
        w(f"  -- {env} --")
        for name, tpl in [
            ("p90",  f'max(quantile_over_time(0.90,({inner})[{DUR}s:2m]))'),
            ("p95",  f'max(quantile_over_time(0.95,({inner})[{DUR}s:2m]))'),
            ("p99",  f'max(quantile_over_time(0.99,({inner})[{DUR}s:2m]))'),
            ("max",  f'max(max_over_time(({inner})[{DUR}s:2m]))'),
            ("avg",  f'avg(avg_over_time(({inner})[{DUR}s:2m]))'),
        ]:
            w(f"     {name:<6}{q(tpl)}")

except Exception:
    w("FATAL:\n" + traceback.format_exc())
