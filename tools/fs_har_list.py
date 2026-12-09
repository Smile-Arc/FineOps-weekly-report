# -*- coding: utf-8 -*-
"""解析飞书 HAR：列出所有请求，标记写操作"""
import io, json, collections

HAR = r"C:\Users\Smile_Arc\Desktop\szlanyou.feishu.cn.har"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_har.txt"

h = json.load(io.open(HAR, encoding="utf-8"))
ents = h["log"]["entries"]
L = [f"总请求数: {len(ents)}"]

seen = collections.OrderedDict()
for e in ents:
    req = e["request"]
    url = req["url"]
    m = req["method"]
    key = (m, url.split("?")[0])
    if key in seen:
        seen[key]["count"] += 1
        continue
    resp = e.get("response", {})
    body = resp.get("content", {}).get("size", 0)
    pd = req.get("postData", {}).get("text", "")
    seen[key] = {"count": 1, "status": resp.get("status"), "size": body, "pd": pd[:400]}

L.append("")
L.append("=== 全部请求（方法 [状态] 次数 大小 URL）===")
for (m, url), v in seen.items():
    mark = " <<<<" if m in ("POST", "PUT") else ""
    L.append(f"[{v['status']}] {m:<5} x{v['count']:<3} {v['size']:>8}  {url[:150]}{mark}")
    if v["pd"] and m == "POST":
        L.append(f"        BD: {v['pd'][:300]}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
