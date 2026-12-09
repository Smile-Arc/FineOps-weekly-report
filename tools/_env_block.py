# -*- coding: utf-8 -*-
"""被 apply_env_block.py 插入的 aTrust 定位 + 环境检查代码块"""

BLOCK_C = r'''
# ============================== aTrust 定位（快捷方式 → 注册表 → 常见目录） ==============================
def _ps_run(script, timeout=60):
    """跑一段 PowerShell，返回 stdout（失败返回空串）"""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                           capture_output=True, timeout=timeout)
        return (r.stdout or b"").decode("gbk", errors="replace").strip()
    except Exception as e:
        log(f"[警告] PowerShell 执行失败: {e}")
        return ""


def _resolve_lnk(path):
    """解析 .lnk 的目标程序与参数，返回 (target, args)"""
    if not path or not os.path.isfile(path):
        return "", ""
    ps = ("$ws = New-Object -ComObject WScript.Shell; "
          "$s = $ws.CreateShortcut(" + "'" + path.replace("'", "''") + "'); "
          "Write-Output ($s.TargetPath + \"`n\" + $s.Arguments)")
    out = _ps_run(ps, timeout=40)
    if not out:
        return "", ""
    parts = out.splitlines()
    return (parts[0].strip() if parts else ""), (parts[1].strip() if len(parts) > 1 else "")


def _exe_from_text(text):
    """从一段文本（命令行/参数）里抠出 exe 路径"""
    if not text:
        return ""
    for m in re.finditer(r'([A-Za-z]:\\[^"<>|?*\r\n]+?\.exe)', str(text), re.I):
        p = m.group(1).strip().strip('"')
        if os.path.isfile(p):
            return p
    return ""


def _desktop_dirs():
    ds = [_desktop()]
    pub = os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop")
    if os.path.isdir(pub) and pub not in ds:
        ds.append(pub)
    return ds


def _atrust_desktop_lnks():
    """桌面（含公共桌面）上名字像 aTrust 的快捷方式"""
    out = []
    for d in _desktop_dirs():
        try:
            for f in os.listdir(d):
                if f.lower().endswith(".lnk") and re.search(r"atrust|sangfor|深信服", f, re.I):
                    out.append(os.path.join(d, f))
        except Exception:
            pass
    return out


def _reg_atrust_texts():
    """注册表已安装程序里与 aTrust 相关的 路径/图标/卸载串"""
    try:
        import winreg
    except Exception:
        return []
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    out = []
    for root, sub in roots:
        try:
            key = winreg.OpenKey(root, sub)
        except OSError:
            continue
        try:
            n = winreg.QueryInfoKey(key)[0]
        except OSError:
            continue
        for i in range(n):
            try:
                sk = winreg.OpenKey(key, winreg.EnumKey(key, i))
            except OSError:
                continue

            def q(name):
                try:
                    return str(winreg.QueryValueEx(sk, name)[0] or "")
                except OSError:
                    return ""
            disp = q("DisplayName")
            if not re.search(r"atrust|sangfor|深信服", disp, re.I):
                continue
            for v in ("InstallLocation", "DisplayIcon", "UninstallString", "DisplayVersion",
                      "Publisher"):
                val = q(v)
                if val:
                    out.append(val)
    return out


def _scan_for_exe(name, roots, max_depth=3):
    """在给定根目录下有界深度查找 exe（秒级，不做全盘扫描）"""
    hits = []
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        base = root.rstrip("\\").count("\\")
        for dirpath, dirnames, filenames in os.walk(root):
            if dirpath.count("\\") - base > max_depth:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames if not d.startswith("$")]
            for fn in filenames:
                if fn.lower() == name.lower():
                    hits.append(os.path.join(dirpath, fn))
        if hits:
            break
    return hits


def find_atrust(cfg=None, save=True):
    """找一个能拉起 aTrust 的可执行程序；返回 (路径, 来源说明)"""
    cfg = cfg or {}
    cur = (cfg.get("atrust_exe") or "").strip()
    if cur and os.path.exists(cur):
        return cur, "已保存的配置"

    # ① 桌面快捷方式
    for lnk in _atrust_desktop_lnks():
        tgt, args = _resolve_lnk(lnk)
        cand = _exe_from_text(tgt) or _exe_from_text(args)
        if cand:
            if save:
                _remember_atrust(cand)
            return cand, f"桌面快捷方式（{os.path.basename(lnk)}）"

    # ② 注册表已安装程序
    for txt in _reg_atrust_texts():
        cand = _exe_from_text(txt)
        if cand:
            if save:
                _remember_atrust(cand)
            return cand, "注册表已安装程序"
        # InstallLocation 目录下找常见名字
        d = txt.strip().strip('"')
        if os.path.isdir(d):
            for nm in ("aTrustTray.exe", "aTrust.exe"):
                p = os.path.join(d, nm)
                if os.path.isfile(p):
                    if save:
                        _remember_atrust(p)
                    return p, "注册表安装目录"

    # ③ 常见安装目录
    roots = [os.environ.get("ProgramFiles", r"C:\Program Files"),
             os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
             os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramData", ""),
             os.environ.get("APPDATA", "")]
    for nm in ("aTrustTray.exe", "aTrust.exe"):
        hits = _scan_for_exe(nm, roots, max_depth=3)
        if hits:
            if save:
                _remember_atrust(hits[0])
            return hits[0], "常见安装目录扫描"
    return "", "未找到（可手动点「浏览…」指定）"


def _remember_atrust(path):
    try:
        c = load_config()
        c["atrust_exe"] = path
        save_config(c)
    except Exception as e:
        log(f"[警告] 保存 aTrust 路径失败: {e}")


# ============================== 环境检查（网络 + 飞书登录态） ==============================
def _http_probe(url, timeout=8):
    """探活：能连上就算可达（HTTP 4xx/5xx 也算可达）"""
    try:
        with _no_proxy_opener().open(url, timeout=timeout) as r:
            return True, f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return True, f"HTTP {e.code}"
    except Exception as e:
        return False, str(e)


def env_check_network(cfg, allow_atrust=True):
    """内网 FineOps 可达性；不可达时尝试拉起 aTrust 并重试"""
    host = (cfg.get("host") or "http://10.0.0.10").rstrip("/")
    ok, info = _http_probe(f"{host}/ops/decision/login", timeout=8)
    if ok:
        return True, f"内网可达（{info}）"
    log(f"[环境检查] 内网不可达（{info}）")
    if not allow_atrust:
        return False, f"内网不可达：{info}"
    path, how = find_atrust(cfg)
    if not path:
        return False, f"内网不可达，且未找到 aTrust（{how}）"
    log(f"[环境检查] 用 {how} 的 aTrust 拉起：{path}")
    if not _launch_atrust(path):
        return False, "内网不可达，且 aTrust 启动失败"
    wait_s = int(cfg.get("atrust_wait") or 20)
    deadline = time.time() + max(5, wait_s)
    while time.time() < deadline:
        time.sleep(3)
        ok2, info2 = _http_probe(f"{host}/ops/decision/login", timeout=6)
        if ok2:
            return True, f"拉起 aTrust 后内网可达（{info2}）"
    return False, f"拉起 aTrust 后 {wait_s}s 内仍不可达"


def _first_task_url(cfg):
    for t in load_tasks(cfg):
        if t.get("base_url"):
            return t["base_url"]
    return (cfg.get("feishu_base_url") or "").strip()


def _edge_launch(cfg, url, minimized=True):
    """拉起专属浏览器；默认最小化+移出屏幕，避免干扰用户"""
    web = cfg.get("feishu_web") or {}
    port = int(web.get("port") or FEISHU_WEB_PORT)
    profile = web.get("profile") or FEISHU_WEB_PROFILE
    fe = FeishuWeb(web)
    if fe._cdp_alive():
        return "reuse"
    os.makedirs(profile, exist_ok=True)
    edge = fe._edge_exe()
    args = [edge, f"--user-data-dir={profile}", f"--remote-debugging-port={port}",
            "--no-first-run", "--no-default-browser-check"]
    if minimized:
        args += ["--start-minimized", "--window-position=-32000,-32000",
                 "--window-size=1280,860"]
    args.append(url)
    subprocess.Popen(args, creationflags=0x00000008 | 0x00000200, close_fds=True)
    return "launched"


def _browser_cmd(port, calls):
    """向浏览器级 CDP 端点发若干命令"""
    try:
        with _no_proxy_opener().open(f"http://127.0.0.1:{port}/json/version", timeout=5) as r:
            burl = json.loads(r.read().decode())["webSocketDebuggerUrl"]
        rest = burl.split("://", 1)[1]
        host, _, path = rest.partition("/")
        h, _, p = host.partition(":")
        ws = _WSClient(h, int(p or 80), "/" + path)
        out = []
        for i, (method, params) in enumerate(calls, start=1):
            ws.send_json({"id": i, "method": method, "params": params})
            deadline = time.time() + 8
            while time.time() < deadline:
                try:
                    m = ws.recv_message(timeout=3)
                except Exception:
                    break
                if m.get("id") == i:
                    out.append(m.get("result", {}))
                    break
        ws.close()
        return out
    except Exception as e:
        log(f"[环境检查] 浏览器窗口操作失败：{e}")
        return []


def show_edge_window(cfg, bring_to_front=True):
    """把专属浏览器窗口恢复到屏幕内（restore + 前置）"""
    web = cfg.get("feishu_web") or {}
    port = int(web.get("port") or FEISHU_WEB_PORT)
    try:
        with _no_proxy_opener().open(f"http://127.0.0.1:{port}/json", timeout=5) as r:
            tabs = json.loads(r.read().decode())
    except Exception:
        return False
    tgt = next((t for t in tabs if t.get("type") == "page" and "feishu" in t.get("url", "")), None)
    if not tgt:
        return False
    res = _browser_cmd(port, [("Browser.getWindowForTarget", {"targetId": tgt["id"]})])
    wid = (res[0] if res else {}).get("windowId")
    if not wid:
        return False
    bounds = {"left": 80, "top": 60, "width": 1280, "height": 860}
    if bring_to_front:
        bounds["windowState"] = "normal"
    _browser_cmd(port, [("Browser.setWindowBounds", {"windowId": wid, "bounds": bounds})])
    return True


def env_check_feishu(cfg, popup_if_logged_out=True, need=False):
    """飞书登录态检查。返回 (state, msg)：ok / logged_out / unavailable
    · 登录态正常 → 绝不置顶（窗口保持最小化）
    · 未登录 → 把窗口恢复到屏幕并置顶，提醒扫码
    """
    url = _first_task_url(cfg)
    if not url:
        return "unavailable", "没有配置飞书表格链接"
    web = cfg.get("feishu_web") or {}
    port = int(web.get("port") or FEISHU_WEB_PORT)
    fe = FeishuWeb(web)
    launched = False
    if not fe._cdp_alive():
        _edge_launch(cfg, url, minimized=True)
        launched = True
        for _ in range(25):
            time.sleep(1)
            if fe._cdp_alive():
                break
    try:
        fe.connect(url)
    except Exception as e:
        return "unavailable", f"浏览器/CDP 不可用：{e}"
    try:
        url_now = str(fe.page.js("location.href") or "")
    except Exception:
        url_now = ""
    logged_out = ("accounts.feishu.cn" in url_now) or ("/login" in url_now)
    if not logged_out:
        try:
            fe.wait_params(timeout=25)
        except Exception as e:
            logged_out = True
            url_now = url_now or str(e)
    if logged_out:
        if popup_if_logged_out:
            show_edge_window(cfg, bring_to_front=True)
            return "logged_out", ("飞书登录态已失效 → 已把浏览器窗口置顶，请扫码登录"
                                  f"（当前页 {url_now[:60]}）")
        return "logged_out", f"飞书登录态已失效（当前页 {url_now[:60]}）"
    msg = f"飞书登录态正常（member_id={fe.member_id}，{len(fe.revs)} 张表版本已知）"
    if launched:
        msg += "；浏览器已在后台最小化启动"
    return "ok", msg


def env_check(cfg, allow_atrust=True, popup_if_logged_out=True, need_feishu=True):
    """环境检查：①内网/网络 ②飞书登录态。返回 dict（供 GUI/日志使用）"""
    out = {}
    t0 = time.time()
    ok, msg = env_check_network(cfg, allow_atrust=allow_atrust)
    out["network"] = {"ok": ok, "msg": msg}
    log(f"[环境检查] 网络：{'✅' if ok else '❌'} {msg}")
    if need_feishu:
        state, fmsg = env_check_feishu(cfg, popup_if_logged_out=popup_if_logged_out)
        out["feishu"] = {"ok": state == "ok", "state": state, "msg": fmsg}
        log(f"[环境检查] 飞书：{'✅' if state == 'ok' else ('⚠' if state == 'logged_out' else '❌')} {fmsg}")
    out["seconds"] = round(time.time() - t0, 1)
    log(f"[环境检查] 完成，用时 {out['seconds']}s")
    return out
'''
