# -*- coding: utf-8 -*-
"""定位 ops 控制台页面 URL 与其 JS 引用（只读）"""
import io, re, json
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_logjs_probe2.txt"
L = []
def log(s=""): print(s); L.append(str(s))

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
body = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
op.open(urllib.request.Request(BASE + "/ops/decision/login", data=body,
        headers={"Content-Type": "application/json"}), timeout=30).read()

PAGES = ["/ops/decision/ops", "/ops/decision/ops/", "/ops/decision/ops/home",
         "/ops/decision/ops/index", "/ops/decision/ops/log",
         "/ops/decision/ops/log/", "/ops/decision/ops/log/operation",
         "/ops/decision", "/ops/"]
log("=" * 96)
log("【① 探测页面 URL，提取 <script src>】")
log("=" * 96)
for p in PAGES:
    try:
        r = op.open(urllib.request.Request(BASE + p), timeout=25)
        html = r.read().decode("utf-8", "replace")
        log("\n--- GET %s → HTTP %s len=%d ---" % (p, r.status, len(html)))
        srcs = re.findall(r"""<(?:script|link)[^>]*(?:src|href)\s*=\s*['"]([^'"]+)['"]""", html, re.I)
        if srcs:
            for s in srcs:
                log("    %s" % s[:170])
        else:
            log("    (无 script/link 引用)  前 200 字: %s" % html[:200].replace("\n", " "))
    except urllib.error.HTTPError as e:
        log("\n--- GET %s → HTTP %s ---" % (p, e.code))
    except Exception as e:
        log("\n--- GET %s → %s ---" % (p, type(e).__name__))

log("\n" + "=" * 96)
log("【② FineOps 日志页常见 JS 路径直接试探（含 type/parser 变体）】")
log("=" * 96)
P = [
    "/com/fr/ops/web/resources/dist/log/log.js",
    "/com/fr/ops/web/resources/dist/log.ops.js",
    "/com/fr/ops/web/resources/dist/ops.log.min.js",
    "/com/fr/ops/web/log/log.ops.js",
    "/com/fr/ops/web/resources/log.ops.js",
    "/com/fr/decision/ops/web/resources/dist/log.ops.js",
]
for path in P:
    for extra in ({}, {"type": "plain", "parser": "plain"}):
        q = {"path": path}; q.update(extra)
        u = BASE + "/ops/decision/file?" + urllib.parse.urlencode(q)
        try:
            r = op.open(urllib.request.Request(u), timeout=25)
            b = r.read().decode("utf-8", "replace")
            if len(b) > 100:
                log("  OK  %-58s len=%d  %s" % (path.split("/")[-1], len(b), extra))
                fn = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_js_%s" % path.split("/")[-1]
                io.open(fn, "w", encoding="utf-8", errors="replace").write(b)
                break
        except urllib.error.HTTPError as e:
            pass
        except Exception:
            pass
    else:
        log("  --  %s 无命中" % path.split("/")[-1])

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % OUT)
