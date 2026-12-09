# -*- coding: utf-8 -*-
"""验证：模板认证关闭后，能否匿名直取报表 Excel"""
import io, json, ssl, urllib.parse
import urllib.request, urllib.error

BASE = "https://dap.dfpv.com.cn"
VIEWLET = "demo/发布模版清单.cpt"
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE

def raw(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
    try:
        r = urllib.request.urlopen(req, timeout=timeout, context=ctx)
        return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except Exception as e:
        return -1, {}, str(e).encode()

q = urllib.parse.quote(VIEWLET)
tests = [
    ("匿名 viewlet+format=excel", "/finereport/decision/view/report?viewlet=%s&format=excel" % q),
    ("匿名 viewlet+op=export", "/finereport/decision/view/report?viewlet=%s&op=export&format=excel" % q),
    ("匿名 entry access", "/finereport/decision/v10/entry/access/da052e0f-65ec-4200-ad42-7e4797161310?preview=true"),
]
for tag, path in tests:
    st, hd, b = raw(BASE + path)
    ct = hd.get("Content-Type", "")
    print("[%s]" % tag)
    print("  HTTP %s  %d 字节  ct=%s  magic=%r" % (st, len(b), ct, b[:8]))
    if b[:2] == b"PK":
        io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\发布模版清单_匿名.xlsx", "wb").write(b)
        print("  ✓ 匿名拿到 xlsx，已保存")
    elif b[:1] in (b"<", b"{"):
        print("  ", b[:200].decode("utf-8", "replace").replace("\n", " "))
    print()
