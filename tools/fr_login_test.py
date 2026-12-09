# -*- coding: utf-8 -*-
"""FR 集群登录验证 + 连接/数据集实时拉取"""
import io, os, sys, json, ssl
import urllib.request, urllib.error
import http.cookiejar as cjmod

BASE = "https://dap.dfpv.com.cn"
CTX = "/finereport/decision"
USER = "admin"; PWD = "bwRB^UG3"

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def req(method, path, obj=None, timeout=60):
    h = {"Content-Type": "application/json;charset=UTF-8", "User-Agent": "Mozilla/5.0",
         "Accept": "application/json, text/plain, */*", "X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + CTX}
    if TOKEN[0]:
        h["Authorization"] = "Bearer " + TOKEN[0]
    data = json.dumps(obj).encode() if obj is not None else None
    try:
        r = OP.open(urllib.request.Request(BASE + CTX + path, data=data, headers=h, method=method),
                    timeout=timeout)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return -1, str(e)[:200]

st, b = req("POST", "/login", {"username": USER, "password": PWD, "validity": -2})
print("登录: HTTP %s" % st)
try:
    j = json.loads(b)
    TOKEN[0] = j["data"]["accessToken"]
    print("  ✓ 登录成功  user=%s" % j["data"].get("username"))
except Exception as e:
    print("  ✗ 登录失败:", b[:300]); sys.exit(1)

# ① 连接清单（实时）
st, b = req("GET", "/v10/config/connection/list")
try:
    j = json.loads(b)
    conns = j.get("data") or []
    print("\n连接清单（实时）: %d 个" % len(conns))
    io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_connections_fr_live.json",
            "w", encoding="utf-8").write(b)
except Exception as e:
    print("  ✗ 连接清单失败:", b[:200]); conns = []

# ② 数据集清单（实时）
st, b = req("GET", "/v10/dataset")
try:
    j = json.loads(b)
    ds = j.get("data") or []
    from collections import Counter
    print("数据集清单（实时）: %d 个  类型: %s" % (len(ds),
          dict(Counter(str(x.get("datasetType")) for x in ds))))
    io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_dataset_list_fr_live.json",
            "w", encoding="utf-8").write(b)
except Exception as e:
    print("  ✗ 数据集清单失败:", b[:200])

print("\n快照对比:")
snap = json.load(io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output\FR服务器数据集.json",
                         encoding="utf-8"))
print("  快照数据集: %d   实时数据集: %d" % (len(snap["datasets"]), len(ds)))
