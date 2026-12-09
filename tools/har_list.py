# -*- coding: utf-8 -*-
import json, collections, io

p = r"C:\Users\Smile_Arc\Desktop\10.0.0.10.har"
out = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\har_list.txt"
h = json.load(open(p, encoding='utf-8'))
ents = h["log"]["entries"]

L = []
L.append(f"总请求数: {len(ents)}")
L.append("pages: " + json.dumps(h["log"].get("pages"), ensure_ascii=False)[:800])
L.append("")
L.append("=== 所有请求（按 method+url 去重）===")
seen = collections.OrderedDict()
for e in ents:
    req = e["request"]; url = req["url"]; m = req["method"]
    key = (m, url)
    if key in seen:
        continue
    resp = e.get("response", {})
    sz = resp.get("content", {}).get("size", 0)
    seen[key] = (resp.get("status"), sz, req.get("queryString"),
                 (req.get("postData") or {}).get("text", "")[:400])
for (m, url), (st, sz, qs, pd) in seen.items():
    L.append(f"[{st}] {m:<6}{sz:>9}  {url}")
    if qs:
        L.append("        QS: " + json.dumps(qs, ensure_ascii=False)[:500])
    if pd:
        L.append("        BD: " + pd[:500])
L.append("")
L.append(f"去重后请求数: {len(seen)}")

io.open(out, 'w', encoding='utf-8').write("\n".join(L))
print("written", out, len(L))
