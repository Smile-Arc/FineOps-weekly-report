# -*- coding: utf-8 -*-
"""侦察 FineOps 日志导出页的前端 JS，定位「下载」接口（只读）"""
import io, re, json
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_logjs_probe.txt"
L = []
def log(s=""): print(s); L.append(str(s))

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
# 登录（本项目标准做法）
body = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
r = op.open(urllib.request.Request(BASE + "/ops/decision/login", data=body,
          headers={"Content-Type": "application/json"}), timeout=30)
log("登录 HTTP %s" % r.status)

log("\n" + "=" * 96)
log("【① 探测 ops 前端 JS 路径】")
log("=" * 96)
CANDS = [
    "/com/fr/ops/web/resources/dist/main.js",
    "/com/fr/ops/web/resources/dist/index.js",
    "/com/fr/ops/web/resources/dist/log.js",
    "/com/fr/ops/web/resources/dist/ops.log.js",
    "/com/fr/ops/web/resources/dist/log.min.js",
    "/com/fr/ops/web/resources/dist/ops.js",
    "/com/fr/web/resources/dist/decision.min.js",
    "/com/fr/web/resources/dist/fineui.min.js",
]
found = {}
for p in CANDS:
    u = BASE + "/ops/decision/file?" + urllib.parse.urlencode(
        {"path": p, "type": "plain", "parser": "plain"})
    try:
        rr = op.open(urllib.request.Request(u), timeout=40)
        b = rr.read().decode("utf-8", "replace")
        log("  %-52s HTTP %s len=%d" % (p.split("/dist/")[-1], rr.status, len(b)))
        if len(b) > 500:
            found[p] = b
    except urllib.error.HTTPError as e:
        log("  %-52s HTTP %s" % (p.split("/dist/")[-1], e.code))
    except Exception as e:
        log("  %-52s %s" % (p.split("/dist/")[-1], type(e).__name__))

log("\n" + "=" * 96)
log("【② 在所有拿到的 JS 中搜索 fanruanlog / download 相关】")
log("=" * 96)
for p, b in found.items():
    log("\n--- %s (len %d) ---" % (p.split("/dist/")[-1], len(b)))
    for kw in ("fanruanlog", "compress/fanruanlog", "download"):
        hits = [m.start() for m in re.finditer(re.escape(kw), b)]
        if hits:
            log("  [%s] %d 次" % (kw, len(hits)))
            for h in hits[:6]:
                seg = b[max(0, h - 200):h + 260].replace("\n", " ")
                log("     ...%s..." % seg[:460])
        else:
            log("  [%s] 无" % kw)

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % OUT)
