# -*- coding: utf-8 -*-
"""探测 FR 报表入口 URL 的返回形态"""
import io, os, sys, json, ssl
import urllib.request, urllib.error
import http.cookiejar as cjmod

BASE = "https://dap.dfpv.com.cn"
CTX = "/finereport/decision"
ENTRY = "/v10/entry/access/da052e0f-65ec-4200-ad42-7e4797161310"
CFG = json.load(io.open(r"C:\Users\Smile_Arc\.workbuddy\skills\fineops-template-lineage\config\credentials.json",
                        encoding="utf-8"))["fr"]

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def req(path, timeout=60, accept="*/*", referer=None, method="GET", body=None):
    h = {"User-Agent": "Mozilla/5.0", "Accept": accept}
    if body is not None:
        h["Content-Type"] = "application/json;charset=UTF-8"
    if TOKEN[0]:
        h["Authorization"] = "Bearer " + TOKEN[0]
    h["Referer"] = referer or (BASE + CTX)
    data = json.dumps(body).encode() if body is not None else None
    try:
        r = OP.open(urllib.request.Request(BASE + path, data=data, headers=h,
                    method=method), timeout=timeout)
        return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except Exception as e:
        return -1, {}, str(e).encode()

# 登录
st, hd, b = req(CTX + "/login", accept="application/json", method="POST",
                body={"username": CFG["user"], "password": CFG["password"], "validity": -2})
print("登录 HTTP", st)
try:
    TOKEN[0] = json.loads(b.decode("utf-8"))["data"]["accessToken"]
    print("  登录成功")
except Exception:
    print("  登录失败:", b[:200]); raise SystemExit(1)

# 打印返回内容（不发 body，先看形态）
def show(tag, path, accept="*/*"):
    st, hd, b = req(path, accept=accept)
    ct = hd.get("Content-Type", "")
    txt = b.decode("utf-8", "replace")
    print("\n" + "=" * 90)
    print("[%s] %s" % (tag, path))
    print("  HTTP %s  len=%d  ct=%s" % (st, len(b), ct))
    print("  前 600:", txt[:600].replace("\n", " ")[:600])
    return b

# ① 原样访问入口
show("入口-html", CTX + ENTRY + "?preview=true")

# ② 只要 JSON
show("入口-json", CTX + ENTRY + "?preview=true", accept="application/json")

# ③ 看是否 302 到 view/form
st, hd, b = req(CTX + ENTRY + "?preview=true")
print("\n响应头关键项:", {k: v for k, v in hd.items() if k.lower() in ("location", "content-type", "set-cookie")})
