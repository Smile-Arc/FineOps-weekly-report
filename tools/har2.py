# -*- coding: utf-8 -*-
import json, io, collections, os, datetime

p = r"C:\Users\Smile_Arc\Desktop\10.0.0.10.har"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\har2.txt"
L = []
L.append(f"文件大小: {os.path.getsize(p)}  修改时间: {datetime.datetime.fromtimestamp(os.path.getmtime(p))}")
h = json.load(open(p, encoding='utf-8'))
ents = h["log"]["entries"]
L.append(f"总请求数: {len(ents)}")

# 1) 所有 URL
L.append("")
L.append("=" * 88)
L.append("1) 全部请求 URL（去重）")
L.append("=" * 88)
for (m, u) in collections.OrderedDict.fromkeys((e["request"]["method"], e["request"]["url"].split("?")[0]) for e in ents):
    L.append(f"  {m:<6}{u}")

# 2) 所有 Grafana PromQL
L.append("")
L.append("=" * 88)
L.append("2) Grafana /ops/grafana/api/ds/query 里的 PromQL")
L.append("=" * 88)
seen = set()
for e in ents:
    if "grafana/api/ds/query" not in e["request"]["url"]:
        continue
    try:
        body = json.loads((e["request"].get("postData") or {}).get("text", "{}"))
    except Exception:
        continue
    for q in body.get("queries", []):
        ex = q.get("expr")
        if ex and ex not in seen:
            seen.add(ex)
            L.append(f"  [{q.get('legendFormat')}]  {ex}")
            L.append(f"      range={q.get('range')} intervalMs={q.get('intervalMs')} maxDataPoints={q.get('maxDataPoints')}")

# 3) 任何含 filesystem / mount / disk 的请求与响应
L.append("")
L.append("=" * 88)
L.append("3) 含 disk / filesystem / mount 的请求")
L.append("=" * 88)
for e in ents:
    blob = json.dumps(e, ensure_ascii=False)
    if not any(k in blob.lower() for k in ("node_filesystem", "mountpoint", "挂载", "agent/conf")):
        continue
    req = e["request"]; resp = e.get("response", {})
    L.append(f"  [{resp.get('status')}] {req['method']} {req['url'][:150]}")
    bd = (req.get("postData") or {}).get("text", "")
    if bd:
        L.append(f"      REQ: {bd[:600]}")
    ct = (resp.get("content") or {}).get("text", "")
    if ct:
        L.append(f"      RESP: {ct[:400]}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(L))
