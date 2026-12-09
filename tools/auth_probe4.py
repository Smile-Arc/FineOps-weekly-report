# -*- coding: utf-8 -*-
"""抓登录 JS，找「保持登录」的真实参数名（只读）"""
import io, re, json
import urllib.request, http.cookiejar

BASE = "http://10.0.0.10"
IN = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_auth_probe4.txt"
L = []
def log(s=""): print(s); L.append(str(s))

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
# 先访问登录页拿上下文
op.open(urllib.request.Request(BASE + "/ops/decision/login"), timeout=20).read()

TARGETS = [
    "/com/fr/ops/web/resources/dist/login.ops.js",
    "/com/fr/web/resources/dist/login.min.js",
    "/com/fr/web/ui/fineui.min.js",
]
SAVED = {}
for path in TARGETS:
    url = BASE + "/ops/decision/file?" + urllib.parse.urlencode(
        {"path": path, "type": "plain", "parser": "plain"})
    try:
        r = op.open(urllib.request.Request(url), timeout=40)
        body = r.read().decode("utf-8", "replace")
        log("GET %-56s → HTTP %s  len=%d" % (path.split("/")[-1], r.status, len(body)))
        if body:
            fn = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_js_%s" % path.split("/")[-1]
            io.open(fn, "w", encoding="utf-8", errors="replace").write(body)
            SAVED[path] = (fn, body)
    except urllib.error.HTTPError as e:
        log("GET %s → HTTP %s" % (path, e.code))
    except Exception as e:
        log("GET %s → %s" % (path, type(e).__name__))

log("\n" + "=" * 96)
log("【在 JS 中搜索「保持登录」相关关键词】")
log("=" * 96)
KWS = ["保持登录", "记住密码", "记住我", "自动登录", "validity", "rememberMe",
       "keepLogin", "autoLogin", "remember", "loginTimeout", "expires", "maxAge"]
for path, (fn, body) in SAVED.items():
    log("\n--- %s ---" % path.split("/")[-1])
    for kw in KWS:
        hits = [m.start() for m in re.finditer(re.escape(kw), body, re.I)]
        if hits:
            log("  [%s] 命中 %d 次" % (kw, len(hits)))
            for h in hits[:2]:
                seg = body[max(0, h - 220):h + 220].replace("\n", " ")
                log("      ...%s..." % seg[:440])
        else:
            log("  [%s] 无" % kw)

# 重点：找登录请求的构造（login 提交的参数字典）
log("\n" + "=" * 96)
log("【查找登录请求参数构造（含 validity 的对象字面量）】")
log("=" * 96)
for path, (fn, body) in SAVED.items():
    for m in re.finditer(r"[{,]\s*(?:validity|username)\s*:", body):
        a = max(0, m.start() - 300); b = min(len(body), m.end() + 400)
        seg = body[a:b].replace("\n", " ")
        log("\n--- %s @%d ---" % (path.split("/")[-1], m.start()))
        log("  %s" % seg[:700])
        break

io.open(IN, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % IN)
