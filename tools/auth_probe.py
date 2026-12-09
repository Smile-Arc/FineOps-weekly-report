# -*- coding: utf-8 -*-
"""
FineOps 登录凭证与「保持登录」场景探测（只读）
- 只做 POST /ops/decision/login，与生产脚本每次运行的登录行为完全一致
- 不写任何数据、不改任何配置、不触发任何 reload
目的：验证「保持登录」是否影响 token 有效期
"""
import io, json, time, base64, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
IN = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_auth_probe.txt"
L = []
def log(s=""):
    print(s); L.append(str(s))

USER = "admin"
PWD = "CHANGE_ME_FINOPS_PASSWORD"

def decode_jwt(tok):
    """解 JWT payload（不验签，只看声明）"""
    try:
        parts = tok.split(".")
        if len(parts) < 2: return None
        p = parts[1] + "=" * (-len(parts[1]) % 4)
        return json.loads(base64.urlsafe_b64decode(p).decode("utf-8", "replace"))
    except Exception as e:
        return {"_decode_error": str(e)}

def exp_info(payload):
    if not payload: return "无 payload"
    iat, exp = payload.get("iat"), payload.get("exp")
    out = []
    if iat: out.append("iat=%s(%s)" % (iat, dt.datetime.fromtimestamp(iat).strftime("%m-%d %H:%M:%S")))
    if exp: out.append("exp=%s(%s)" % (exp, dt.datetime.fromtimestamp(exp).strftime("%m-%d %H:%M:%S")))
    if iat and exp: out.append("TTL=%d 秒(%.2f 小时)" % (exp - iat, (exp - iat) / 3600.0))
    return "  ".join(out) if out else "无 iat/exp 声明"

def attempt(label, body, extra_hdr=None):
    """发起一次登录，返回 (HTTP状态, accessToken, cookie 摘要, 原始JSON键)"""
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    data = json.dumps(body).encode()
    hdr = {"Content-Type": "application/json"}
    if extra_hdr: hdr.update(extra_hdr)
    log("\n" + "-" * 96)
    log("【尝试】%s" % label)
    log("  请求体: %s" % json.dumps(body, ensure_ascii=False))
    if extra_hdr: log("  附加头: %s" % json.dumps(extra_hdr, ensure_ascii=False))
    try:
        r = op.open(urllib.request.Request(BASE + "/ops/decision/login", data=data,
                                            headers=hdr), timeout=30)
        st, raw = r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        st, raw = e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        log("  异常: %s: %s" % (type(e).__name__, e)); return None
    log("  HTTP %s  len=%d" % (st, len(raw)))
    try:
        j = json.loads(raw)
        log("  顶层键: %s" % list(j.keys()))
        if isinstance(j.get("data"), dict):
            log("  data 键: %s" % list(j["data"].keys()))
        tok = (j.get("data") or {}).get("accessToken")
        if "errorCode" in j: log("  errorCode: %s  %s" % (j.get("errorCode"), str(j.get("errorMessage"))[:80]))
    except Exception:
        log("  非 JSON 前 200 字: %s" % raw[:200]); return None
    # cookie
    log("  Cookie:")
    for c in cj:
        exp = "会话级(无 expires)" if not c.expires else \
              dt.datetime.fromtimestamp(c.expires).strftime("%Y-%m-%d %H:%M:%S")
        log("    %-22s domain=%-18s expires=%s" % (c.name, c.domain, exp))
    if tok:
        pl = decode_jwt(tok)
        log("  JWT payload 键: %s" % (list(pl.keys()) if pl else "无"))
        log("  ★ %s" % exp_info(pl))
        # 打印除 iat/exp 外的其余声明（可能有 remember / keepAlive 之类）
        if pl:
            others = {k: v for k, v in pl.items() if k not in ("iat", "exp")}
            log("  其余声明: %s" % json.dumps(others, ensure_ascii=False)[:400])
    return (st, tok, cj)

log("=" * 96)
log("FineOps 登录凭证 / 「保持登录」探测（只读，行为等同生产脚本每次运行的登录）")
log("时间: %s" % dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
log("=" * 96)

# ① 基线：生产脚本当前实际发送的请求体
attempt("① 基线（生产脚本实际行为）", {"username": USER, "password": PWD})

# ② 常见「保持登录」参数名试探
for name, val in (("rememberMe", True), ("keepLogin", True), ("remember", True),
                  ("autoLogin", True), ("isRemember", True), ("rememberMe", "true")):
    attempt("② %s=%r" % (name, val), {"username": USER, "password": PWD, name: val})

# ③ 抓取登录页 JS，找真实参数名
log("\n" + "=" * 96)
log("【③ 抓取前端 JS，寻找真实参数名】")
log("=" * 96)
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
for path in ("/ops/decision/file?path=login.ops.js",
             "/ops/decision/file?path=com/fr/web/js/login.ops.js",
             "/ops/decision/file?path=webroot/js/login.ops.js"):
    try:
        r = op.open(urllib.request.Request(BASE + path), timeout=20)
        body = r.read().decode("utf-8", "replace")
        log("\n  GET %s → HTTP %s  len=%d" % (path, r.status, len(body)))
        if len(body) > 0:
            import re
            for kw in ("remember", "keepLogin", "autoLogin", "保持登录", "记住密码", "expires"):
                for m in re.finditer(kw, body, re.I):
                    a = max(0, m.start() - 100); b = min(len(body), m.end() + 100)
                    log("    [%s] ...%s..." % (kw, body[a:b].replace("\n", " ")))
                    break
    except urllib.error.HTTPError as e:
        log("\n  GET %s → HTTP %s" % (path, e.code))
    except Exception as e:
        log("\n  GET %s → %s: %s" % (path, type(e).__name__, e))

io.open(IN, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % IN)
