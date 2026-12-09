# -*- coding: utf-8 -*-
import io, json, datetime, requests, traceback

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\api_test6.txt"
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
    BI_ID = "3ba7b499-d9a6-4a4a-b2b5-ce5f54f1ea57"

    w("=" * 80)
    w("F) 调度压力 解析（BI）")
    r = S.get(f"{BASE}/ops/decision/ops/load/schedule/pressure", headers=AUTH,
              cookies={"opsClusterID": BI_ID}, timeout=90)
    j = r.json(); vals = j["data"]["values"]
    ts = [v["value"][0] for v in vals]; sc = [v["value"][1] for v in vals]
    w(f"  HTTP {r.status_code} 点数={len(vals)}")
    w(f"  范围 {datetime.datetime.fromtimestamp(ts[0]/1000)} ~ {datetime.datetime.fromtimestamp(ts[-1]/1000)}")
    w(f"  max={max(sc)}  avg={round(sum(sc)/len(sc),1)}")
    w(f"       (样板 B21=0.62 → 62)")

    w("")
    w("  --- 带时间参数是否改变窗口 ---")
    for qs in (f"?start={int((datetime.datetime.now().timestamp()-7*86400)*1000)}&end={int(datetime.datetime.now().timestamp()*1000)}",
               f"?startTime={int((datetime.datetime.now().timestamp()-7*86400)*1000)}&endTime={int(datetime.datetime.now().timestamp()*1000)}"):
        rr = S.get(f"{BASE}/ops/decision/ops/load/schedule/pressure{qs}", headers=AUTH,
                   cookies={"opsClusterID": BI_ID}, timeout=90)
        try:
            vv = rr.json()["data"]["values"]; t2 = [x["value"][0] for x in vv]
            w(f"  [{qs[:40]}] 点数={len(vv)} {datetime.datetime.fromtimestamp(t2[0]/1000)} ~ {datetime.datetime.fromtimestamp(t2[-1]/1000)}")
        except Exception as e:
            w(f"  [{qs[:40]}] {rr.text[:120]}")

    w("")
    w("=" * 80)
    w("G) 找 FineReport 的项目ID —— 探测列表类接口")
    for p in ["/ops/decision/ops/cluster/list", "/ops/decision/ops/project/list",
              "/ops/decision/ops/config/cluster/list", "/ops/decision/ops/config/clusters",
              "/ops/decision/ops/project/all", "/ops/decision/ops/config/project/list"]:
        try:
            rr = S.get(BASE + p, headers=AUTH, timeout=30)
            w(f"  {p:<46} HTTP {rr.status_code} len={len(rr.text)} {rr.text[:220]}")
        except Exception as e:
            w(f"  {p:<46} EXC {type(e).__name__}")

    w("")
    w("  --- /ops/decision/ops/config/current/cluster 尝试不同 cookie ---")
    for ck in ({}, {"opsClusterID": BI_ID}, {"opsClusterId": BI_ID}):
        try:
            rr = S.get(f"{BASE}/ops/decision/ops/config/current/cluster", headers=AUTH, cookies=ck, timeout=30)
            t = rr.text
            nm = ""
            try:
                nm = rr.json()["data"]["name"]
            except Exception:
                nm = t[:80]
            w(f"  cookie={list(ck) or '无'} -> HTTP {rr.status_code} name={nm}")
        except Exception as e:
            w(f"  cookie={list(ck) or '无'} -> EXC {type(e).__name__}")

except Exception:
    w("FATAL:\n" + traceback.format_exc())
