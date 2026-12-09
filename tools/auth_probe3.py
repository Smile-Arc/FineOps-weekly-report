# -*- coding: utf-8 -*-
"""验证 validity 是否改变 cookie 持久性 + 抓完整登录页（只读）"""
import io, json, base64, datetime as dt, re
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
IN = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_auth_probe3.txt"
HTML_OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_login_page.html"
L = []
def log(s=""): print(s); L.append(str(s))

def decode_jwt(tok):
    p = tok.split(".")[1] + "=" * (-len(tok.split(".")[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(p).decode("utf-8", "replace"))

def dump_cookies(cj, tag):
    log("  [%s] Cookie:" % tag)
    for c in cj:
        exp = "会话级（无 expires，关窗即失效）" if not c.expires else \
              dt.datetime.fromtimestamp(c.expires).strftime("%Y-%m-%d %H:%M")
        log("      %-20s expires=%-34s secure=%s" % (c.name, exp, c.secure))

log("=" * 96)
log("【A】validity 对 accessToken TTL 与 Cookie 持久性的影响对比")
log("=" * 96)
res = {}
for val in (None, 0, 1, 7, 30):
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    body = {"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}
    if val is not None: body["validity"] = val
    b = json.dumps(body).encode()
    r = op.open(urllib.request.Request(BASE + "/ops/decision/login", data=b,
               headers={"Content-Type": "application/json"}), timeout=30)
    rw = r.read().decode("utf-8", "replace")
    j = json.loads(rw)
    d = j.get("data") or {}
    t = d.get("accessToken")
    pl = decode_jwt(t) if t else {}
    ttl = (pl.get("exp", 0) - pl.get("iat", 0))
    log("\n>>> validity=%r" % val)
    log("    accessToken TTL = %d 秒 (%.2f 小时)   validity 回显=%r" % (ttl, ttl / 3600.0, d.get("validity")))
    dump_cookies(cj, "validity=%r" % val)
    # 记录 ops_auth_token 是否持久
    key = "None" if val is None else str(val)
    for c in cj:
        if c.name == "ops_auth_token":
            res[key] = ("会话级" if not c.expires else
                        dt.datetime.fromtimestamp(c.expires).strftime("%Y-%m-%d %H:%M"))
log("\n★ 汇总：ops_auth_token 的 expires")
for k, v in res.items():
    log("    validity=%-5s → %s" % (k, v))

# 【B】登录页 HTML 完整分析
log("\n" + "=" * 96)
log("【B】登录页 HTML 完整分析")
log("=" * 96)
cj2 = http.cookiejar.CookieJar()
op2 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj2))
r2 = op2.open(urllib.request.Request(BASE + "/ops/decision/login"), timeout=20)
html = r2.read().decode("utf-8", "replace")
io.open(HTML_OUT, "w", encoding="utf-8").write(html)
log("已保存登录页 HTML → %s  (%d 字)" % (HTML_OUT, len(html)))

log("\n-- 所有 <input> 控件 --")
for m in re.finditer(r"<input[^>]*>", html, re.I):
    log("   %s" % m.group(0)[:200])
log("  （共 %d 个）" % len(re.findall(r"<input[^>]*>", html, re.I)))

log("\n-- 所有 <form> --")
for m in re.finditer(r"<form[^>]*>", html, re.I):
    log("   %s" % m.group(0)[:200])

log("\n-- 所有 <script src> / <link href> (宽匹配) --")
for m in re.finditer(r"""(?:src|href)\s*=\s*['"]([^'"]+)['"]""", html, re.I):
    u = m.group(1)
    if any(x in u.lower() for x in (".js", ".css", "login", "ops")):
        log("   %s" % u[:160])

log("\n-- 中文关键词扫描（含「登录」「记住」「保持」「自动」）--")
for kw in ("登录", "记住", "保持", "自动登录", "密码", "checkbox", "type=\"checkbox\""):
    hits = [m.start() for m in re.finditer(re.escape(kw), html)]
    log("   关键词 %-12s 命中 %d 次" % (kw, len(hits)))
    for h in hits[:3]:
        log("        ...%s..." % html[max(0, h - 120):h + 120].replace("\n", " ")[:280])

log("\n-- 内联 <script> 中的登录提交逻辑（找 submit/ajax/encrypt）--")
for m in re.finditer(r"(submit|ajax|encrypt|password|validity|login)", html, re.I):
    a = max(0, m.start() - 80); b = min(len(html), m.end() + 80)
    seg = html[a:b].replace("\n", " ")
    if len(seg.strip()) > 20:
        log("   [%s] %s" % (m.group(1), seg[:200]))
        if len([x for x in L if x.startswith("   [")]) > 26: break

io.open(IN, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % IN)
