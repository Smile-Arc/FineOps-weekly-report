# -*- coding: utf-8 -*-
"""FineOps 登录响应完整 dump + 登录页探查（只读）"""
import io, json, time, base64, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
IN = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_auth_probe2.txt"
L = []
def log(s=""): print(s); L.append(str(s))

def decode_jwt(tok):
    parts = tok.split(".")
    p = parts[1] + "=" * (-len(parts[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(p).decode("utf-8", "replace"))

# ① 基线登录，完整 dump data（accessToken 截断）
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
body = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
r = op.open(urllib.request.Request(BASE + "/ops/decision/login", data=body,
          headers={"Content-Type": "application/json"}), timeout=30)
raw = r.read().decode("utf-8", "replace")
j = json.loads(raw)
log("=" * 96)
log("【① 登录响应完整结构（accessToken 已截断）】")
log("=" * 96)
d = dict(j.get("data") or {})
tok = d.pop("accessToken", None)
log(json.dumps(d, ensure_ascii=False, indent=2)[:2000])
pl = decode_jwt(tok)
log("\nJWT 完整 payload:")
log(json.dumps(pl, ensure_ascii=False, indent=2))
log("\n★ iat=%s exp=%s TTL=%d 秒 = %.2f 小时" % (
    pl.get("iat"), pl.get("exp"), pl.get("exp", 0) - pl.get("iat", 0),
    (pl.get("exp", 0) - pl.get("iat", 0)) / 3600.0))
log("★ validity 字段值 = %r" % d.get("validity"))
log("★ callback 字段值 = %r" % d.get("callback"))
log("★ url 字段值 = %r" % d.get("url"))
ovr = d.get("originUrlResponse")
log("★ originUrlResponse = %r" % (str(ovr)[:300]))

# ② Cookie 完整属性
log("\n" + "=" * 96)
log("【② Cookie 完整属性（含 expires / max-age / httponly）】")
log("=" * 96)
for c in cj:
    log("  name=%-20s domain=%-14s path=%-6s expires=%s  secure=%s  httponly=%s" % (
        c.name, c.domain, c.path,
        ("会话级" if not c.expires else dt.datetime.fromtimestamp(c.expires).strftime("%Y-%m-%d %H:%M")),
        c.secure, c.has_nonstandard_attr("HttpOnly") or c.has_nonstandard_attr("httponly")))

# ③ 登录页 HTML（找「保持登录」控件与提交逻辑）
log("\n" + "=" * 96)
log("【③ 登录页 HTML 探查】")
log("=" * 96)
cj2 = http.cookiejar.CookieJar()
op2 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj2))
try:
    r2 = op2.open(urllib.request.Request(BASE + "/ops/decision/login"), timeout=20)
    html = r2.read().decode("utf-8", "replace")
    log("GET /ops/decision/login → HTTP %s len=%d" % (r2.status, len(html)))
    import re
    # 找 script / input / 关键词
    for kw in ("保持登录", "记住", "remember", "validity", "checkbox", "autoLogin", "keepLogin"):
        hits = [m.start() for m in re.finditer(kw, html, re.I)]
        log("  关键词 %-10s 命中 %d 次" % (kw, len(hits)))
        for h in hits[:2]:
            log("      ...%s..." % html[max(0,h-150):h+150].replace("\n", " ")[:320])
    # 使用的 JS 文件
    log("  引用的 JS/CSS:")
    for m in re.finditer(r'(?:src|href)="([^"]+\.(?:js|css))"', html, re.I):
        log("    %s" % m.group(1))
except Exception as e:
    log("  异常 %s: %s" % (type(e).__name__, e))

# ④ 试探：validity 是否可作为请求参数延长有效期
log("\n" + "=" * 96)
log("【④ 试探 validity 作为登录参数（若前端用它控制「保持登录」）】")
log("=" * 96)
for val in (7, 30, 1, "7"):
    cj3 = http.cookiejar.CookieJar()
    op3 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj3))
    b = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD", "validity": val}).encode()
    try:
        rr = op3.open(urllib.request.Request(BASE + "/ops/decision/login", data=b,
                      headers={"Content-Type": "application/json"}), timeout=30)
        rw = rr.read().decode("utf-8", "replace")
        if rw.lstrip().startswith("{"):
            jj = json.loads(rw)
            t = (jj.get("data") or {}).get("accessToken")
            if t:
                p = decode_jwt(t)
                log("  validity=%-4r → HTTP %s  JSON  TTL=%d 秒(%.2f h)  validity回显=%r" % (
                    val, rr.status, p["exp"] - p["iat"], (p["exp"] - p["iat"]) / 3600.0,
                    (jj.get("data") or {}).get("validity")))
            else:
                log("  validity=%-4r → HTTP %s  无 accessToken" % (val, rr.status))
        else:
            log("  validity=%-4r → HTTP %s  返回 HTML（参数被拒）len=%d" % (val, rr.status, len(rw)))
    except urllib.error.HTTPError as e:
        log("  validity=%-4r → HTTP %s" % (val, e.code))
    except Exception as e:
        log("  validity=%-4r → %s: %s" % (val, type(e).__name__, e))

io.open(IN, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % IN)
