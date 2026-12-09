# -*- coding: utf-8 -*-
"""
FineOps 日志导出（fanruan.log）—— 生产版
特性：
  · 完整还原前端流程（login → opsClusterID → node → check → compress → poll → download）
  · ★ 下载完整性校验：ZIP 结束标记 PK\x05\x06 + zipfile.testzip()
  · ★ 命中 1GiB 硬限即判定为截断 → 自动对半拆区间重试；单日仍超限则按节点拆
  · 断点续传：manifest.json 记录已完成批次，重跑自动跳过
用法:
  python log_export.py 2026-10-13                      # 单日
  python log_export.py 2026-10-13 2026-10-15           # 区间
  python log_export.py --batch 2026-06-01 2026-10-14 3 # 3 天一批
  python log_export.py --verify                        # 只校验已下载文件
"""
import io, os, re, sys, json, time, struct
import urllib.request, urllib.parse, http.cookiejar, urllib.error, zipfile
import http.cookiejar as cjmod
import datetime as dt

BASE = "http://10.0.0.10"; HOST = "10.0.0.10"
USER, PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
# ★ 保持登录：validity=-2 → 服务端签发 14 天 token（2026-09-25 实测）
#   批量导出要跑 3~4 小时，用 14 天 token 从根上避免 1 小时过期
#   置 0 则回到默认 1 小时路径（本流程仍配有失效自动重登兜底）
VALIDITY = -2
CLUSTER = "fanruan260524180643"
SERVICE = "bi7-web"
LOG_TYPE = "fanruan.log"
TYPE_ENUM = "OPERATION"
STORE = "FILE"

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
# ★ 导出产物直接落到桌面 logs 文件夹
SAVE_DIR = r"C:\Users\Smile_Arc\Desktop\logs"
LOG_OUT = os.path.join(ROOT, "tools", "_log_export.txt")
MANIFEST = os.path.join(SAVE_DIR, "manifest.json")

HARD_LIMIT = 1073741824          # 1 GiB —— 平台硬切点
RISK_LIMIT = 1000 * 1024 * 1024  # >1000MiB 提示风险
EOCD = b"PK\x05\x06"

os.makedirs(SAVE_DIR, exist_ok=True)
L = []
def log(s=""):
    print(s); L.append(str(s))
def flush():
    io.open(LOG_OUT, "w", encoding="utf-8").write("\n".join(L))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0")
cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
TOKEN = [None]
EXP = [0]          # 当前 token 的 exp（epoch 秒），用于提前续期

def add_cookie(name, value, path="/"):
    cj.set_cookie(cjmod.Cookie(0, name, value, None, False, HOST, True, False,
                               path, True, False, None, False, None, None, {}))

def H(extra=None):
    h = {"Authorization": "Bearer " + (TOKEN[0] or ""),
         "X-Requested-With": "XMLHttpRequest", "Referer": BASE + "/ops/decision",
         "Accept": "application/json, text/plain, */*",
         "Transencryptlevel": "1", "User-Agent": UA}
    if extra: h.update(extra)
    return h

def _open(method, path, body, extra, timeout):
    try:
        r = OP.open(urllib.request.Request(BASE + path, data=body, headers=H(extra),
                                           method=method), timeout=timeout)
        return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()
    except Exception as e:
        return -1, {}, ("%s: %s" % (type(e).__name__, e)).encode()

# ---------------------------------------------------------------- 会话失效检测 / 自动续登
# ★ 两重保障：
#   ① 登录用 validity=-2 拿 14 天 token（从根上避免 1 小时过期）
#   ② 仍保留失效自动重登，覆盖「改了 VALIDITY=0」「服务器重启」「会话被踢」等场景
# ⚠ 失效响应是 HTTP 200 + {"errorCode":"21300001","errorMsg":"Decision Server timeout!"}
#   （坏 token）；缺 opsClusterID cookie 则是 400 + "...do not exist"。
#   铁律：ops 接口**带 token 却返回 errorCode** 即视为失效 → 重登重试一次。
def is_auth_fail(st, body):
    if st == 401:
        return True
    if st not in (200, 400, -1):
        return False
    try:
        txt = body[:900].decode("utf-8", "replace")
    except Exception:
        return False
    if '"errorCode"' in txt:                     # 覆盖 21300001 / 21300019 等全部错误码
        return True
    if "cannot get token" in txt:
        return True
    if "opsClusterId parameters and cookie do not exist" in txt:
        return True
    return False

_RELOGGING = [False]

def relogin(reason=""):
    if _RELOGGING[0]:
        log("  [会话] 已在重登中，跳过嵌套调用")
        return False
    _RELOGGING[0] = True
    try:
        log("  [会话] 检测到失效%s → 重新登录 ..." % ((" (%s)" % reason) if reason else ""))
        TOKEN[0] = None
        try:
            cj.clear()
        except Exception:
            pass
        for attempt in range(3):
            try:
                login()
                log("  [会话] ✓ 已恢复")
                return True
            except Exception as e:
                log("  [会话] 重登失败(%d/3): %s" % (attempt + 1, e))
                time.sleep(5)
        return False
    finally:
        _RELOGGING[0] = False

def call(method, path, body=None, ctype=None, timeout=1800, _retry=True):
    # 主动到期检查：剩余 < 5 分钟就提前续期（防长任务跑到过期）
    if EXP[0] and time.time() > EXP[0] - 300:
        relogin("token 临近过期")
    extra = {"Content-Type": ctype, "Origin": BASE} if ctype else None
    st, hd, bd = _open(method, path, body, extra, timeout)
    if _retry and is_auth_fail(st, bd):
        if relogin("HTTP %s" % st):
            st, hd, bd = _open(method, path, body, extra, timeout)
    return st, hd, bd

def jpost(path, obj, timeout=600, _retry=True):
    st, hd, bd = call("POST", path, json.dumps(obj, ensure_ascii=False).encode(),
                      "application/json", timeout, _retry)
    return st, hd, bd

def jb(b):
    try: return json.loads(b.decode("utf-8", "replace"))
    except Exception: return None

# ---------------------------------------------------------------- 完整性判定
def check_zip(path):
    """返回 (ok, 原因, 条目数, 字节数)"""
    sz = os.path.getsize(path)
    if sz >= HARD_LIMIT:
        return False, "达到 1GiB 硬限(%d)，必然截断" % HARD_LIMIT, 0, sz
    with io.open(path, "rb") as f:
        f.seek(max(0, sz - 66000)); tail = f.read()
    if EOCD not in tail:
        return False, "缺少 ZIP 结束标记 PK\\x05\\x06（截断）", 0, sz
    try:
        z = zipfile.ZipFile(path)
        n = len(z.namelist())
        bad = z.testzip()
        if bad is not None:
            return False, "条目校验失败: %s" % bad, n, sz
        return True, "OK", n, sz
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, e), 0, sz

# ---------------------------------------------------------------- 会话
def login():
    if TOKEN[0]: return
    body = {"username": USER, "password": PWD}
    if VALIDITY:                      # ★ validity=-2 → 14 天 token
        body["validity"] = VALIDITY
    b = json.dumps(body).encode()
    r = OP.open(urllib.request.Request(BASE + "/ops/decision/login", data=b,
               headers={"Content-Type": "application/json"}), timeout=30)
    j = json.loads(r.read().decode("utf-8", "replace"))
    TOKEN[0] = j["data"]["accessToken"]
    # 解析 JWT exp，确认实际有效期
    import base64
    p = json.loads(base64.urlsafe_b64decode(TOKEN[0].split(".")[1] + "==").decode())
    ttl = p.get("exp", 0) - p.get("iat", 0)
    EXP[0] = p.get("exp", 0)
    # ⚠ 这里必须用 _open 而非 call，否则失败时会递归触发 relogin → login
    st, hd, bd = _open("GET", "/ops/decision/ops/config/clusters", None, None, 60)
    pid = next((it["projectId"] for it in (jb(bd) or {}).get("data", [])
                if it.get("containerNamePrefix") == CLUSTER), None)
    if not pid:
        raise RuntimeError("未找到集群 %s (HTTP %s)" % (CLUSTER, st))
    add_cookie("opsClusterID", pid)
    log("[会话] 登录成功 validity=%s  token TTL=%d 秒(%.2f 天)  opsClusterID=%s" % (
        VALIDITY, ttl, ttl / 86400.0, pid))

# ---------------------------------------------------------------- 采集一次
def fetch(S, E, nodes, tag):
    """发起压缩+下载，返回 (ok, 原因, 字节, 落盘路径或None)"""
    payload = {"start": S, "end": E, "type": TYPE_ENUM,
               "logInfo": {"type": TYPE_ENUM, "store": STORE},
               "serviceNodes": [{"service": SERVICE, "type": None, "serviceLogType": None,
                                 "nodes": nodes, "logType": [LOG_TYPE], "extra": False}]}
    st, hd, b = jpost("/ops/decision/ops/log/compress/fanruanlog", payload)
    TASK = (jb(b) or {}).get("data")
    if not TASK:
        return False, "发起压缩失败 HTTP %s %s" % (st, b.decode("utf-8", "replace")[:160]), 0, None
    t0, last = time.time(), None
    while time.time() - t0 < 2400:
        st, hd, b = call("GET", "/ops/decision/ops/log/compress/fanruanlog/status?id="
                         + urllib.parse.quote(TASK), timeout=120)
        s = ((jb(b) or {}).get("data") or {}).get("status")
        if s != last:
            log("      [%6.1fs] %s" % (time.time() - t0, s)); last = s; flush()
        if s in ("SUCCESS", "FAIL", "FAILED", "ERROR"): break
        time.sleep(2)
    if last != "SUCCESS":
        return False, "压缩终态 %s" % last, 0, None

    form = urllib.parse.urlencode({"id": TASK, "type": TYPE_ENUM, "store": STORE}).encode()
    st, hd, b = call("POST", "/ops/decision/ops/log/download/fanruanlog", body=form,
                     ctype="application/x-www-form-urlencoded", timeout=3600)
    if st != 200 or len(b) < 500:
        return False, "下载 HTTP %s %s" % (st, b.decode("utf-8", "replace")[:160]), len(b), None
    tmp = os.path.join(SAVE_DIR, "_tmp_%s.zip" % tag)
    io.open(tmp, "wb").write(b)
    ok, why, n, sz = check_zip(tmp)
    log("      下载 %d 字节 = %.1f MiB  完整性=%s (%s)" % (sz, sz / 1048576.0, "OK" if ok else "FAIL", why))
    if ok:
        return True, why, sz, tmp
    os.remove(tmp)
    return False, why, sz, None

# ---------------------------------------------------------------- 区间导出（含拆包）
def export_range(d0, d1, depth=0, nodes=None):
    """d0/d1: date。返回 list[(start,end,path,size)]"""
    S, E = "%s 00:00:00" % d0.isoformat(), "%s 23:59:59" % d1.isoformat()
    pad = "  " * depth
    log("\n%s▶ 尝试 %s ~ %s" % (pad, d0.isoformat(), d1.isoformat()))
    if nodes is None:
        st, hd, b = jpost("/ops/decision/ops/log/node",
                          {"start": S, "end": E, "type": TYPE_ENUM,
                           "logInfo": {"type": TYPE_ENUM, "store": STORE}})
        j = jb(b)
        web = next((x for x in (j or {}).get("data", []) if x.get("service") == SERVICE), None)
        if not web:
            log("%s  ✗ 未找到服务 %s" % (pad, SERVICE)); return []
        nodes = web["nodes"]
    log("%s  节点: %s" % (pad, [n["name"] for n in nodes]))

    tag = "%s_%s" % (d0.isoformat(), d1.isoformat())
    ok, why, sz, tmp = fetch(S, E, nodes, tag)
    if ok:
        fn = "fanruanlog_%s_%s.zip" % (d0.isoformat(), d1.isoformat())
        fp = os.path.join(SAVE_DIR, fn)
        if os.path.exists(fp): os.remove(fp)
        os.replace(tmp, fp)
        log("%s  ✓ 完成 %s  (%.1f MiB)" % (pad, fp, sz / 1048576.0))
        return [(d0.isoformat(), d1.isoformat(), fp, sz)]

    log("%s  ✗ 判定为不完整/截断: %s" % (pad, why))
    # 拆分策略
    if d0 < d1:
        mid = d0 + (d1 - d0) // 2
        log("%s  → 对半拆: %s~%s | %s~%s" % (pad, d0, mid, mid + dt.timedelta(days=1), d1))
        out = export_range(d0, mid, depth + 1, nodes)
        out += export_range(mid + dt.timedelta(days=1), d1, depth + 1, nodes)
        return out
    # 单日仍超限 → 按节点逐个导出
    if len(nodes) > 1:
        log("%s  → 单日超限，按节点拆分（%d 个）" % (pad, len(nodes)))
        out = []
        for n in nodes:
            log("%s    节点 %s" % (pad, n["name"]))
            out += export_range(d0, d0, depth + 1, [n])
        return out
    log("%s  ✗ 单节点单日仍失败，放弃该日" % pad)
    return []

# ---------------------------------------------------------------- manifest
def load_manifest():
    if os.path.exists(MANIFEST):
        try: return json.load(io.open(MANIFEST, encoding="utf-8"))
        except Exception: pass
    return {"batches": []}

def save_manifest(m):
    io.open(MANIFEST, "w", encoding="utf-8").write(json.dumps(m, ensure_ascii=False, indent=2))

# ---------------------------------------------------------------- 主流程
def main():
    a = sys.argv[1:]
    d = lambda s: dt.datetime.strptime(s, "%Y-%m-%d").date()
    t0 = time.time()
    log("=" * 100)
    log("FineOps 日志导出（%s / %s）  %s" % (CLUSTER, LOG_TYPE, dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    log("平台硬限: %d 字节 (1 GiB)；下载命中该值即判截断并自动拆包" % HARD_LIMIT)
    log("=" * 100)

    if a and a[0] == "--probe-auth":
        login()
        def probe(tag):
            st, hd, b = call("GET", "/ops/decision/ops/log/operation")
            txt = b.decode("utf-8", "replace")
            ok = st == 200 and '"data"' in txt
            log("  %-22s HTTP %-4s len=%-6d %s" % (tag, st, len(b), "✓ 通过" if ok else "✗ 失败"))
            log("      body: %s" % txt[:150].replace("\n", " "))
            return ok

        log("\n[自检1] 正常调用")
        r1 = probe("正常")
        log("\n[自检2] token 改为非法值（清 cookie 后 token 才起作用）")
        TOKEN[0] = "INVALID.TOKEN.FOR.TEST"
        r2 = probe("token非法")
        log("\n[自检3] 清空全部 cookie（opsClusterID/ops_auth_token 全丢）")
        cj.clear()
        r3 = probe("cookie清空")
        log("\n[自检4] token 与 cookie 同时失效")
        TOKEN[0] = "INVALID.2"
        r4 = probe("全失效")
        log("\n[自检结论] %s" % ("全部通过，可安全跑长任务" if all([r1, r2, r3, r4])
                              else "存在未恢复场景: %s" % [r1, r2, r3, r4]))
        flush(); return

    if a and a[0] == "--verify":
        for f in sorted(os.listdir(SAVE_DIR)):
            if f.endswith(".zip"):
                p = os.path.join(SAVE_DIR, f)
                ok, why, n, sz = check_zip(p)
                log("  %-52s %9.1f MiB  %-4s %s" % (f, sz / 1048576.0, "OK" if ok else "FAIL", why))
        flush(); return

    login()
    man = load_manifest()
    # ⚠ 只有「manifest 有记录 **且文件确实还在**」才算已完成
    #   （曾因外部删除文件而 manifest 仍记着 → 该窗口被跳过 → 交付缺 2 天）
    done = set()
    for b in man["batches"]:
        f = b.get("file") or ""
        if f and os.path.exists(f):
            done.add(b["start"] + "~" + b["end"])
        elif f:
            log("  [manifest] 记录存在但文件已丢失，将重新导出: %s ~ %s" % (b["start"], b["end"]))
    all_out = []

    if a and a[0] == "--batch":
        s, e, step = d(a[1]), d(a[2]), int(a[3])
        cur = s
        while cur <= e:
            stop = min(cur + dt.timedelta(days=step - 1), e)
            key = cur.isoformat() + "~" + stop.isoformat()
            if key in done:
                log("\n⏩ 跳过已完成: %s" % key)
            else:
                for r in export_range(cur, stop):
                    man["batches"].append({"start": r[0], "end": r[1], "file": r[2], "size": r[3]})
                    all_out.append(r)
                save_manifest(man)
            cur = stop + dt.timedelta(days=1)
    elif len(a) >= 2:
        for r in export_range(d(a[0]), d(a[1])):
            man["batches"].append({"start": r[0], "end": r[1], "file": r[2], "size": r[3]})
            all_out.append(r); save_manifest(man)
    elif len(a) == 1:
        for r in export_range(d(a[0]), d(a[0])):
            man["batches"].append({"start": r[0], "end": r[1], "file": r[2], "size": r[3]})
            all_out.append(r); save_manifest(man)
    else:
        log("用法: log_export.py <date> [end] | --batch <start> <end> <days> | --verify")

    log("\n" + "=" * 100)
    log("【本次产出 %d 个文件】" % len(all_out))
    tot = 0
    for s1, e1, fp, sz in all_out:
        log("  %s ~ %s  %8.1f MiB  %s" % (s1, e1, sz / 1048576.0, os.path.basename(fp)))
        tot += sz
    log("  合计 %.2f GiB" % (tot / 1073741824.0))
    log("总耗时 %.1f 秒" % (time.time() - t0))
    flush()

main()
