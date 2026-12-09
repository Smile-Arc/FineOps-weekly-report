# -*- coding: utf-8 -*-
"""重试 ops 模块 JS（补 tag / parser 参数）"""
import io, re, json
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_logjs_probe3.txt"
L = []
def log(s=""): print(s); L.append(str(s))

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
b = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
op.open(urllib.request.Request(BASE + "/ops/decision/login", data=b,
        headers={"Content-Type": "application/json"}), timeout=30).read()

# 先去登录页拿真实 tag
r = op.open(urllib.request.Request(BASE + "/ops/decision/login"), timeout=20)
html = r.read().decode("utf-8", "replace")
tags = re.findall(r"tag=(\d+)", html)
TAG = tags[0] if tags else "1782320139098"
log("从登录页取到 tag = %s  (出现 %d 次)" % (TAG, len(tags)))

NAMES = ["log.ops.js", "ops.log.js", "log.min.js", "ops.min.js", "main.ops.js",
         "index.ops.js", "log.js", "ops.js", "monitor.ops.js", "system.ops.js"]
DIRS = ["/com/fr/ops/web/resources/dist/", "/com/fr/ops/web/resources/js/"]
FOUND = {}
log("\n" + "=" * 96)
log("【A】带 tag + parser 变体重试")
log("=" * 96)
for d in DIRS:
    for n in NAMES:
        for extra in ({"type": "plain", "parser": "plain", "tag": TAG},
                      {"type": "plain", "parser": "dynamic", "tag": TAG},
                      {"tag": TAG}):
            q = {"path": d + n}; q.update(extra)
            u = BASE + "/ops/decision/file?" + urllib.parse.urlencode(q)
            try:
                rr = op.open(urllib.request.Request(u), timeout=30)
                data = rr.read()
                if len(data) > 200:
                    log("  ✓ %-56s len=%-8d %s" % (d + n, len(data), extra))
                    FOUND[n] = data.decode("utf-8", "replace")
                    break
            except Exception:
                pass
        if n in FOUND: continue

log("\n  （未列出的组合均返回 0 字节/失败）")

log("\n" + "=" * 96)
log("【B】在拿到的 JS 里搜 fanruanlog / download 调用")
log("=" * 96)
for n, s in FOUND.items():
    log("\n--- %s (len %d) ---" % (n, len(s)))
    for kw in ("fanruanlog", "log/download", "compress", "download"):
        hits = [m.start() for m in re.finditer(re.escape(kw), s)]
        if hits:
            log("  [%s] %d 次" % (kw, len(hits)))
            for h in hits[:5]:
                log("     ...%s..." % s[max(0, h - 180):h + 220].replace("\n", " ")[:400])
    if n in FOUND:
        fn = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_opsjs_%s" % n
        io.open(fn, "w", encoding="utf-8", errors="replace").write(s)

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % OUT)
