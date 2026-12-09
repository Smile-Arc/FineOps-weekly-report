# -*- coding: utf-8 -*-
"""深挖 HAR：页面、资源类型、WS、bitable 相关 URL、以及全文关键词"""
import io, json, collections

HAR = r"C:\Users\Smile_Arc\Desktop\szlanyou.feishu.cn.har"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_har2.txt"
raw = io.open(HAR, encoding="utf-8").read()
h = json.loads(raw)
ents = h["log"]["entries"]
L = [f"entries={len(ents)}  pages={json.dumps(h['log'].get('pages'), ensure_ascii=False)}"]

L.append("")
L.append("=== 每条请求: resourceType / 方法 / URL / 是否WS ===")
for e in ents:
    req = e["request"]
    rt = e.get("_resourceType", "")
    ws = "WS!" if "_webSocketMessages" in e or "websocket" in rt.lower() else ""
    L.append(f"  {rt:<12} {req['method']:<7} {ws} {req['url'][:140]}")

L.append("")
L.append("=== 关键词全文出现次数 ===")
for kw in ["vcx", "operation", "Operation", "add_records", "records", "record", "bitable",
           "table_id", "tblbt94", "apply", "mutation", "ws", "socket"]:
    L.append(f"  {kw!r}: {raw.count(kw)}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
