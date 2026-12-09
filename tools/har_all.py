# -*- coding: utf-8 -*-
import json, io, collections

p = r"C:\Users\Smile_Arc\Desktop\10.0.0.10.har"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\har_all.txt"
h = json.load(open(p, encoding='utf-8'))
ents = h["log"]["entries"]

L = []
L.append(f"共 {len(ents)} 条记录\n")
L.append("=========== 全部记录（序号 / method / url / 请求体 / 响应首段）===========")
for i, e in enumerate(ents):
    req = e["request"]; resp = e.get("response", {})
    url = req["url"]
    bd = (req.get("postData") or {}).get("text", "")
    ct = (resp.get("content") or {}).get("text", "")
    L.append("")
    L.append(f"--- #{i} [{resp.get('status')}] {req['method']} {url}")
    if bd:
        L.append(f"    REQ: {bd[:500]}")
    if ct:
        L.append(f"    RESP: {ct[:400]}")

# 汇总 skywalking_oap 的 metricTable
L.append("")
L.append("=========== skywalking_oap 请求体汇总 ===========")
for i, e in enumerate(ents):
    if "skywalking_oap" not in e["request"]["url"]:
        continue
    bd = (e["request"].get("postData") or {}).get("text", "")
    L.append(f"  #{i} {e['request']['method']} {e['request']['url']}")
    L.append(f"      {bd[:400]}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
