# -*- coding: utf-8 -*-
"""探方案 C 第二轮：
- 修正认证：cosmic 探测发现 /ops/prometheus 返回 401(存在但门禁) 而非 404，且带 Bearer 也 401
  → 改用 cookie 认证（周报能查成功靠的就是 cookie）
- 从首页 HTML 里把所有 JS/CSS 资源揪出来（含相对路径、带 query 的形式）
- 拿到 JS 后 grep 出所有 /ops/decision/... 的 API 路径，重点找告警相关
"""
import io
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://10.0.0.10"
USER, PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\alarm_probe2.txt"
L = []


def say(s=""):
    print(s, flush=True)
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
JAR = {}


def hdrs(extra=None):
    h = {"Cookie": "; ".join(f"{k}={v}" for k, v in JAR.items()),
         "User-Agent": "Mozilla/5.0", "Accept": "*/*"}
    if extra:
        h.update(extra)
    return h


def req(method, url, body=None, extra=None, timeout=40):
    data = None
    h = hdrs(extra)
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode()
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with OPENER.open(r, timeout=timeout) as resp:
            for c in resp.headers.get_all("Set-Cookie") or []:
                kv = c.split(";")[0]
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    JAR[k.strip()] = v.strip()
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        for c in e.headers.get_all("Set-Cookie") or []:
            kv = c.split(";")[0]
            if "=" in kv:
                k, v = kv.split("=", 1)
                JAR[k.strip()] = v.strip()
        return e.code, dict(e.headers), e.read()
    except Exception as e:
        return -1, {}, str(e).encode()


def login():
    st, hd, bd = req("POST", BASE + "/ops/decision/login",
                     body={"username": USER, "password": PWD})
    txt = bd.decode("utf-8", errors="replace")
    if "accessToken" not in txt:
        say(f"登录失败 HTTP {st}: {txt[:200]}")
        return None
    say(f"登录成功，cookie: {list(JAR.keys())}")
    return json.loads(txt)["data"]["accessToken"]


def brief(tag, st, hd, bd, limit=300):
    ct = (hd.get("Content-Type") or "").split(";")[0]
    txt = " ".join(bd.decode("utf-8", errors="replace").split())
    say(f"[{tag}] HTTP {st} ct={ct} len={len(bd)}")
    say(f"    {txt[:limit]}")


def main():
    tok = login()
    if not tok:
        return

    say("\n" + "=" * 72)
    say("① 用 cookie 重试 Prometheus 告警 API（上一轮 401 是因为用了 Bearer）")
    say("=" * 72)
    for p in ["/ops/prometheus/api/v1/rules",
              "/ops/prometheus/api/v1/alerts",
              "/ops/prometheus/api/v1/alertmanagers",
              "/ops/prometheus/api/v1/status/flags",
              "/ops/prometheus/api/v1/status/config",
              "/ops/prometheus/api/v1/status/buildinfo"]:
        st, hd, bd = req("GET", BASE + p)
        brief(p.split("/api/v1")[-1], st, hd, bd, 500)

    say("\n" + "=" * 72)
    say("② 抓首页静态资源（宽松正则，含相对路径）")
    say("=" * 72)
    st, hd, bd = req("GET", BASE + "/ops/decision")
    html = bd.decode("utf-8", errors="replace")
    say(f"首页 HTTP {st} len={len(html)}")
    io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_finedecision_index.html",
            "w", encoding="utf-8").write(html)
    res = re.findall(r'["\']([^"\']+\.(?:js|css)(?:\?[^"\']*)?)["\']', html)
    res += re.findall(r'src\s*=\s*([^\s>]+\.js)', html)
    seen, uniq = set(), []
    for u in res:
        if u not in seen:
            seen.add(u)
            uniq.append(u)
    say(f"静态资源 {len(uniq)} 个：")
    for u in uniq[:60]:
        say("    " + u)

    # 首页里内联的 script 也可能带路径
    inline = re.findall(r'"(/[a-zA-Z0-9_\-/]{4,60})"', html)
    hits = sorted({x for x in inline if re.search(r'alert|alarm|warn|notice|noti|rule|monitor', x, re.I)})
    say(f"首页内联路径里含告警关键词的：{hits}")

    say("\n" + "=" * 72)
    say("③ 下载 JS bundle 并搜 API 路径")
    say("=" * 72)
    base_js = []
    for u in uniq:
        if not u.endswith(".js") and ".js?" not in u:
            continue
        full = u if u.startswith("http") else (BASE + "/ops/decision" + ("" if u.startswith("/") else "/") + u)
        st2, hd2, bd2 = req("GET", full, timeout=60)
        if st2 == 200 and len(bd2) > 1000:
            base_js.append((u, bd2.decode("utf-8", errors="replace")))
            say(f"    [OK] {u}  {len(bd2)} bytes")
        else:
            say(f"    [--] {u}  HTTP {st2} len={len(bd2)}")
        if len(base_js) >= 12:
            break

    say("\n" + "=" * 72)
    say("④ 在所有 JS 里搜告警相关 API")
    say("=" * 72)
    pat = re.compile(r'["\'`](/?(?:ops/decision/)?(?:ops|api|alert|alarm)[a-zA-Z0-9_\-/]{2,80})["\'`]')
    bag = {}
    for name, js in base_js:
        for m in pat.finditer(js):
            p = m.group(1)
            bag.setdefault(p, set()).add(name)
    al = {k: v for k, v in bag.items() if re.search(r'alert|alarm|warn|notice|noti|rule|monitor|message|channel', k, re.I)}
    say(f"共发现 {len(bag)} 个候选路径，其中含告警关键词 {len(al)} 个：")
    for k in sorted(al):
        say(f"    {k}    <- {sorted(al[k])[:2]}")
    if not al:
        say("    （无）—— 打印全部含 ops/decision 的路径样例：")
        for k in sorted([x for x in bag if "ops/decision" in x])[:60]:
            say(f"    {k}")

    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    say("\n已写入 " + OUT)


if __name__ == "__main__":
    main()
