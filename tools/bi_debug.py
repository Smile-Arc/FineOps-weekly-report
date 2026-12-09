# -*- coding: utf-8 -*-
"""BI 接口调试：登录后逐个探测响应"""
import io, os, sys, json, ssl
import urllib.request, urllib.error
import http.cookiejar as cjmod

BASE = "https://dap.dfpv.com.cn"
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def req(method, path, obj=None, timeout=60):
    h = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0",
         "Accept": "application/json, text/plain, */*", "X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + "/finebi/decision"}
    if TOKEN[0]:
        h["Authorization"] = "Bearer " + TOKEN[0]
    data = json.dumps(obj).encode() if obj is not None else None
    try:
        r = OP.open(urllib.request.Request(BASE + path, data=data, headers=h, method=method),
                    timeout=timeout)
        return r.status, r.headers, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")
    except Exception as e:
        return -1, {}, str(e)[:200]

st, hd, b = req("POST", "/finebi/decision/login",
                {"username": "admin", "password": "mj%&4S%#", "validity": -2})
j = json.loads(b)
TOKEN[0] = j["data"]["accessToken"]
print("登录 OK  token:", TOKEN[0][:40], "...")
print("Cookies:", [c.name for c in jar])
print()

tests = [
    ("GET", "/v5/conf/connections", None),
    ("POST", "/v5/conf/packages/list", {"filter": {}, "sort": 2, "privilege": "use",
                                        "pageIndex": 1, "pageSize": 50}),
    ("GET", "/v5/conf/packs/search/6a0207660935464a8defb7c028a84bb4", None),
    ("POST", "/v5/conf/tables/get", {"tableNames": ["bd07333b4ad94b4faf9e90b5fc4ee537"]}),
    ("GET", "/v5/conf/packs/bd07333b4ad94b4faf9e90b5fc4ee537/current/table/names", None),
]
for m, p, obj in tests:
    st, hd, b = req(m, p, obj)
    ct = hd.get("Content-Type") if isinstance(hd, dict) else (hd.get("Content-Type") or "")
    print("=" * 96)
    print("%s %s" % (m, p))
    print("  HTTP %s  len=%d  ct=%s" % (st, len(b), ct))
    print("  body: %s" % b[:220].replace("\n", " "))
    print()
