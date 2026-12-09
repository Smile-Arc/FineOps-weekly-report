# -*- coding: utf-8 -*-
"""确认 validity=-2 的 14 天 token + 验证可用性（只读）"""
import io, json, base64
import datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
IN = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_auth_probe7.txt"
L = []
def log(s=""): print(s); L.append(str(s))

def decode_jwt(t):
    p = t.split(".")[1] + "=" * (-len(t.split(".")[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(p).decode("utf-8", "replace"))

def login(extra=None):
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    b = {"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}
    if extra: b.update(extra)
    r = op.open(urllib.request.Request(BASE + "/ops/decision/login",
                data=json.dumps(b).encode(),
                headers={"Content-Type": "application/json"}), timeout=30)
    raw = r.read().decode("utf-8", "replace")
    return json.loads(raw), cj, op

log("=" * 96)
log("【A】复现性验证：同一参数连测 3 次，确认 TTL 稳定")
log("=" * 96)
for trial in range(1, 4):
    for v in (None, -2):
        j, cj, op = login(None if v is None else {"validity": v})
        d = j["data"]; t = d["accessToken"]; p = decode_jwt(t)
        ttl = p["exp"] - p["iat"]
        log("  第%d次  validity=%-5r → TTL=%8d 秒 = %6.2f 小时 = %5.2f 天   回显=%r" % (
            trial, v, ttl, ttl / 3600.0, ttl / 86400.0, d.get("validity")))

log("\n" + "=" * 96)
log("【B】14 天 token 的实际可用性（能否调 Prometheus / decision-ops）")
log("=" * 96)
j, cj, op = login({"validity": -2})
tok = j["data"]["accessToken"]
p = decode_jwt(tok)
log("  取得 validity=-2 的 token，TTL=%.0f 天，exp=%s" % (
    (p["exp"] - p["iat"]) / 86400.0, dt.datetime.fromtimestamp(p["exp"]).strftime("%Y-%m-%d %H:%M")))

# cookie 认证的 Prometheus
try:
    r = op.open(urllib.request.Request(BASE + "/ops/prometheus/api/v1/query?query=up"), timeout=20)
    b = r.read().decode("utf-8", "replace")
    log("  GET /ops/prometheus/api/v1/query?query=up → HTTP %s  %s" % (
        r.status, b[:120].replace("\n", " ")))
except Exception as e:
    log("  Prometheus 调用失败: %s" % e)

# Bearer 认证的 decision-ops（需要 Authorization 头）
try:
    req = urllib.request.Request(BASE + "/ops/decision/ops/config/clusters",
        headers={"Authorization": "Bearer " + tok,
                 "X-Requested-With": "XMLHttpRequest",
                 "Referer": BASE + "/ops/decision",
                 "Accept": "application/json, text/plain, */*"})
    r = op.open(req, timeout=30)
    b = r.read().decode("utf-8", "replace")
    log("  GET /ops/decision/ops/config/clusters (Bearer) → HTTP %s  len=%d" % (r.status, len(b)))
    try:
        jj = json.loads(b)
        log("    data 条数=%s  首条 containerNamePrefix=%s" % (
            len(jj.get("data") or []), (jj.get("data") or [{}])[0].get("containerNamePrefix")))
    except Exception:
        log("    %s" % b[:150])
except Exception as e:
    log("  decision-ops 调用失败: %s" % e)

log("\n" + "=" * 96)
log("【C】那个 2682 字节的页面是什么（登录参数被拒/失败时返回）")
log("=" * 96)
cj2 = http.cookiejar.CookieJar()
op2 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj2))
r = op2.open(urllib.request.Request(BASE + "/ops/decision/login",
    data=json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD",
                     "rememberMe": True}).encode(),
    headers={"Content-Type": "application/json"}), timeout=30)
html = r.read().decode("utf-8", "replace")
log("  HTTP %s len=%d" % (r.status, len(html)))
import re
txt = re.sub(r"<style.*?</style>", "", html, flags=re.S)
txt = re.sub(r"<script.*?</script>", "", txt, flags=re.S)
txt = re.sub(r"<[^>]+>", " ", txt)
txt = re.sub(r"\s+", " ", txt).strip()
log("  可见文本: %r" % txt[:400])
log("  是否含 login 表单元素: input=%d, form=%d, 登录=%d" % (
    html.count("<input"), html.count("<form"), html.count("登录")))

io.open(IN, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % IN)
