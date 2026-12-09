# -*- coding: utf-8 -*-
import json, io, datetime, traceback

p = r"C:\Users\Smile_Arc\Desktop\10.0.0.10.har"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\har2_fs.txt"
L = []


def ts2s(v):
    try:
        v = float(v)
    except Exception:
        return str(v)
    if v > 1e17:      # ns
        v /= 1e9
    elif v > 1e11:    # ms
        v /= 1e3
    try:
        return datetime.datetime.fromtimestamp(v).strftime("%m-%d %H:%M")
    except Exception:
        return str(v)


try:
    h = json.load(open(p, encoding='utf-8'))
    for idx, e in enumerate(h["log"]["entries"]):
        bd = (e["request"].get("postData") or {}).get("text", "")
        if "node_filesystem" not in bd:
            continue
        expr = json.loads(bd)["queries"][0]["expr"]
        L.append("=" * 92)
        L.append(f"#{idx} EXPR: {expr}")
        ct = (e.get("response", {}).get("content") or {}).get("text", "")
        if not ct:
            L.append("    无响应体"); continue
        j = json.loads(ct)
        for rid, res in (j.get("results") or {}).items():
            for fr in res.get("frames", []):
                sch = fr.get("schema", {})
                fields = [f.get("name") for f in sch.get("fields", [])]
                vals = fr.get("data", {}).get("values", [])
                L.append(f"    frame name={sch.get('name')}  fields={fields}")
                if len(vals) >= 2 and isinstance(vals[0], list):
                    tsv = vals[0]
                    L.append(f"      时间: {ts2s(tsv[0])} ~ {ts2s(tsv[-1])}  ({len(tsv)} 点)")
                    for i in range(1, len(vals)):
                        arr = vals[i]
                        if not isinstance(arr, list):
                            continue
                        nn = [x for x in arr if x is not None]
                        L.append(f"      {str(fields[i])[:40]:<42} 末值={arr[-1]!r}  峰值={max(nn) if nn else None!r}  最小值={min(nn) if nn else None!r}")
                else:
                    L.append(f"      非时间序列: {str(vals)[:400]}")
except Exception:
    L.append("FATAL:\n" + traceback.format_exc())
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("done")
