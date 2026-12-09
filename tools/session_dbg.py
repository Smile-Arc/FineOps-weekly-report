# -*- coding: utf-8 -*-
import io, os, json, importlib.util, traceback

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS, "tools", "session_dbg.txt")
buf = []
def w(*a):
    buf.append(" ".join(str(x) for x in a))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf))

spec = importlib.util.spec_from_file_location("wlr", os.path.join(WS, "weekly_load_report.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

try:
    fo = m.FineOps().login()
    pid = fo.project_id("fanruan260524180643")
    w(f"projectId = {pid}")

    w("")
    w("=== A) 正常调用 ===")
    r = fo.request("GET", m.OPS + "/load/schedule/pressure", headers=fo._auth,
                   cookies={"opsClusterID": pid}, timeout=90)
    w(f"  HTTP {r.status_code} len={len(r.text)} 前120={r.text[:120]}")

    w("")
    w("=== B) 把 token 改坏，直接看原始响应 ===")
    fo.token = "invalid.jwt.token"
    fo.s.cookies.clear()
    r = fo.s.request("GET", m.OPS + "/load/schedule/pressure", headers=fo._auth,
                     cookies={"opsClusterID": pid}, timeout=90)
    w(f"  HTTP {r.status_code} ct={r.headers.get('Content-Type')}")
    w(f"  正文={r.text[:300]}")
    w(f"  _is_auth_fail = {m.FineOps._is_auth_fail(r)}")

    w("")
    w("=== C) 走 request() 包装（应自动重登）===")
    r = fo.request("GET", m.OPS + "/load/schedule/pressure", headers=fo._auth,
                   cookies={"opsClusterID": pid}, timeout=90)
    w(f"  HTTP {r.status_code} len={len(r.text)} 前160={r.text[:160]}")

    w("")
    w("=== D) 再次走完整 schedule_pressure ===")
    fo.token = "invalid.jwt.token"
    fo.s.cookies.clear()
    try:
        w(f"  结果 = {fo.schedule_pressure('fanruan260524180643')}")
    except Exception as ex:
        w(f"  异常 {type(ex).__name__}: {ex}")
except Exception:
    w("FATAL:\n" + traceback.format_exc())
