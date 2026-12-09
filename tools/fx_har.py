# -*- coding: utf-8 -*-
"""解析 FineOps HAR：找健康观测/历史分析接口"""
import collections, io, json

HAR = r"C:\Users\Smile_Arc\Desktop\10.0.0.10.har"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fx_har.txt"

h = json.load(io.open(HAR, encoding="utf-8"))
ents = h["log"]["entries"]
L = [f"总请求数: {len(ents)}", ""]

seen = collections.OrderedDict()
for e in ents:
    req = e["request"]
    url = req["url"]
    m = req["method"]
    key = (m, url.split("?")[0])
    if key in seen:
        seen[key]["n"] += 1
        continue
    seen[key] = {"n": 1, "status": e.get("response", {}).get("status"),
                 "size": e.get("response", {}).get("content", {}).get("size", 0),
                 "url": url,
                 "pd": req.get("postData", {}).get("text", "")[:600],
                 "resp": ""}

# 抓关键响应内容（健康/指标相关）
KEEP = ("health", "index", "metric", "apdex", "observ", "monitor", "history",
        "trend", "chart", "user_count", "concurrent", "qpm", "analy")
for e in ents:
    url = e["request"]["url"]
    if not any(k in url.lower() for k in KEEP):
        continue
    txt = (e.get("response", {}).get("content", {}) or {}).get("text", "")
    if txt:
        seen[(e["request"]["method"], url.split("?")[0])]["resp"] = txt[:1500]

L.append("=== 全部请求 ===")
for (m, u), v in seen.items():
    L.append(f"[{v['status']}] {m:<6} x{v['n']:<3} {v['size']:>8}B  {v['url'][:160]}")
    if v["pd"]:
        L.append(f"      BD: {v['pd'][:400]}")

L.append("")
L.append("=== 健康/指标相关响应样本 ===")
for (m, u), v in seen.items():
    if v["resp"]:
        L.append(f"\n--- {u[:150]}\n{v['resp'][:1500]}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
