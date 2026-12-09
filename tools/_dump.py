import io, json
c = json.loads(io.open(r"C:\Users\Smile_Arc\Desktop\FineOps周报填报\config.json", encoding="utf-8").read())
L = []
for t in (c.get("feishu_tasks") or []):
    L.append("=== %s (%s) ===" % (t.get("name"), t.get("id")))
    sch = (t.get("schema") or {}).get("fields") or {}
    L.append("  缓存字段 %d 个: %s" % (len(sch), list(sch.keys())))
    for i, r in enumerate(t.get("records") or [], 1):
        L.append("  记录%d %s:" % (i, r.get("name")))
        for k, v in (r.get("values") or {}).items():
            L.append("      %-12s %s" % (k, json.dumps(v, ensure_ascii=False)))
io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_task_dump.txt","w",encoding="utf-8").write("\n".join(L))
print("ok")
