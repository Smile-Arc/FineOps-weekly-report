# -*- coding: utf-8 -*-
import io, json, datetime, requests, traceback

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\api_test3.txt"
buf = []
def w(*a):
    buf.append(" ".join(str(x) for x in a))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf))

try:
    BASE = "http://10.0.0.10"
    S = requests.Session(); S.trust_env = False
    S.post(BASE + "/ops/decision/login",
           json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)

    HDRS = {"X-Requested-With": "XMLHttpRequest",
            "Referer": "http://10.0.0.10/ops/decision",
            "Transencryptlevel": "1",
            "Accept": "application/json, text/plain, */*"}

    w("=" * 80)
    w("C) 调度压力 —— 加上 App 请求头重试")
    for url in (f"{BASE}/ops/decision/ops/load/schedule/pressure",
                f"{BASE}/ops/decision/ops/load/schedule/pressure/detail"):
        r = S.get(url, headers=HDRS, timeout=90)
        w(f"  GET {url}")
        w(f"    HTTP {r.status_code} ct={r.headers.get('Content-Type')} len={len(r.text)}")
        w(f"    BODY: {r.text[:900]}")

    # ---------- GC 指标关系 ----------
    w("")
    w("=" * 80)
    w("D) GC 指标关系核对")
    PROM = BASE + "/ops/prometheus/api/v1"
    def q(expr):
        r = S.get(PROM + "/query", params={"query": expr}, timeout=60).json()
        if r.get("status") != "success":
            return "ERR " + str(r.get("error"))[:80]
        return [(s["metric"].get("instance"), s["value"][1]) for s in r["data"]["result"]]
    for m in ["jvm_gc_collection_seconds_sum", "jvm_full_gc_collection_seconds_sum",
              "jvm_young_gc_collection_seconds_sum"]:
        w(f"  {m}: {q(m + '{target_belong_app=\"FineBI XC正式环境\"}')}")

except Exception:
    w("FATAL:\n" + traceback.format_exc())
