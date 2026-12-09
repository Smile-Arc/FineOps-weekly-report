# -*- coding: utf-8 -*-
import json, io

p = r"C:\Users\Smile_Arc\Desktop\10.0.0.10.har"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\har_cookie.txt"
h = json.load(open(p, encoding='utf-8'))
ents = h["log"]["entries"]
L = []

for e in ents:
    url = e["request"]["url"]
    if "load/schedule/pressure" not in url and "skywalking_oap/query/metrics/instance" not in url:
        continue
    req = e["request"]
    L.append("=" * 80)
    L.append(f"{req['method']} {url}")
    L.append("-- headers --")
    for hh in req.get("headers", []):
        L.append(f"   {hh['name']}: {hh['value'][:200]}")
    L.append("-- cookies --")
    for c in req.get("cookies", []):
        L.append(f"   {c['name']} = {c['value'][:120]}")
    if req.get("queryString"):
        L.append("-- query --")
        L.append("   " + json.dumps(req["queryString"], ensure_ascii=False))
    if (req.get("postData") or {}).get("text"):
        L.append("-- body --")
        L.append("   " + req["postData"]["text"][:300])
    # 响应头里的 set-cookie
    L.append("-- response set-cookie --")
    for hh in e.get("response", {}).get("headers", []):
        if hh["name"].lower() == "set-cookie":
            L.append(f"   {hh['value'][:200]}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
