# -*- coding: utf-8 -*-
"""对比：生产内嵌模板帧 vs 抓包到的「用户真实删除帧」的信封结构（除字段8外的部分）"""
import base64
import gzip
import io
import json
import os
import re
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m          # noqa: E402

BASE = os.path.join(WS, "tools")
OUT = os.path.join(BASE, "tpl_cmp.txt")
L = []


def show(tag, blob):
    L.append(f"\n=== {tag}  ({len(blob)}B) ===")
    for fno, wt, v in m._pb_parse(blob):
        if wt == 0:
            L.append(f"  f{fno} varint = {v}")
            continue
        try:
            s = v.decode("utf-8")
        except Exception:
            L.append(f"  f{fno} bin {len(v)}B = {v[:60].hex()}")
            continue
        if s.startswith("{"):
            j = json.loads(s)
            brief = {k: (f"<{len(x)}字符>" if isinstance(x, str) and len(x) > 60 else x)
                     for k, x in j.items() if k != "data"}
            L.append(f"  f{fno} JSON {len(v)}B: {json.dumps(brief, ensure_ascii=False)[:260]}")
            if isinstance(j.get("data"), dict):
                d = {k: (f"<{len(x)}字符>" if isinstance(x, str) and len(x) > 60 else x)
                     for k, x in j["data"].items()}
                L.append(f"        data: {json.dumps(d, ensure_ascii=False)[:260]}")
        else:
            L.append(f"  f{fno} str {len(v)}B = {s[:120]!r}")


tpl = base64.b64decode("".join(m._TEMPLATE_FRAME_B64))
show("生产内嵌模板 _TEMPLATE_FRAME_B64", tpl)

cap = io.open(os.path.join(BASE, "del_capture.txt"), encoding="utf-8", errors="replace").read()
found = 0
for mm in re.finditer(r"\[WS→[^\]]*len=\d+\]\s*\n([A-Za-z0-9+/=]+)", cap):
    b = mm.group(1).strip()
    try:
        blob = base64.b64decode(b + "=" * (-len(b) % 4))
    except Exception:
        continue
    inner = None
    for fno, wt, v in m._pb_parse(blob):
        if wt == 2:
            s = v.decode("utf-8", errors="ignore")
            if s.startswith("{"):
                try:
                    inner = json.loads(s)
                except Exception:
                    pass
    if not inner:
        continue
    ops_b64 = (inner.get("data") or {}).get("operations")
    if not ops_b64:
        continue
    try:
        ops = gzip.decompress(base64.b64decode(ops_b64 + "=" * (-len(ops_b64) % 4))).decode(
            "utf-8", errors="ignore")
    except Exception:
        continue
    if "DeleteRecordsV2" in ops and ":undo" not in ops:
        show("抓包：用户真实删除帧（已生效）", blob)
        L.append("  对应操作: " + ops[:300])
        found += 1
        if found >= 1:
            break
if not found:
    L.append("\n未找到删除帧")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
