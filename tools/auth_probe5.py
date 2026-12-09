# -*- coding: utf-8 -*-
"""挖 DecCst.Cookie 常量 + /token/refresh 机制（本地已保存 JS，只读）"""
import io, re, json, os

D = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools"
IN = os.path.join(D, "_auth_probe5.txt")
L = []
def log(s=""): print(s); L.append(str(s))

FILES = {"login.ops.js": os.path.join(D, "_js_login.ops.js"),
         "login.min.js": os.path.join(D, "_js_login.min.js")}
js = {}
for name, p in FILES.items():
    if os.path.exists(p):
        js[name] = io.open(p, encoding="utf-8", errors="replace").read()

log("=" * 96)
log("【① DecCst.Cookie 常量定义】")
log("=" * 96)
for name, body in js.items():
    log("\n--- %s ---" % name)
    # 找 Cookie: { ... } 定义块
    for m in re.finditer(r"Cookie\s*[:=]\s*\{", body):
        a = m.end(); depth = 1; i = a
        while i < len(body) and depth > 0:
            if body[i] == "{": depth += 1
            elif body[i] == "}": depth -= 1
            i += 1
        block = body[a:i - 1]
        log("  Cookie 块 (%d 字):" % len(block))
        log("  " + block[:900].replace("\n", " "))
        break
    # 单独抓各常量
    for k in ("REMEMBER_PASSWORD", "REMEMBER_DAY", "VALIDITY_NOW", "REMEMBER_LOGIN",
              "TOKEN", "TOKEN_FRESH_TIME", "LOGIN", "USERNAME"):
        for m in re.finditer(re.escape(k) + r"\s*[:=]\s*([^,;}\n]{1,60})", body):
            v = m.group(1).strip()
            if v and not v.startswith("function"):
                log("    %-20s = %s" % (k, v[:60]))
                break

log("\n" + "=" * 96)
log("【② getLoginTimeout / loginTimeout 逻辑（决定前端何时踢出）】")
log("=" * 96)
for name, body in js.items():
    for m in re.finditer(r"getLoginTimeout", body):
        seg = body[max(0, m.start() - 100):m.start() + 400].replace("\n", " ")
        log("\n--- %s @%d ---" % (name, m.start()))
        log("  %s" % seg[:500])
        break

log("\n" + "=" * 96)
log("【③ /token/refresh 机制（保持登录的核心）】")
log("=" * 96)
for name, body in js.items():
    for m in re.finditer(r"token/refresh|refreshToken|TOKEN_FRESH_TIME", body):
        a = max(0, m.start() - 250); b = min(len(body), m.end() + 500)
        seg = body[a:b].replace("\n", " ")
        log("\n--- %s @%d [%s] ---" % (name, m.start(), m.group(0)))
        log("  %s" % seg[:760])

log("\n" + "=" * 96)
log("【④ 登录请求实际发送的参数字典】")
log("=" * 96)
for name, body in js.items():
    for pat in (r'login\s*:\s*function\s*\([^)]*\)\s*\{', r'requestPost\(\s*["\'](?:/login|login)["\']'):
        for m in re.finditer(pat, body):
            a = m.start(); b = min(len(body), m.end() + 900)
            log("\n--- %s @%d ---" % (name, a))
            log("  %s" % body[a:b].replace("\n", " ")[:900])
            break

io.open(IN, "w", encoding="utf-8").write("\n".join(L))
log("\n已写出: %s" % IN)
