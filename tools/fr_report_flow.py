# -*- coding: utf-8 -*-
"""一次会话内完成：登录 → 打开入口 → 取 sessionID → 导出/取正文"""
import io, os, json, ssl, re
import urllib.request, urllib.error
import http.cookiejar as cjmod

BASE = "https://dap.dfpv.com.cn"
CTX = "/finereport/decision"
ENTRY = "/v10/entry/access/da052e0f-65ec-4200-ad42-7e4797161310"
CFG = json.load(io.open(r"C:\Users\Smile_Arc\.workbuddy\skills\fineops-template-lineage\config\credentials.json",
                        encoding="utf-8"))["fr"]
OUTDIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output"

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def req(path, method="GET", body=None, timeout=180, referer=None):
    h = {"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Referer": referer or (BASE + CTX)}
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

st, hd, b = req(CTX + "/login", "POST",
                {"username": CFG["user"], "password": CFG["password"], "validity": -2})
TOKEN[0] = json.loads(b.decode())["data"]["accessToken"]
print("登录 OK")

# 打开入口（现场生成会话）
st, hd, b = req(CTX + ENTRY + "?preview=true")
html = b.decode("utf-8", "replace")
io.open(os.path.join(OUTDIR, "发布模板清单.html"), "w", encoding="utf-8").write(html)
sids = sorted(set(re.findall(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}_[0-9a-f-]{36}", html)))
sid = sids[0] if sids else ""
print("入口 HTTP %s len=%d  sessionID=%s" % (st, len(b), sid))
print("  标题:", re.search(r"<title>(.*?)</title>", html, re.S).group(1))
print("  cookies:", [c.name for c in jar])

if not sid:
    raise SystemExit("未取得 sessionID")

tests = [
    ("导出 excel", "/view/report?op=export&format=excel&sessionID=%s" % sid),
    ("导出 excel(simple)", "/view/report?op=export&format=excel&extype=simple&sessionID=%s" % sid),
    ("正文 page_content", "/view/report?op=page_content&sessionID=%s&pageIndex=1" % sid),
    ("正文 fr_content", "/view/report?op=fr_content&sessionID=%s" % sid),
]
for tag, path in tests:
    st, hd, b = req(CTX + path, referer=BASE + CTX + ENTRY)
    ct = hd.get("Content-Type", "")
    print("\n[%s] HTTP %s len=%d ct=%s magic=%r" % (tag, st, len(b), ct, b[:6]))
    if b[:2] == b"PK":
        out = os.path.join(OUTDIR, "发布模板清单.xlsx")
        io.open(out, "wb").write(b)
        print("  ✓ xlsx →", out)
    elif b[:1] in (b"<", b"{") and len(b) > 200:
        head = b[:200].decode("utf-8", "replace").replace("\n", " ")
        print("  前 200:", head)
        if "table" in head.lower() or b"<td" in b:
            io.open(os.path.join(OUTDIR, "发布模板清单_content.html"), "wb").write(b)
            print("  → 已存 content.html")
