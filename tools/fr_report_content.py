# -*- coding: utf-8 -*-
"""用 sessionID 取报表正文 / 导出 Excel"""
import io, os, json, ssl, re, urllib.parse
import urllib.request, urllib.error
import http.cookiejar as cjmod

BASE = "https://dap.dfpv.com.cn"
CTX = "/finereport/decision"
HTML = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\发布模板清单.html"
CFG = json.load(io.open(r"C:\Users\Smile_Arc\.workbuddy\skills\fineops-template-lineage\config\credentials.json",
                        encoding="utf-8"))["fr"]

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def req(path, method="GET", body=None, timeout=180):
    h = {"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Referer": BASE + CTX}
    if body is not None:
        h["Content-Type"] = "application/json;charset=UTF-8"
    if TOKEN[0]:
        h["Authorization"] = "Bearer " + TOKEN[0]
    data = json.dumps(body).encode() if body is not None else None
    try:
        r = OP.open(urllib.request.Request(BASE + path, data=data, headers=h, method=method),
                    timeout=timeout)
        return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()

st, hd, b = req(CTX + "/login", "POST", {"username": CFG["user"], "password": CFG["password"], "validity": -2})
TOKEN[0] = json.loads(b.decode())["data"]["accessToken"]
print("登录 OK")

html = io.open(HTML, encoding="utf-8").read()
sids = sorted(set(re.findall(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}_[0-9a-f-]{36}", html)))
print("sessionID 候选:", sids)
sid = sids[0] if sids else ""

tests = [
    ("正文 fr_content", "/view/report?op=fr_content&sessionID=%s" % sid),
    ("分页 page_content", "/view/report?op=page_content&sessionID=%s&pageIndex=1" % sid),
    ("导出 excel", "/view/report?op=export&format=excel&sessionID=%s" % sid),
    ("导出 excel(simple)", "/view/report?op=export&format=excel&extype=simple&sessionID=%s" % sid),
    ("报表页 report", "/view/report?sessionID=%s" % sid),
]
for tag, path in tests:
    st, hd, b = req(CTX + path)
    ct = hd.get("Content-Type", "")
    print("\n[%s] HTTP %s  len=%d  ct=%s" % (tag, st, len(b), ct))
    print("  magic:", b[:8])
    if b[:2] == b"PK":
        out = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\发布模板清单.xlsx"
        io.open(out, "wb").write(b)
        print("  ✓ 已保存 xlsx:", out)
    elif b[:1] in (b"<", b"{"):
        print("  前 300:", b[:300].decode("utf-8", "replace").replace("\n", " "))
