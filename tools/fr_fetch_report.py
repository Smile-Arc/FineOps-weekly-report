# -*- coding: utf-8 -*-
"""抓取 FR「发布模板清单」报表 HTML 并解析表格"""
import io, os, sys, json, ssl, re
import urllib.request, urllib.error
import http.cookiejar as cjmod
from html.parser import HTMLParser

BASE = "https://dap.dfpv.com.cn"
CTX = "/finereport/decision"
ENTRY = "/v10/entry/access/da052e0f-65ec-4200-ad42-7e4797161310"
CFG = json.load(io.open(r"C:\Users\Smile_Arc\.workbuddy\skills\fineops-template-lineage\config\credentials.json",
                        encoding="utf-8"))["fr"]
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\发布模板清单.html"

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def req(path, method="GET", body=None, timeout=120):
    h = {"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Referer": BASE + CTX}
    if body is not None:
        h["Content-Type"] = "application/json;charset=UTF-8"
    if TOKEN[0]:
        h["Authorization"] = "Bearer " + TOKEN[0]
    data = json.dumps(body).encode() if body is not None else None
    try:
        r = OP.open(urllib.request.Request(BASE + path, data=data, headers=h, method=method),
                    timeout=timeout)
        return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

st, b = req(CTX + "/login", "POST",
            {"username": CFG["user"], "password": CFG["password"], "validity": -2})
TOKEN[0] = json.loads(b.decode())["data"]["accessToken"]
print("登录 OK")

st, b = req(CTX + ENTRY + "?preview=true")
html = b.decode("utf-8", "replace")
io.open(OUT, "w", encoding="utf-8").write(html)
print("报表 HTML: HTTP %s, %d 字节 → %s" % (st, len(b), OUT))

# 标题
m = re.search(r"<title>(.*?)</title>", html, re.S)
print("标题:", (m.group(1) if m else "-"))

# 结构统计
print("table=%d  tr=%d  td=%d  div=%d" % (
    html.count("<table"), html.count("<tr"), html.count("<td"), html.count("<div")))

# 是否有内联数据变量
for kw in ("__REPORT__", "data=", "var data", "content-container", "冻结", "sheet"):
    if kw in html:
        print("  含标记:", kw)
