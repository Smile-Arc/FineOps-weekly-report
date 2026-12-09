# -*- coding: utf-8 -*-
"""诊断 /ops/decision/ops/log/* 的 400：测 Transencryptlevel 头的影响（只读）"""
import io, json, base64
import urllib.request, urllib.parse, http.cookiejar, urllib.error

BASE = "http://10.0.0.10"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_log_diag.txt"
L = []
def log(s=""): print(s); L.append(str(s))

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
b = json.dumps({"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}).encode()
r = OP.open(urllib.request.Request(BASE + "/ops/decision/login", data=b,
           headers={"Content-Type": "application/json"}), timeout=30)
TOKEN = json.loads(r.read().decode())["data"]["accessToken"]
log("登录 OK")
log("当前 cookie: %s" % [c.name for c in cj])

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0")

def call(method, path, body=None, extra=None, use_bearer=True):
    h = {"Accept": "application/json, text/plain, */*",
         "X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + "/ops/decision",
         "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
         "User-Agent": UA}
    if use_bearer:
        h["Authorization"] = "Bearer " + TOKEN
    if extra: h.update(extra)
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode()
        h["Content-Type"] = "application/json"
        h["Origin"] = BASE
    try:
        rr = OP.open(urllib.request.Request(BASE + path, data=data, headers=h), timeout=60)
        return rr.status, rr.headers, rr.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()
    except Exception as e:
        return -1, {}, str(e).encode()

def show(tag, st, hd, body):
    txt = body.decode("utf-8", "replace")
    log("\n  %s" % tag)
    log("      HTTP %s  ct=%s  len=%d" % (st, (hd.get("Content-Type") or "")[:50], len(body)))
    log("      body: %s" % txt[:500].replace("\n", " "))

NODE_BODY = {"start": "2026-10-13 00:00:00", "end": "2026-10-13 23:59:59",
             "type": "OPERATION", "logInfo": {"type": "OPERATION", "store": "FILE"}}

log("\n" + "=" * 96)
log("【A】GET 类 ops 接口 —— 确认基础可达性")
log("=" * 96)
for path in ("/ops/decision/ops/log/operation",
             "/ops/decision/ops/log/path?type=OPERATION&store=FILE",
             "/ops/decision/ops/config/clusters"):
    st, hd, bd = call("GET", path)
    show("GET %s（Bearer，无 Transencryptlevel）" % path.split("ops/")[-1], st, hd, bd)

log("\n" + "=" * 96)
log("【B】GET 加 Transencryptlevel 头")
log("=" * 96)
for lvl in ("1", "2", "0"):
    st, hd, bd = call("GET", "/ops/decision/ops/log/path?type=OPERATION&store=FILE",
                      extra={"Transencryptlevel": lvl})
    show("GET /ops/log/path  Transencryptlevel=%s" % lvl, st, hd, bd)

log("\n" + "=" * 96)
log("【C】POST /ops/log/node —— 试各种头组合，抓 400 的真正原因")
log("=" * 96)
combos = [
    ("裸（仅 Bearer）",            {}),
    ("+Transencryptlevel:1",       {"Transencryptlevel": "1"}),
    ("+Origin",                    {"Origin": BASE}),
    ("+Transencryptlevel+Origin",  {"Transencryptlevel": "1", "Origin": BASE}),
    ("+Transencryptlevel 且不带Bearer", {"Transencryptlevel": "1"}, False),
    ("+Content-Type带charset",     {"Transencryptlevel": "1", "Content-Type": "application/json;charset=UTF-8"}),
]
for c in combos:
    tag, extra = c[0], c[1]
    use_b = c[2] if len(c) > 2 else True
    st, hd, bd = call("POST", "/ops/decision/ops/log/node", body=NODE_BODY,
                      extra=extra, use_bearer=use_b)
    show("POST /ops/log/node  %s" % tag, st, hd, bd)

log("\n" + "=" * 96)
log("【D】不带 start/end（用 HAR #8 的 24h 形式）与 空体 对照")
log("=" * 96)
st, hd, bd = call("POST", "/ops/decision/ops/log/node",
                  body={"start": "2026-10-15 16:23:28", "end": "2026-10-15 18:23:28",
                        "type": "OPERATION", "logInfo": {"type": "OPERATION", "store": "ES"}},
                  extra={"Transencryptlevel": "1"})
show("POST /ops/log/node  HAR#8 原样（ES + 相对时段）", st, hd, bd)

st, hd, bd = call("POST", "/ops/decision/ops/log/node", body={},
                  extra={"Transencryptlevel": "1"})
show("POST /ops/log/node  空体", st, hd, bd)

log("\n" + "=" * 96)
log("【E】打印真实报错正文的细节（400 时）")
log("=" * 96)
st, hd, bd = call("POST", "/ops/decision/ops/log/node", body=NODE_BODY)
log("  HTTP %s" % st)
log("  响应头:")
for k, v in hd.items():
    log("    %s: %s" % (k, str(v)[:120]))
log("  响应体全文:")
log("  %s" % bd.decode("utf-8", "replace")[:1500])

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % OUT)
