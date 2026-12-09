# -*- coding: utf-8 -*-
"""诊断登录为什么失败（结果写 UTF-8 文件，避开 PowerShell 输出问题）"""
import io
import json
import urllib.error
import urllib.request

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_login_diag.txt"
L = []


def say(s=""):
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
JAR = {}


def req(method, url, body=None, timeout=30):
    data = None
    h = {"Cookie": "; ".join(f"{k}={v}" for k, v in JAR.items()),
         "User-Agent": "Mozilla/5.0", "Accept": "*/*"}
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
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return -1, f"{type(e).__name__}: {e}".encode()


try:
    say("=== 测试 1: 原样密码 CHANGE_ME_FINOPS_PASSWORD ===")
    st, bd = req("POST", "http://10.0.0.10/ops/decision/login",
                 body={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"})
    say(f"HTTP {st}")
    say(bd.decode("utf-8", errors="replace")[:500])
    say(f"cookies: {list(JAR.keys())}")

    say("\n=== 测试 2: 检查本机到 FineOps 的网络 ===")
    import socket
    for host, port in [("10.0.0.10", 80), ("10.0.0.10", 443)]:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(5)
        try:
            s.connect((host, port))
            say(f"  {host}:{port} ✅ TCP 可连")
        except Exception as e:
            say(f"  {host}:{port} ❌ {type(e).__name__}: {e}")
        finally:
            s.close()
except Exception as e:
    say(f"!!! 异常: {type(e).__name__}: {e}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
