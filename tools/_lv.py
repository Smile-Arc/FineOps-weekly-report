import io, json, os
d = r"C:\Users\Smile_Arc\Desktop\FineOps周报填报"
c = json.loads(io.open(os.path.join(d, "config.json"), encoding="utf-8").read())
out = []
for t in (c.get("feishu_tasks") or []):
    out.append("%-24s id=%-14s table=%-18s recs=%d enabled=%s" % (
        t.get("name"), t.get("id"), (t.get("_t") or ""), len(t.get("records") or []), t.get("enabled")))
    from urllib.parse import urlparse, parse_qs
    q = parse_qs(urlparse(t.get("base_url") or "").query)
    out[-1] = out[-1].replace("(table=%-18s)" % "", "")
    out.append("      table=%s  schema_fields=%s" % (
        (q.get("table") or [""])[0], len(((t.get("schema") or {}).get("fields") or {}))))
io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_tasks.txt", "w", encoding="utf-8").write("\n".join(out))
print("ok")
