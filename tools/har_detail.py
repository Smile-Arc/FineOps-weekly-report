# -*- coding: utf-8 -*-
import json, io

p = r"C:\Users\Smile_Arc\Desktop\10.0.0.10.har"
out = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\har_detail.txt"
h = json.load(open(p, encoding='utf-8'))
ents = h["log"]["entries"]

L = []

# ---- 1) 所有 Grafana PromQL（FineOps 看板真正用的表达式） ----
L.append("#" * 90)
L.append("# 1) Grafana /ops/grafana/api/ds/query 里出现的全部 PromQL")
L.append("#" * 90)
exprs = []
for e in ents:
    if "grafana/api/ds/query" not in e["request"]["url"]:
        continue
    try:
        body = json.loads((e["request"].get("postData") or {}).get("text", "{}"))
    except Exception:
        continue
    for q in body.get("queries", []):
        ex = q.get("expr")
        if ex and ex not in [x[0] for x in exprs]:
            exprs.append((ex, q.get("legendFormat"), q.get("range")))
for ex, lg, rg in exprs:
    L.append(f"  [range={rg}] {lg}  =>  {ex}")
L.append(f"  共 {len(exprs)} 条")

# ---- 2) 关键接口的请求/响应 ----
KEY = ("/ops/load/schedule/pressure", "skywalking_oap", "/ops/decision/ops/",
       "status/", "metric")
L.append("")
L.append("#" * 90)
L.append("# 2) 关键接口 请求体 + 响应体")
L.append("#" * 90)
shown = set()
for e in ents:
    url = e["request"]["url"]
    if not any(k in url for k in KEY):
        continue
    short = url.split("?")[0]
    body_req = (e["request"].get("postData") or {}).get("text", "")
    resp = e.get("response", {})
    txt = (resp.get("content") or {}).get("text", "")
    sig = (short, body_req[:80])
    if sig in shown:
        continue
    shown.add(sig)
    L.append("")
    L.append("=" * 88)
    L.append(f"{e['request']['method']} {url}")
    L.append(f"  status={resp.get('status')}  mime={(resp.get('content') or {}).get('mimeType')}")
    if body_req:
        L.append(f"  REQ: {body_req[:600]}")
    L.append(f"  RESP({len(txt)}): {txt[:2500]}")

io.open(out, 'w', encoding='utf-8').write("\n".join(L))
print("written", len(L), "lines")
