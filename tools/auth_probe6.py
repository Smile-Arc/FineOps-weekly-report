# -*- coding: utf-8 -*-
"""最终验证：validity 特殊值回显 + /token/refresh 续期能力（只读，不写数据）"""
import io, json, base64, datetime as dt
import urllib.request, http.cookiejar

BASE = "http://10.0.0.10"
IN = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_auth_probe6.txt"
L = []
def log(s=""): print(s); L.append(str(s))

def decode_jwt(t):
    p = t.split(".")[1] + "=" * (-len(t.split(".")[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(p).decode("utf-8", "replace"))

def ttl(t):
    p = decode_jwt(t); return p.get("exp", 0) - p.get("iat", 0), p

def login(body_extra=None):
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    b = {"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}
    if body_extra: b.update(body_extra)
    r = op.open(urllib.request.Request(BASE + "/ops/decision/login",
                data=json.dumps(b).encode(),
                headers={"Content-Type": "application/json"}), timeout=30)
    return json.loads(r.read().decode("utf-8", "replace")), cj, op

log("=" * 96)
log("【A】validity 特殊值回显测试（-1 是 FineReport 惯用的「记住密码」标记）")
log("=" * 96)
for v in (-1, -2, 999, True):
    try:
        j, cj, op = login({"validity": v})
        d = j.get("data") or {}
        t = d.get("accessToken")
        n, p = ttl(t) if t else (0, {})
        log("  validity=%-6r → 回显=%-6r  JWT TTL=%d 秒(%.2fh)  iat=%s" % (
            v, d.get("validity"), n, n / 3600.0,
            dt.datetime.fromtimestamp(p.get("iat", 0)).strftime("%H:%M:%S") if p else "-"))
    except Exception as e:
        log("  validity=%-6r → %s: %s" % (v, type(e).__name__, e))

log("\n" + "=" * 96)
log("【B】/token/refresh 是否可用（前端「保持登录」续期的核心接口）")
log("=" * 96)
j, cj, op = login()
old = j["data"]["accessToken"]
log("  登录得到 token，TTL=%d 秒" % ttl(old)[0])
log("  调用 POST /token/refresh  body={oldToken, tokenTimeOut}")
for endpoint in ("/ops/decision/token/refresh", "/ops/decision/login/token/refresh",
                 "/token/refresh", "/ops/decision/tokenRefresh"):
    try:
        r = op.open(urllib.request.Request(
            BASE + endpoint,
            data=json.dumps({"oldToken": old, "tokenTimeOut": 3600000}).encode(),
            headers={"Content-Type": "application/json"}), timeout=30)
        raw = r.read().decode("utf-8", "replace")
        log("\n  POST %s → HTTP %s len=%d" % (endpoint, r.status, len(raw)))
        if raw.lstrip().startswith("{"):
            jj = json.loads(raw)
            log("    顶层键: %s" % list(jj.keys()))
            d = jj.get("data")
            if isinstance(d, dict):
                nt = d.get("accessToken")
                log("    data 键: %s" % list(d.keys()))
                if nt:
                    n, p = ttl(nt)
                    log("    ★ 新 token TTL=%d 秒  iat=%s exp=%s" % (
                        n, dt.datetime.fromtimestamp(p["iat"]).strftime("%H:%M:%S"),
                        dt.datetime.fromtimestamp(p["exp"]).strftime("%H:%M:%S")))
                    log("    ★ token 是否变化: %s" % ("是（新签发）" if nt != old else "否（原样返回）"))
                else:
                    log("    无 accessToken：%s" % json.dumps(d, ensure_ascii=False)[:200])
            else:
                log("    %s" % json.dumps(jj, ensure_ascii=False)[:250])
        else:
            log("    返回非 JSON 前 160 字: %s" % raw[:160].replace("\n", " "))
    except urllib.error.HTTPError as e:
        log("\n  POST %s → HTTP %s" % (endpoint, e.code))
    except Exception as e:
        log("\n  POST %s → %s: %s" % (endpoint, type(e).__name__, e))

log("\n" + "=" * 96)
log("【C】带新 token 调用只读接口验证续期有效性")
log("=" * 96)
try:
    st, _, _ = 0, None, None
    req = urllib.request.Request(BASE + "/ops/prometheus/api/v1/query?query=up")
    r = op.open(req, timeout=20)
    log("  用原会话 GET /ops/prometheus/api/v1/query?query=up → HTTP %s len=%d" % (r.status, len(r.read())))
except Exception as e:
    log("  %s: %s" % (type(e).__name__, e))

io.open(IN, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % IN)
