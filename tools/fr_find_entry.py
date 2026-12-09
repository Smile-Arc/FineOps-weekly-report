# -*- coding: utf-8 -*-
"""定位「发布模板清单」模板文件路径（平台目录树 → 模板路径）"""
import io, os, json, ssl, re
import urllib.request, urllib.error
import http.cookiejar as cjmod

BASE = "https://dap.dfpv.com.cn"
CTX = "/finereport/decision"
CFG = json.load(io.open(r"C:\Users\Smile_Arc\.workbuddy\skills\fineops-template-lineage\config\credentials.json",
                        encoding="utf-8"))["fr"]

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def req(path, method="GET", body=None, timeout=120):
    h = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/plain, */*",
         "X-Requested-With": "XMLHttpRequest", "Referer": BASE + CTX}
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

TARGET_ID = "da052e0f-65ec-4200-ad42-7e4797161310"

def walk(node, path=""):
    """递归找目标节点，返回 (节点, 父路径链)"""
    if isinstance(node, dict):
        if str(node.get("id")) == TARGET_ID or str(node.get("entryId")) == TARGET_ID:
            return node, path
        for k, v in node.items():
            r = walk(v, path + "/" + str(k))
            if r: return r
    elif isinstance(node, list):
        for i, v in enumerate(node):
            r = walk(v, path + "[%d]" % i)
            if r: return r
    return None

for ep in ("/v10/view/entry/tree", "/v10/entry/tree", "/v10/view/entry/list"):
    st, b = req(CTX + ep)
    print("\n%s → HTTP %s len=%d" % (ep, st, len(b)))
    if st != 200 or b[:1] != b"["  and b[:1] != b"{":
        print("  ", b[:120]); continue
    try:
        j = json.loads(b.decode("utf-8", "replace"))
    except Exception as e:
        print("  非 JSON:", e); continue
    hit = walk(j)
    if hit:
        node, path = hit
        print("  ★ 命中节点（路径 %s）:" % path)
        print("   ", json.dumps(node, ensure_ascii=False)[:600])
    else:
        # 打印前几个节点看看结构
        data = j.get("data") if isinstance(j, dict) else j
        if isinstance(data, list) and data:
            print("  未命中；首节点键:", list(data[0].keys())[:12])
            print("  首节点:", json.dumps(data[0], ensure_ascii=False)[:300])
