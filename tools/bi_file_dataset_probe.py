# -*- coding: utf-8 -*-
"""只读探测：BI 服务器数据集的文件数据集相关接口"""
import io, os, json, ssl
import urllib.request, urllib.error
import http.cookiejar as cjmod

BASE = "https://dap.dfpv.com.cn"
CTX = "/finebi/decision"
CFG = json.load(io.open(r"C:\Users\Smile_Arc\.workbuddy\skills\fineops-template-lineage\config\credentials.json",
                        encoding="utf-8"))["bi"]

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def req(path, method="GET", body=None, timeout=60):
    h = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/plain, */*",
         "X-Requested-With": "XMLHttpRequest", "Referer": BASE + CTX}
    if body is not None:
        h["Content-Type"] = "application/json;charset=UTF-8"
    if TOKEN[0]:
        h["Authorization"] = "Bearer " + TOKEN[0]
    data = json.dumps(body).encode() if body is not None else None
    try:
        r = OP.open(urllib.request.Request(BASE + CTX + path, data=data, headers=h, method=method),
                    timeout=timeout)
        return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

st, b = req("/login", "POST", {"username": CFG["user"], "password": CFG["password"], "validity": -2})
TOKEN[0] = json.loads(b.decode())["data"]["accessToken"]
print("BI 登录 OK\n")

for tag, path in [
    ("已上传文件列表", "/v10/dataset/files"),
    ("数据集清单", "/v10/dataset"),
]:
    st, b = req(path)
    txt = b.decode("utf-8", "replace")
    print("[%s] %s → HTTP %s len=%d" % (tag, path, st, len(b)))
    print("  ", txt[:260].replace("\n", " "))
    if "dataset" in path and tag == "数据集清单":
        try:
            j = json.loads(txt)
            arr = j.get("data") or []
            from collections import Counter
            print("  数据集数:", len(arr), " 类型:", dict(Counter(str(x.get("datasetType")) for x in arr)))
            files = [x.get("datasetName") for x in arr if x.get("datasetType") == "file"]
            print("  file 类型数据集:", files)
        except Exception as e:
            print("  解析失败:", e)
    print()
