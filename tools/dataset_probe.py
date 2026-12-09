# -*- coding: utf-8 -*-
"""探测 FineOps / FineReport 服务器数据集接口"""
import io, os, sys, json
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
import fvs_lib as L

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_dataset_probe.txt"
L2 = []
def log(s=""):
    print(s); L2.append(str(s)); io.open(OUT, "w", encoding="utf-8").write("\n".join(L2))

GETS = [
    "/ops/decision/dataset/list",
    "/ops/decision/dataset",
    "/ops/decision/dataset/tree",
    "/ops/decision/dataset/all",
    "/ops/decision/conf/dataset/list",
    "/ops/decision/data/dataset/list",
    "/ops/decision/dataprep/dataset/list",
    "/ops/decision/dataprep/list",
    "/ops/decision/design/dataset/list",
    "/ops/decision/server/dataset/list",
    "/ops/decision/ops/dataset/list",
    "/ops/decision/datasource/list",
    "/ops/decision/data/connection/list",
    "/ops/decision/conf/connection/list",
    "/ops/decision/connection/list",
    "/ops/decision/dataset/type/list",
    "/ops/decision/table/list",
    "/ops/decision/data/table/list",
    "/ops/decision/dataset/query",
    "/ops/decision/sql/dataset/list",
]
POSTS = [
    ("/ops/decision/dataset/list", {}),
    ("/ops/decision/dataset/search", {}),
    ("/ops/decision/dataset/detail", {}),
    ("/ops/decision/dataset/query", {}),
    ("/ops/decision/dataprep/dataset/list", {}),
]

JS = [
    "/com/fr/web/resources/dist/main.js",
    "/com/fr/web/resources/dist/main.min.js",
    "/com/fr/web/resources/dist/decision.js",
    "/com/fr/web/resources/dist/decision.min.js",
    "/com/fr/web/resources/dist/index.js",
    "/com/fr/decision/web/resources/dist/main.js",
    "/com/fr/web/resources/dist/app.js",
]

for cl in ("fr", "bi"):
    log("\n" + "=" * 100)
    log("集群: %s" % cl)
    log("=" * 100)
    s = L.FineOpsSession(cluster=cl, logfn=lambda x: None)
    s.login()
    log("登录 OK projectId=%s" % s.project_id)

    log("\n-- GET 候选 --")
    for p in GETS:
        st, hd, bd = s.call("GET", p + "?start=0&limit=20", timeout=40)
        ct = (hd.get("Content-Type") or "")[:30]
        body = bd.decode("utf-8", "replace")
        mark = "★" if st != 404 else " "
        log("  %s %-42s HTTP %-4s ct=%-30s %s" % (mark, p, st, ct, body[:90].replace("\n", " ")))

    log("\n-- POST 候选 --")
    for p, obj in POSTS:
        st, hd, bd = s.call("POST", p, json.dumps(obj).encode(), "application/json", timeout=40)
        ct = (hd.get("Content-Type") or "")[:30]
        body = bd.decode("utf-8", "replace")
        mark = "★" if st != 404 else " "
        log("  %s %-42s HTTP %-4s ct=%-30s %s" % (mark, p, st, ct, body[:90].replace("\n", " ")))

    log("\n-- 前端 bundle 候选（带 tag） --")
    st, hd, bd = s.call("GET", "/ops/decision/login", timeout=30)
    import re
    tags = re.findall(r"tag=(\d+)", bd.decode("utf-8", "replace"))
    tag = tags[0] if tags else "1782320139098"
    for p in JS:
        q = L.urllib.parse.urlencode({"path": p, "type": "plain", "parser": "plain", "tag": tag})
        st, hd, bd = s.call("GET", "/ops/decision/file?" + q, timeout=60)
        if len(bd) > 500:
            log("  ★ %-52s len=%d" % (p, len(bd)))
            fn = os.path.join(os.path.dirname(OUT), "_js_" + os.path.basename(p))
            io.open(fn, "wb").write(bd)
        else:
            log("    %-52s len=%d" % (p, len(bd)))
