# -*- coding: utf-8 -*-
"""验证：token/cookie 有效期 + 会话失效自动重登"""
import io, os, base64, json, datetime, importlib.util, traceback

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS, "tools", "session_test.txt")
buf = []
def w(*a):
    buf.append(" ".join(str(x) for x in a))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf))

spec = importlib.util.spec_from_file_location("wlr", os.path.join(WS, "weekly_load_report.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

def jwt_info(tok):
    p = tok.split(".")[1]
    p += "=" * (-len(p) % 4)
    d = json.loads(base64.urlsafe_b64decode(p))
    iat, exp = d.get("iat"), d.get("exp")
    return d, (exp - iat) if (iat and exp) else None, datetime.datetime.fromtimestamp(exp) if exp else None

try:
    fo = m.FineOps().login()
    w("=== 1) 登录凭证有效期 ===")
    info, ttl, expdt = jwt_info(fo.token)
    w(f"  accessToken: sub={info.get('sub')} iss={info.get('iss')}")
    w(f"  有效期 = {ttl} 秒 ({ttl/60:.0f} 分钟)，到期时刻 {expdt}")
    w(f"  cookies: {list(fo.s.cookies.keys())}")
    for c in fo.s.cookies:
        e = c.expires
        w(f"    {c.name:<22} path={c.path:<6} expires={datetime.datetime.fromtimestamp(e) if e else '会话级'}")

    w("")
    w("=== 2) 正常调用 Prometheus ===")
    r = fo.q("up")
    w(f"  ok, 返回 {len(r)} 条")

    w("")
    w("=== 3) 模拟 cookie 过期（清空 cookie，保留 token）===")
    fo.s.cookies.clear()
    try:
        r = fo.q("up")
        w(f"  自动恢复成功，返回 {len(r)} 条；cookies 已重建: {list(fo.s.cookies.keys())}")
    except Exception as ex:
        w(f"  失败: {type(ex).__name__}: {ex}")

    w("")
    w("=== 4) 模拟 token 过期（清空 cookie + token）===")
    fo.s.cookies.clear(); fo.token = None
    try:
        r = fo.q("up")
        w(f"  自动恢复成功，返回 {len(r)} 条")
    except Exception as ex:
        w(f"  失败: {type(ex).__name__}: {ex}")

    w("")
    w("=== 5) 模拟调度压力接口 token 失效 ===")
    fo.s.cookies.clear(); fo.token = "invalid.jwt.token"
    try:
        mx, n, t0, t1 = fo.schedule_pressure("fanruan260524180643")
        w(f"  自动恢复成功，24h 峰值={mx}% ({n} 点)")
    except Exception as ex:
        w(f"  失败: {type(ex).__name__}: {ex}")

    w("")
    w("=== 6) 确认脚本不落盘保存任何凭证 ===")
    for fn in ("weekly_load_report.py",):
        txt = io.open(os.path.join(WS, fn), encoding="utf-8").read()
        w(f"  {fn}: 出现 'cookies.txt'? {'cookies.txt' in txt}")
        w(f"  {fn}: 是否用 MozillaCookieJar/LWPCookieJar 持久化? "
          f"{'MozillaCookieJar' in txt or 'LWPCookieJar' in txt}")
        w(f"  {fn}: 硬编码 cookie 字样? {'ops_auth_token' in txt}")
except Exception:
    w("FATAL:\n" + traceback.format_exc())
