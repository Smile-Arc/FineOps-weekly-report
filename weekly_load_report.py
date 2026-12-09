# -*- coding: utf-8 -*-
"""
FineOps 运维周报「负载情况」自动填写工具（GUI 版）

数据源（3 套，全部走 FineOps 登录后的会话）：
  1) FineOps 内置 Prometheus   /ops/prometheus/api/v1/query      —— 服务器、应用各项指标
  2) SkyWalking 链路聚合        /skywalking_oap/query/metrics/...  —— 并发用户峰值(service_user_count)
  3) FineOps 运维平台原生接口    /ops/decision/ops/...             —— 调度压力

只用标准库 + openpyxl（HTTP 走 urllib，不依赖 requests），便于打包成单文件 exe。

运行模式：
  无参数            → 图形界面
  --autostart       → 开机自启动的静默采集（读配置）
  其余参数          → 命令行模式（--src/--out/--start/--end/--dry-run ...）
"""
from __future__ import annotations

import argparse
import ctypes
import base64
import gzip
import datetime as dt
import io
import json
import os
import re
import random
import socket
import struct
import uuid
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar

try:
    from openpyxl import load_workbook
    from openpyxl.styles import PatternFill
except ImportError:
    load_workbook = None
    PatternFill = None

try:                                    # 仅 GUI 需要；无 tkinter 的环境（沙箱 CLI）可缺省
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog, scrolledtext
    _TK_OK = True
except Exception:
    _TK_OK = False


# ============================== 常量 / 配置 ==============================
DEFAULT_CONFIG = {
    "host": os.environ.get("FINOPS_HOST", "http://10.0.0.10"),
    "username": os.environ.get("FINOPS_USERNAME", "admin"),
    "password": os.environ.get("FINOPS_PASSWORD", ""),
    "conc_limit_bi": 300,
    "conc_limit_fr": 200,
    "cpu_window": "5m",
    "gc_percentile": 0.99,
    "atrust_exe": "",
    "atrust_wait": 20,
    "autostart_enabled": False,
    "morning_start": "07:00",
    "morning_end": "10:00",
    "boot_delay_min": 10,
    "feishu_enable": False,
    "feishu_dry_run": False,
    "feishu_tasks": [],                 # 飞书填报任务（⑥ 区块里添加/编辑）
    "feishu_base_url": ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
                        "?table=tblbt94FOkP4EXAC&view=vew0iTB998"),
    "feishu_web": {
        "port": 9333,
        "tables": {
            "BI": {"base_url": ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
                                "?table=tblbt94FOkP4EXAC&view=vew0iTB998"),
                   "table_name": "帆软BI", "view_id": "vew0iTB998",
                   "date_fld": "", "content_fld": "", "result_fld": "", "pressure_opt": ""},
            "FR": {"base_url": ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
                                "?table=tblNNgmytPgk2OFD&view=vew0iTB998"),
                   "table_name": "帆软Report", "view_id": "vew0iTB998",
                   "date_fld": "", "content_fld": "", "result_fld": "", "pressure_opt": ""},
        },
    },
}

TASK_NAME = "FineOps周报填报-自动采集"
YELLOW_HEX = "FFFFFF00"
STEP = "5m"
CPU_WINDOW = "5m"
GC_PCT = 0.99

ENVS = {
    "BI": {"app": "FineBI XC正式环境", "job": "fanruan260524180643",
           "group": "fanruan260524180643", "conc_limit": 300},
    "FR": {"app": "FineReport XC正式环境", "job": "fanruan260524174632",
           "group": "fanruan260524174632", "conc_limit": 200},
}
SERVER_ENV = {
    "10.136.13.183": "BI", "10.136.13.138": "BI", "10.136.13.10": "BI", "10.136.13.160": "BI",
    "10.136.13.21": "FR", "10.136.13.184": "FR", "10.136.13.80": "FR",
}

CONFIG = dict(DEFAULT_CONFIG)


def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


CONFIG_FILE = os.path.join(app_dir(), "config.json")
THRESH_FILE = os.path.join(app_dir(), "thresholds.json")
PRESSURE_FILE = os.path.join(app_dir(), "pressure_store.json")
USERCNT_FILE = os.path.join(app_dir(), "user_count_store.json")
LOG_FILE = os.path.join(app_dir(), "run.log")
SHEET = "负载情况"

# PyInstaller --windowed 打包后 sys.stdout/stderr 为 None，print 会抛 "lost sys.stdout"
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")


def load_config():
    global CONFIG
    try:
        with open(CONFIG_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
        CONFIG.update({k: d[k] for k in DEFAULT_CONFIG if k in d})
    except Exception:
        pass
    return CONFIG


def save_config(cfg=None):
    cfg = cfg or CONFIG
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        print(f"[警告] 配置保存失败: {e}")
        return False


def log(msg):
    """写日志：GUI 进文本框，命令行打印；自启动静默模式追加到 run.log"""
    line = f"[{dt.datetime.now():%H:%M:%S}] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        w = getattr(log, "_widget", None)
        if w is not None:
            w.after(0, lambda: (w.insert("end", line + "\n"), w.see("end")))
    except Exception:
        pass
    fh = getattr(log, "_file", None)
    if fh:
        try:
            fh.write(line + "\n")
            fh.flush()
        except Exception:
            pass


# ============================== HTTP（标准库） ==============================
class NetError(Exception):
    """网络层错误（连不上/超时），可尝试拉起 aTrust 后重试"""


class HttpSession:
    """基于 urllib 的极简会话，自动处理 Set-Cookie"""

    def __init__(self):
        self.jar = CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def add_cookie(self, name, value, domain, path="/"):
        """临时追加一个 cookie（用于 opsClusterID 这类按项目切换的值）"""
        import http.cookiejar as cj
        self.jar.set_cookie(cj.Cookie(
            0, name, value, None, False, domain, True, False, path, True,
            False, None, False, None, None, {}))

    def remove_cookie(self, name, domain, path="/"):
        try:
            self.jar.clear(domain, path, name)
        except KeyError:
            pass

    def request(self, method, url, params=None, json_body=None, headers=None, timeout=180):
        if params:
            url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        data = None
        hdrs = dict(headers or {})
        if json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with self.op.open(req, timeout=timeout) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            raise NetError(f"{type(e).__name__}: {e}") from e


# ============================== FineOps 客户端 ==============================
class FineOps:
    def __init__(self, cfg=None, logfn=None):
        self.cfg = cfg or CONFIG
        self.s = HttpSession()
        self.token = None
        self._pid = {}
        self._log = logfn or log
        self.base = (self.cfg.get("host") or "").rstrip("/")
        if not self.base:
            raise RuntimeError("未配置 FineOps 服务器地址")

    # ---- 网络重试（aTrust）----
    def _req(self, method, url, **kw):
        wait = int(self.cfg.get("atrust_wait") or 0)
        exe = (self.cfg.get("atrust_exe") or "").strip()
        attempt, max_try = 0, (3 if exe else 1)
        while True:
            try:
                return self.s.request(method, url, **kw)
            except NetError as e:
                attempt += 1
                if attempt >= max_try or not exe:
                    raise
                self._log(f"[网络] 连接失败：{e}")
                self._log(f"[网络] 尝试启动 aTrust 并等待 {wait} 秒后重试 ({attempt}/{max_try - 1}) ...")
                _launch_atrust(exe)
                time.sleep(max(wait, 1))

    # ---- 登录 / 会话 ----
    def login(self):
        url = f"{self.base}/ops/decision/login"
        st, hdr, body = self._req("POST", url, json_body={
            "username": self.cfg.get("username"), "password": self.cfg.get("password")}, timeout=30)
        txt = body.decode("utf-8", errors="replace")
        if st != 200 or "accessToken" not in txt:
            raise RuntimeError(f"FineOps 登录失败: HTTP {st} {txt[:200]}")
        self.token = json.loads(txt)["data"]["accessToken"]
        return self

    @property
    def _auth(self):
        return {"Authorization": "Bearer " + (self.token or ""),
                "X-Requested-With": "XMLHttpRequest",
                "Referer": self.base + "/ops/decision",
                "Accept": "application/json, text/plain, */*"}

    @staticmethod
    def _is_auth_fail(status, headers, body, authorized=False):
        txt = body.decode("utf-8", errors="replace")[:600]
        ct = (headers.get("Content-Type") or "").lower()
        if status == 401:
            return True
        if "21300019" in txt or "cannot get token" in txt:
            return True
        if "text/html" in ct and ("decision" in txt or "/com/fr/web" in txt):
            return True
        if authorized and '"errorCode"' in txt:
            return True
        return False

    def relogin(self):
        for c in list(self.jar):
            self.jar.clear(c.domain, c.path, c.name)
        self.token = None
        self._pid.clear()
        return self.login()

    def request(self, method, url, **kw):
        """统一出口：会话失效自动重登重试一次"""
        if self.token is None:
            self.login()
        authorized = "headers" in kw
        st, hdr, body = self._req(method, url, **kw)
        if self._is_auth_fail(st, hdr, body, authorized):
            self._log("[会话] 已失效，重新登录后重试 ...")
            self.relogin()
            if authorized:
                kw["headers"] = self._auth
            st, hdr, body = self._req(method, url, **kw)
        return st, hdr, body

    def json_of(self, st, hdr, body):
        try:
            return json.loads(body.decode("utf-8", errors="replace"))
        except Exception as e:
            raise RuntimeError(f"接口返回非 JSON: HTTP {st} {body[:200]!r}") from e

    # ---- /ops/decision/ops/* ----
    def project_id(self, group: str) -> str:
        if group in self._pid:
            return self._pid[group]
        st, hdr, body = self.request("GET", f"{self.base}/ops/decision/ops/config/clusters",
                                     headers=self._auth, timeout=60)
        j = self.json_of(st, hdr, body)
        if "data" not in j:
            raise RuntimeError(f"查询项目列表失败: HTTP {st} {body[:200]!r}")
        for it in j["data"]:
            if it.get("containerNamePrefix") == group:
                self._pid[group] = it["projectId"]
                return it["projectId"]
        raise RuntimeError(f"未找到项目: {group}")

    def schedule_pressure(self, group: str):
        """调度压力（接口只提供最近 24 小时）→ (max, 点数, 起, 止)"""
        pid = self.project_id(group)
        host = urllib.parse.urlsplit(self.base).hostname or self.base
        self.s.add_cookie("opsClusterID", pid, domain=host)
        try:
            st, hdr, body = self.request(
                "GET", f"{self.base}/ops/decision/ops/load/schedule/pressure",
                headers=self._auth, timeout=90)
        finally:
            self.s.remove_cookie("opsClusterID", domain=host)
        j = self.json_of(st, hdr, body)
        if "values" not in (j.get("data") or {}):
            raise RuntimeError(f"调度压力接口返回异常: HTTP {st} {body[:200]!r}")
        vals = j["data"]["values"]
        if not vals:
            return None, 0, None, None
        sc = [v["value"][1] for v in vals]
        ts = [v["value"][0] for v in vals]
        return max(sc), len(vals), ts[0], ts[-1]

    # ---- SkyWalking ----
    def user_count_peak(self, group: str, start_ms: int, end_ms: int, step: int = 30) -> dict:
        """并发用户峰值。SkyWalking 只保留约 7 天，返回里带留存诊断：
        {"max", "when", "n", "first_ms", "clamped"(实际首点晚于请求起点), "empty"}
        """
        st, hdr, body = self.request(
            "POST", f"{self.base}/skywalking_oap/query/metrics/service?groupId={group}",
            json_body={"startTime": start_ms, "endTime": end_ms, "groupId": group,
                       "workType": "", "step": step, "metricTable": "service_user_count"},
            timeout=120)
        rows = self.json_of(st, hdr, body).get("data") or []
        pts = []
        for x in rows:
            if x.get("value") is None:
                continue
            ts = None
            ds = str(x.get("date") or "")
            m = re.match(r"(\d{2}):(\d{2})\s+(\d{2})-(\d{2})$", ds)
            if m:
                hh, mm, mo, dd = (int(g) for g in m.groups())
                try:
                    ts = int(dt.datetime(dt.date.today().year, mo, dd, hh, mm).timestamp() * 1000)
                except ValueError:
                    ts = None
            pts.append((ts, x.get("value"), ds))
        if not pts:
            return {"max": None, "when": None, "n": 0, "first_ms": None,
                    "clamped": True, "empty": True}
        mx = max(v for _t, v, _d in pts)
        when = next(d for _t, v, d in pts if v == mx)
        real = [t for t, _v, _d in pts if t]
        first_ms = min(real) if real else None
        clamped = bool(first_ms and first_ms - start_ms > 15 * 60 * 1000)
        return {"max": mx, "when": when, "n": len(pts), "first_ms": first_ms,
                "clamped": clamped, "empty": False}

    def user_count_peak_history(self, group: str, start_ms: int, end_ms: int) -> dict:
        """「健康观测 → 历史分析」用的月度接口：能取到整月，弥补实时接口只留 7 天的问题。
        粒度为 3 小时（step=3）。返回 {"max","when","n","months"}"""
        s = dt.datetime.fromtimestamp(start_ms / 1000)
        e = dt.datetime.fromtimestamp(end_ms / 1000)
        y, mo = s.year, s.month
        months = []
        while (y, mo) <= (e.year, e.month):
            months.append(f"{y:04d}-{mo:02d}")
            mo += 1
            if mo > 12:
                y, mo = y + 1, 1

        best, when, n = None, None, 0
        for ym in months:
            st, hdr, body = self.request(
                "POST", f"{self.base}/skywalking_oap/query/metrics/history/service?groupId={group}",
                json_body={"step": 3, "groupId": group, "workType": "", "date": ym,
                           "metricTable": "service_user_count"},
                timeout=90)
            for x in (self.json_of(st, hdr, body).get("data") or []):
                if x.get("value") is None:
                    continue
                mt = re.match(r"(\d{2}):(\d{2})\s+(\d{2})-(\d{2})$", str(x.get("date") or ""))
                if not mt:
                    continue
                hh, mi, mo, dd = (int(g) for g in mt.groups())   # 形如 "03:00 09-01" = MM-DD
                try:
                    ts = dt.datetime(int(ym[:4]), mo, dd, hh, mi)
                except ValueError:
                    continue
                if not (start_ms <= int(ts.timestamp() * 1000) <= end_ms):
                    continue
                n += 1
                if best is None or x["value"] > best:
                    best, when = x["value"], x["date"]
        return {"max": best, "when": when, "n": n, "months": months}

    # ---- Prometheus ----
    def q(self, expr: str, time: int | None = None, timeout: int = 200) -> list[dict]:
        p = {"query": expr}
        if time is not None:
            p["time"] = time
        st, hdr, body = self.request("GET", f"{self.base}/ops/prometheus/api/v1/query",
                                     params=p, timeout=timeout)
        j = self.json_of(st, hdr, body)
        if j.get("status") != "success":
            raise RuntimeError(f"PromQL 失败: {expr[:120]} -> {j.get('error')}")
        return j["data"]["result"]

    def _agg(self, fn, expr, start, end, by=None, step=None):
        dur = max(end - start, 300)
        inner = f"({expr})[{dur}s:{step or STEP}]"
        q = f"max by({by}) ({fn}({inner}))" if by else f"max({fn}({inner}))"
        return self.q(q, time=end)

    def peak_by(self, expr, start, end, by="instance"):
        return self._agg("max_over_time", expr, start, end, by)

    def mean_by(self, expr, start, end, by="instance"):
        return self._agg("avg_over_time", expr, start, end, by)

    def pct(self, expr, start, end, p, step=None):
        dur = max(end - start, 300)
        return self.q(f"max(quantile_over_time({p},({expr})[{dur}s:{step or STEP}]))", time=end)

    def one(self, res):
        return float(res[0]["value"][1]) if res else None


def _launch_atrust(path):
    try:
        if path.lower().endswith(".lnk"):
            os.startfile(path)          # 快捷方式
        else:
            subprocess.Popen([path], close_fds=True)
        return True
    except Exception as e:
        log(f"[网络] 启动 aTrust 失败: {e}")
        return False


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
    """拉起专属浏览器。
    ⚠ 不能用 `--window-position=-32000,-32000`「移出屏幕」：Windows 会把出屏窗口拉回屏幕边缘，
      恢复后只剩一个 ~150px 的小残影，且点最大化也看不到（窗口其实在屏幕外）——实测用户遇到。
    minimized=True（自启动/采集场景）：仅 --start-minimized 不打扰；
    minimized=False（扫码登录场景）：正常尺寸窗口直接显示，方便扫码。"""
    web = cfg.get("feishu_web") or {}
    port = int(web.get("port") or FEISHU_WEB_PORT)
    profile = web.get("profile") or FEISHU_WEB_PROFILE
    fe = FeishuWeb(web)
    if fe._cdp_alive():
        return "reuse"
    err = fe._check_profile()
    if err:
        raise RuntimeError(err)
    edge = fe._edge_exe()
    args = [edge, f"--user-data-dir={profile}", f"--remote-debugging-port={port}",
            "--no-first-run", "--no-default-browser-check",
            "--window-size=1280,880"]
    if minimized:
        args.append("--start-minimized")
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
                    mm = ws.recv_msg(timeout=3)      # ⚠ 方法名是 recv_msg（曾误写成不存在的 recv_message，
                except Exception:                    #   导致所有 CDP 命令永远收不到响应、置顶从未生效）
                    break
                if mm.get("id") == i:
                    out.append(mm.get("result", {}))
                    break
        ws.close()
        return out
    except Exception as e:
        log(f"[环境检查] 浏览器窗口操作失败：{e}")
        return []


def show_edge_window(cfg, bring_to_front=True):
    """把专属浏览器窗口恢复到正常大小并放到屏幕里、激活该标签页。
    ⚠ CDP 的 setWindowBounds 有讲究：
      · windowState 与 left/top/width/height 不能混在一次调用里（state 会盖掉尺寸）
      · 最小化的窗口要先 windowState:"normal" 恢复，再设尺寸
      · 恢复后还要 Target.activateTarget 把标签页带到前台，才算真正「置顶」"""
    web = cfg.get("feishu_web") or {}
    port = int(web.get("port") or FEISHU_WEB_PORT)
    try:
        with _no_proxy_opener().open(f"http://127.0.0.1:{port}/json", timeout=5) as r:
            tabs = json.loads(r.read().decode())
    except Exception:
        return False
    tgt = next((t for t in tabs
                if t.get("type") == "page" and ("feishu" in t.get("url", "")
                                                or t.get("url") == "about:blank")), None)
    if not tgt:
        return False
    res = _browser_cmd(port, [("Browser.getWindowForTarget",
                               {"targetId": tgt["id"]})])
    wid = (res[0] if res else {}).get("windowId")
    if not wid:
        return False
    calls = [("Browser.setWindowBounds",
              {"windowId": wid, "bounds": {"windowState": "normal"}}),
             ("Browser.setWindowBounds",
              {"windowId": wid,
               "bounds": {"left": 60, "top": 40, "width": 1280, "height": 880}}),
             ("Target.activateTarget", {"targetId": tgt["id"]})]
    _browser_cmd(port, calls)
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
        try:
            _edge_launch(cfg, url, minimized=True)
        except Exception as ex:            # 数据目录不可写 / 拉不起来 → 说清楚原因
            return "unavailable", str(ex)
        launched = True
        fe._wait_port(25)
    try:
        fe.connect(url)
    except Exception as e:
        return "unavailable", f"浏览器/CDP 不可用：{e}"
    try:
        url_now = ""
        for _ in range(8):                 # 刚启动时页面从 about:blank 开始导航，等它就位
            url_now = str(fe.page.js("location.href") or "")
            if "about:blank" not in url_now:
                break
            time.sleep(2)
    except Exception:
        url_now = ""
    if "about:blank" in url_now:           # 一直停在 about:blank = 页面没加载出来
        return ("unavailable",
                "浏览器页面没加载出来（一直停在空白页）：可能是安全软件拦截或网络未通。"
                "请手工打开浏览器窗口看一眼能否访问飞书；稍等片刻再点一次「环境检查」")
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
            return "logged_out", ("飞书登录态已失效 → 已把浏览器窗口恢复正常大小并置顶，请扫码登录"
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


# ============================== 指标口径 ==============================
def server_metrics(env: str, cpu_window: str):
    j = ENVS[env]["job"]
    return {
        "cpu": ('100 * (1 - avg by(instance) '
                f'(rate(node_cpu_seconds_total{{job=~"{j}_node_exporter",mode="idle"}}[{cpu_window}])))'),
        "mem": (f'100 * (1 - node_memory_MemAvailable_bytes{{job="{j}_node_exporter"}} '
                f'/ node_memory_MemTotal_bytes{{job="{j}_node_exporter"}})'),
        "disk": (f'100 * (1 - node_filesystem_avail_bytes{{job="{j}_node_exporter",fstype!~"tmpfs|rootfs"}} '
                 f'/ node_filesystem_size_bytes{{job="{j}_node_exporter",fstype!~"tmpfs|rootfs"}})'),
        "inode": f'node_inodeinfo_usePercent{{job="{j}_node_exporter",mountpoint="/"}}',
    }


APP_METRICS = [
    ("工程磁盘使用率", "工程磁盘", "ratio", 'disk_use_project{app} / disk_space_project{app}'),
    ("CodeCache 使用率", "CodeCache", "ratio",
     'jvm_code_cache_current{app} / jvm_code_cache_size{app}'),
    ("MetaSpace 使用率", "MetaSpace", "ratio",
     'jvm_metaspace_current{app} / jvm_metaspace_size{app}'),
    ("配置库连接数使用率", "配置库连接数", "ratio",
     'total_finedb_connection_used{app} / finedb_connection_max{app}'),
    ("Redis 连接数使用率", "Redis 连接数", "ratio",
     'redis_connection_used{app} / redis_connection_max{app}'),
    ("应用打开文件数使用率", "打开文件数", "ratio", 'process_open_fds{app} / process_max_fds{app}'),
    ("Redis 内存使用率", "Redis 内存", "ratio",
     'redis_memory_used_bytes{app} / redis_config_maxmemory{app}'),
    ("调度压力百分比", "调度压力", "sched_pressure", None),
    ("并发用户峰值占比", "并发用户", "concurrent", None),
    ("HTTP/HTTPS 线程数使用率", "线程数", "ratio",
     'threadPool_tomcat_current{app} / threadPool_tomcat_max_threads{app}'),
    ("2 分钟 GC 时长（单位：s）", "GC", "gc",
     'sum by(instance) (increase(jvm_gc_collection_seconds_sum{app}[2m]))'),
]


def match_metric(row_label):
    if not row_label:
        return None
    for item in APP_METRICS:
        if item[1] in str(row_label):
            return item
    return None


# ============================== 调度压力 / 并发用户 日累计 ==============================
def load_pressure_store():
    try:
        with open(PRESSURE_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_pressure_store(store):
    try:
        with open(PRESSURE_FILE, "w", encoding="utf-8") as fh:
            json.dump(store, fh, ensure_ascii=False, indent=2, sort_keys=True)
    except Exception as e:
        log(f"[警告] 调度压力存储保存失败: {e}")


# SkyWalking 只保留约 7 天，并发用户峰值必须像调度压力一样按天累计，
# 否则统计早于留存期的周报时该行会取不到数据。
def load_usercnt_store():
    try:
        with open(USERCNT_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_usercnt_store(store):
    try:
        with open(USERCNT_FILE, "w", encoding="utf-8") as fh:
            json.dump(store, fh, ensure_ascii=False, indent=2, sort_keys=True)
    except Exception as e:
        log(f"[警告] 并发用户存储保存失败: {e}")


def _as_int(v):
    """调度压力(%)/并发用户数等指标一律取整数（62.3 → 62，四舍五入，不保留小数）"""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v
    return int(round(f))


def _store_entry(rec, env):
    """读取累计值，兼容两种格式：旧版纯数字 / 新版 {"v": 值, "t": 采集时刻}"""
    x = (rec or {}).get(env)
    if x is None:
        return None, None
    if isinstance(x, dict):
        v = x.get("v")
        return _as_int(v), x.get("t")
    return _as_int(x), None


def store_daily_max(store, day_iso, values: dict, ts: str | None = None):
    """把当天的峰值并入累计（同一天多次采集取最大），并记录采集时刻"""
    ts = ts or dt.datetime.now().replace(microsecond=0).isoformat()
    old = store.get(day_iso) or {}
    day = {}
    for env in ENVS:
        ov, ot = _store_entry(old, env)
        nv = values.get(env)
        if nv is None:
            day[env] = {"v": ov, "t": ot} if ov is not None else None
        elif ov is None or float(nv) >= ov:
            day[env] = {"v": _as_int(nv), "t": ts}
        else:
            day[env] = {"v": ov, "t": ot or ts}
    store[day_iso] = day
    return {env: (day[env] or {}).get("v") if isinstance(day[env], dict) else day[env]
            for env in ENVS}


def store_coverage(store, start: dt.datetime, end: dt.datetime, now: dt.datetime | None = None):
    """日累计对统计区间的**覆盖度体检 + 口径分层**（不是简单取最大值）。

    每条记录是「采集时刻往前 24h」的峰值，所以口径要分两层：
    · max_strict  该条记录的 24h 窗口**完整落在统计区间内** → 与本区间同口径，可信
    · max_loose   窗口跨出了区间起点（多为区间首日的那笔）→ 可能含区间外的峰值，属"偏高嫌疑"
    · suspect     上述可疑记录的明细 [(日期, 值, 采集时刻)]

    返回 {env: {"max"(=两层最大值,兼容用), "max_strict", "max_loose", "suspect",
                "n_days","days","missing":[日期...],"last_t","partial_today"}}
    """
    now = now or dt.datetime.now()
    # 容错：允许传 date（历史调用点传过 date，会 AttributeError）
    if not isinstance(start, dt.datetime):
        start = dt.datetime.combine(start, dt.time())
    if not isinstance(end, dt.datetime):
        end = dt.datetime.combine(end, dt.time(23, 59, 59))
    dates = []
    d = start.date()
    while d <= end.date():
        dates.append(d)
        d += dt.timedelta(days=1)

    cov = {}
    for env in ENVS:
        strict, loose, missing, stamps, suspect = [], [], [], [], []
        for dd in dates:
            v, t = _store_entry(store.get(dd.isoformat()), env)
            if v is None:
                missing.append(dd)
                continue
            t0 = None
            if t:
                stamps.append((t, dd))
                try:
                    t0 = dt.datetime.fromisoformat(t)
                except ValueError:
                    t0 = None
            # 24h 窗口完全落在区间内 → 同口径；否则（含无采集时刻的旧记录）算可疑
            if t0 is not None and (t0 - dt.timedelta(hours=24)) >= start and t0 <= end:
                strict.append(v)
            else:
                loose.append(v)
                suspect.append((dd, v, t))
        allv = strict + loose
        last_t = max(stamps)[0] if stamps else None
        partial_today = False
        if dates and dates[-1] == now.date() and last_t:
            try:
                if dt.datetime.fromisoformat(last_t) < end:
                    partial_today = True
            except ValueError:
                pass
        cov[env] = {"max": max(allv) if allv else None,
                    "max_strict": max(strict) if strict else None,
                    "max_loose": max(loose) if loose else None,
                    "suspect": suspect,
                    "n_days": len(allv), "days": len(dates),
                    "missing": missing, "last_t": last_t,
                    "partial_today": partial_today}
    return cov


def _fmt_days(days, limit=6):
    """日期列表 → 「09-01、09-02 等7天」（已不用于告警文案，保留给调试/日志）"""
    if not days:
        return ""
    txt = [f"{d:%m-%d}" for d in days[:limit]]
    if len(days) > limit:
        txt.append(f"等{len(days)}天")
    return "、".join(txt)


def pressure_from_store(store, start: dt.datetime, end: dt.datetime):
    """兼容旧接口：只取最大值（内部已改用 store_coverage 做覆盖度体检）"""
    cov = store_coverage(store, start, end)
    return {e: cov[e]["max"] for e in ENVS}


def collect_daily(fo: FineOps, cfg: dict | None = None):
    """采集今天能看到的最近 24h 调度压力/并发用户峰值，按天累计；配置了飞书则同步登记巡检"""
    cfg = cfg or load_config()
    today = dt.date.today()
    rec = {}
    for env, ecfg in ENVS.items():
        mx, n, t0, t1 = fo.schedule_pressure(ecfg["group"])
        rec[env] = mx
        log(f"  [调度压力/{env}] 24h 内 {n} 点，峰值={mx}%")
    store = load_pressure_store()
    ts = dt.datetime.now().replace(microsecond=0).isoformat()
    merged = store_daily_max(store, today.isoformat(), rec, ts=ts)
    save_pressure_store(store)
    log(f"[调度压力] 已记录 {today}（采集于 {ts[11:16]}）: {merged}")

    # 并发用户峰值（SkyWalking，仅约 7 天留存）——同样按天累计
    now = dt.datetime.now()
    ust = load_usercnt_store()
    urec = {}
    for env, ecfg in ENVS.items():
        try:
            info = fo.user_count_peak(ecfg["group"],
                                      int((now - dt.timedelta(days=1)).timestamp()) * 1000,
                                      int(now.timestamp()) * 1000)
            urec[env] = info.get("max")
            log(f"  [并发用户/{env}] 24h 峰值={urec[env]}（{info.get('when')}）")
        except Exception as ex:
            urec[env] = None
            log(f"  [并发用户/{env}] 采集失败: {ex}")
    umerged = store_daily_max(ust, today.isoformat(), urec, ts=ts)
    save_usercnt_store(ust)
    log(f"[并发用户] 已记录 {today}（采集于 {ts[11:16]}）: {umerged}")

    if cfg.get("feishu_enable"):
        try:
            log("[飞书] 登记巡检记录（网页模式）...")
            n = push_inspection_web(cfg, today, merged)
            log(f"[飞书] 登记完成（{n} 条）")
        except Exception as ex:
            log(f"[飞书] 登记失败（不影响调度压力采集）: {ex}")
    return merged


# ============================== 采集 ==============================
def collect(fo: FineOps, start: int, end: int, conc: dict, cpu_window: str, gc_pct: float,
            pressure_from_daily=True) -> dict:
    global CPU_WINDOW, GC_PCT
    CPU_WINDOW, GC_PCT = cpu_window, gc_pct
    data = {"servers": {}, "apps": {e: {} for e in ENVS}}

    for env in ENVS:
        for key, expr in server_metrics(env, cpu_window).items():
            pk = {r["metric"]["instance"]: float(r["value"][1]) for r in fo.peak_by(expr, start, end)}
            av = {r["metric"]["instance"]: float(r["value"][1]) for r in fo.mean_by(expr, start, end)}
            for ip, e2 in SERVER_ENV.items():
                if e2 != env:
                    continue
                data["servers"].setdefault(ip, {})[key] = {"peak": pk.get(ip), "avg": av.get(ip)}

    dt_start, dt_end = dt.datetime.fromtimestamp(start), dt.datetime.fromtimestamp(end)
    pstore = load_pressure_store() if pressure_from_daily else {}
    ustore = load_usercnt_store() if pressure_from_daily else {}
    # 覆盖度体检：不是「有没有记录」，而是「记录能否完整覆盖统计区间」
    pcov = store_coverage(pstore, dt_start, dt_end)
    ucov = store_coverage(ustore, dt_start, dt_end)
    now_ts = time.time()
    # 最近 24h 接口的值，只有在统计区间**完整包含**最近 24 小时时才是同口径的可比数据
    rt_full_window = (end >= now_ts and start <= now_ts - 86400)

    def cov_note(cov_env):
        """把覆盖缺陷拼成一句人话（没缺陷返回空串）"""
        bits = []
        miss = cov_env["missing"]
        if miss:
            head = "、".join(f"{d:%m-%d}" for d in miss[:6])
            bits.append(f"缺 {head}" + (f" 等{len(miss)}天" if len(miss) > 6 else "") + " 无累计")
        if cov_env["partial_today"]:
            bits.append(f"今天只覆盖到 {str(cov_env['last_t'])[11:16]}（早于区间结束）")
        if cov_env["n_days"] and not bits:
            bits.append(f"累计覆盖 {cov_env['n_days']}/{cov_env['days']} 天")
        return "；".join(bits)

    def pick_value(cov_env, online):
        """选值策略（同口径优先，而非单纯取最大）：
        online  = [(来源, 值)]，均为统计区间内口径（已按区间裁剪）
        1) 先用「同口径」候选取最大：在线接口 + 24h 窗口完整落在区间内的日累计
        2) 同口径都没有时，才退回跨出区间的日累计（并明确标注可能含区间外峰值）
        返回 (值, 来源, 备注)
        """
        notes = []
        strict = [(k, v) for k, v in online if v is not None]
        if cov_env["max_strict"] is not None:
            strict.append(("日累计", cov_env["max_strict"]))
        if strict:
            src, val = max(strict, key=lambda x: x[1])
            loose = cov_env["max_loose"]
            if loose is not None and loose > val:
                who = cov_env["suspect"][0] if cov_env["suspect"] else None
                notes.append(f"另有一条日累计 {loose}（{who[0]:%m-%d} 采于 {str(who[2])[11:16]}，"
                             f"其 24h 窗口跨出区间起点）更大但**未采用**，以免引入区间外峰值")
            return val, src, notes
        if cov_env["max_loose"] is not None:
            notes.append("⚠ 无同口径数据，仅有 24h 窗口跨出统计区间的日累计记录，"
                         "已按最大值采用，可能含区间外的峰值")
            return cov_env["max_loose"], "日累计(跨边界)", notes
        return None, None, notes

    for env, cfg in ENVS.items():
        app = cfg["app"]
        limit = conc.get(env, cfg["conc_limit"])
        for label, _key, kind, tpl in APP_METRICS:
            if kind == "sched_pressure":
                cov = pcov[env]
                rt_mx = None
                if rt_full_window:            # 仅当统计区间完整包含最近24h，接口值才是同口径
                    rt_mx, n, _t0, _t1 = fo.schedule_pressure(cfg["group"])
                    log(f"  [调度压力/{env}] 最近24h 接口 {n} 点，峰值={rt_mx}%")
                mx, src, notes = pick_value(cov, [("最近24h接口", rt_mx)])
                note = cov_note(cov)
                if mx is None:
                    v = None
                    log(f"  [调度压力/{env}] ⚠ 取不到数据（{note or '无累计记录、接口也未返回'}）")
                else:
                    v = mx / 100.0
                    # 统计期已过去且没拿到同口径值（只有跨边界累计/无数据）→ 默认留空，避免错值
                    if src == "日累计(跨边界)" and dt_end < dt.datetime.fromtimestamp(now_ts - 86400):
                        if cfg.get("stale_pressure_fill"):
                            log(f"  [调度压力/{env}] 峰值={mx}%（{src}，已按配置保留）"
                                + ("；" + note if note else "") + ("；" + "；".join(notes) if notes else ""))
                        else:
                            v = None
                            log(f"  [调度压力/{env}] ⚠ {note}；统计期已过去且无同口径数据，"
                                f"为避免填错**留空**（如确需填入可在 config.json 设 "
                                f"\"stale_pressure_fill\": true）")
                    else:
                        log(f"  [调度压力/{env}] 峰值={mx}%（{src}）"
                            + (f"；{note}" if note else "")
                            + ("；" + "；".join(notes) if notes else ""))
            elif kind == "concurrent":
                cov = ucov[env]
                info = fo.user_count_peak(cfg["group"], start * 1000, end * 1000)
                hist = fo.user_count_peak_history(cfg["group"], start * 1000, end * 1000)
                mx, src, notes = pick_value(cov, [("实时", info.get("max")),
                                                  ("历史分析", hist.get("max"))])
                note = cov_note(cov)
                if mx is None:
                    v = None
                    log(f"  [并发用户/{env}] ⚠ 该区间取不到数据（累计/实时/历史分析都为空）："
                        f"{dt_start:%m-%d}~{dt_end:%m-%d}。"
                        f"开启「每日自动采集」后本项会自动累计，后续周报不会再缺。")
                else:
                    v = mx / limit
                    extra = ""
                    if src == "实时" and info.get("clamped"):
                        f0 = dt.datetime.fromtimestamp(info["first_ms"] / 1000)
                        extra = (f"；区间内 {dt_start:%m-%d}~"
                                 f"{f0 - dt.timedelta(minutes=1):%m-%d} 超实时留存期，"
                                 f"该段由历史分析接口覆盖（3 小时粒度）")
                    log(f"  [并发用户/{env}] 峰值={mx}（{src}："
                        f"{info.get('when') if src == '实时' else hist.get('when') or info.get('when')}）"
                        f"÷ {limit}" + (f"；{note}" if note else "")
                        + ("；" + "；".join(notes) if notes else "") + extra)
            elif kind == "gc":
                expr = tpl.format(app=f'{{target_belong_app="{app}"}}')
                v = fo.one(fo.pct(expr, start, end, gc_pct, step="2m"))
            else:
                expr = tpl.format(app=f'{{target_belong_app="{app}"}}')
                v = fo.one(fo.peak_by(expr, start, end, by=None))
            data["apps"][env][label] = {"kind": kind, "peak": v}
    return data


# ============================== 阈值 ==============================
def _nums(text):
    return [float(x) for x in re.findall(r'>\s*([\d.]+)', str(text))]


def _norm(text, nums):
    return [n / 100 for n in nums] if '%' in str(text) else nums


def parse_header_rule(text):
    if not text:
        return [], None
    nums = _norm(text, _nums(text))
    if len(nums) >= 2:
        return nums[:2], ("and" if '&' in str(text) else "or")
    if len(nums) == 1:
        return nums, "single"
    return [], None


def parse_note(text):
    if not text:
        return None, None
    nums = _norm(text, _nums(text))
    return (nums[0] if len(nums) > 0 else None), (nums[1] if len(nums) > 1 else None)


def read_thresholds(ws) -> dict:
    header = {str(c): ws.cell(row=3, column=c).value for c in range(7, 15)}
    notes = {}
    for r in range(14, 25):
        entry = match_metric(ws.cell(row=r, column=1).value)
        if entry:
            notes[entry[0]] = [ws.cell(row=r, column=5).value, ws.cell(row=r, column=9).value]
    return {"header": header, "notes": notes}


def apply_thresholds(ws, t: dict):
    for c, v in (t.get("header") or {}).items():
        try:
            ws.cell(row=3, column=int(c)).value = v
        except Exception:
            pass
    for r in range(14, 25):
        entry = match_metric(ws.cell(row=r, column=1).value)
        if not entry:
            continue
        pair = (t.get("notes") or {}).get(entry[0])
        if isinstance(pair, list) and len(pair) == 2:
            ws.cell(row=r, column=5).value = pair[0]
            ws.cell(row=r, column=9).value = pair[1]


def load_saved_thresholds():
    try:
        with open(THRESH_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def save_thresholds(t: dict):
    try:
        with open(THRESH_FILE, "w", encoding="utf-8") as fh:
            json.dump(t, fh, ensure_ascii=False, indent=2)
    except Exception as e:
        log(f"[提示] 阈值快照保存失败: {e}")


def _brief(t: dict) -> str:
    h = (t or {}).get("header") or {}
    return " ; ".join(str(h.get(str(c))).replace("\n", " ") for c in (7, 9, 11, 13))


def judge(v, warn):
    if v is None or warn is None:
        return "否"
    return "是" if v > warn else "否"


# ============================== 写 Excel ==============================
def _save(wb, src, out):
    cand = out
    for _ in range(6):
        try:
            if os.path.abspath(cand) != os.path.abspath(src):
                shutil.copyfile(src, cand)
            wb.save(cand)
            return cand
        except PermissionError:
            root, ext = os.path.splitext(out)
            cand = f"{root}_{dt.datetime.now():%H%M%S}{ext}"
            log(f"[提示] 目标文件被占用，改写入: {os.path.basename(cand)}")
    raise PermissionError(out)


def suggest_output(src: str, start: dt.datetime, end: dt.datetime) -> str:
    """按模板命名规则生成输出文件名，放在桌面（动态读取，2026-W37-周报（9.5-9.11）.xlsx）"""
    iso = end.isocalendar()
    name = f"{iso[0]}-W{iso[1]}-周报（{start.month}.{start.day}-{end.month}.{end.day}）.xlsx"
    return os.path.join(_desktop(), name)


def fill(src, out, data, dry=False, apply_thr=None, conc=None):
    if load_workbook is None:
        raise RuntimeError("缺少 openpyxl")
    wb = load_workbook(src)
    ws = wb[SHEET]
    if apply_thr:
        apply_thresholds(ws, apply_thr)
    server_alerts, app_alerts = [], []
    hdr = {c: parse_header_rule(ws.cell(row=3, column=c).value) for c in range(7, 15)}

    for row in range(4, 11):
        ipcell = ws.cell(row=row, column=1).value
        if not ipcell:
            continue
        m = re.search(r'(\d+\.\d+\.\d+\.\d+)', str(ipcell))
        if not m:
            continue
        ip = m.group(1)
        d = data["servers"].get(ip)
        if not d:
            log(f"[警告] {ip} 无数据"); continue
        cpu_p, cpu_a = d["cpu"]["peak"], d["cpu"]["avg"]
        mem_p, mem_a = d["mem"]["peak"], d["mem"]["avg"]
        disk_p, inode_p = d["disk"]["peak"], d["inode"]["peak"]

        def _r(v):
            return round(v, 1) if v is not None else ""
        ws.cell(row=row, column=2).value = _r(cpu_p)
        ws.cell(row=row, column=3).value = _r(mem_p)
        ws.cell(row=row, column=4).value = _r(disk_p)
        ws.cell(row=row, column=5).value = _r(disk_p)
        ws.cell(row=row, column=6).value = _r(inode_p)

        vals = {7: (cpu_a, cpu_p), 8: (cpu_a, cpu_p), 9: (mem_a, mem_p), 10: (mem_a, mem_p),
                11: (disk_p, disk_p), 12: (disk_p, disk_p),
                13: (inode_p, inode_p), 14: (inode_p, inode_p)}
        names = {7: "CPU", 8: "CPU扩容", 9: "内存", 10: "内存扩容",
                 11: "磁盘", 12: "磁盘扩容", 13: "Inode", 14: "Inode扩容"}
        for col in range(7, 15):
            ths, mode = hdr[col]
            avg_v, pk_v = vals[col]
            avg_v, pk_v = (avg_v or 0) / 100, (pk_v or 0) / 100
            if mode == "and" and len(ths) == 2:
                hit = avg_v > ths[0] and pk_v > ths[1]
            elif mode == "or" and len(ths) == 2:
                hit = avg_v > ths[0] or pk_v > ths[1]
            elif mode == "single" and len(ths) == 1:
                hit = pk_v > ths[0]
            else:
                hit = False
            cell = ws.cell(row=row, column=col)
            cell.value = "是" if hit else "否"
            cell.fill = PatternFill(fill_type="solid", fgColor=YELLOW_HEX) if hit \
                else PatternFill(fill_type=None)
            if hit:
                server_alerts.append(f"{ip} {names[col]}")

    for row in range(14, 25):
        label = ws.cell(row=row, column=1).value
        if not label:
            continue
        entry = match_metric(str(label).strip())
        if not entry:
            log(f"[注意] 未识别的行名: {label!r}")
            continue
        canon, _key, kind, _tpl = entry
        for env, col_v, col_w, col_s, col_note in (
                ("BI", 2, 3, 4, ws.cell(row=row, column=5).value),
                ("FR", 6, 7, 8, ws.cell(row=row, column=9).value)):
            item = data["apps"][env].get(canon)
            if not item:
                continue
            v = item["peak"]
            vcell = ws.cell(row=row, column=col_v)
            if kind == "gc":
                vcell.value = f"{v:.2f}s" if v is not None else ""
            elif v is None:
                vcell.value = ""
            elif kind == "sched_pressure":
                # 调度压力接口只返回整数百分比 → 单元格用 0% 格式，显示成 62%（不带小数）
                vcell.value = round(v, 4)
                vcell.number_format = "0%"
            else:
                vcell.value = round(v, 4)
            warn, scale = parse_note(col_note)
            cw = ws.cell(row=row, column=col_w)
            cs = ws.cell(row=row, column=col_s)
            cw.value = judge(v, warn)
            cs.value = judge(v, scale)
            for cell, hit in ((cw, cw.value == "是"), (cs, cs.value == "是")):
                cell.fill = PatternFill(fill_type="solid", fgColor=YELLOW_HEX) if hit \
                    else PatternFill(fill_type=None)
            if cw.value == "是":
                app_alerts.append(f"{env} {canon}")

    def _sum(lst):
        return "本周无指标达到预警值。" if not lst else \
               f"本周有 {len(lst)} 项达到预警值：" + "；".join(lst[:10])

    ws.cell(row=2, column=1).value = _sum(server_alerts)
    ws.cell(row=12, column=1).value = _sum(app_alerts)

    eff = read_thresholds(ws)
    if dry:
        log("[DRY-RUN] 未写文件。")
        log("  服务器小结： " + _sum(server_alerts))
        log("  应用小结： " + _sum(app_alerts))
        return None, eff

    if os.path.abspath(out) == os.path.abspath(src):
        try:
            shutil.copyfile(src, src + ".bak")
            log(f"[备份] {os.path.basename(src)}.bak")
        except Exception as ex:
            log(f"[警告] 备份失败: {ex}")
    return _save(wb, src, out), eff


# ============================== 自启动（任务计划程序） ==============================
TASK_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled></LogonTrigger>
    <CalendarTrigger>
      <StartBoundary>{startboundary}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
  </Settings>
  <Principals>
    <Principal id="Author"><UserId>{userid}</UserId><LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel></Principal>
  </Principals>
  <Actions Context="Author">
    <Exec><Command>{command}</Command><Arguments>{arguments}</Arguments></Exec>
  </Actions>
</Task>
"""


def _autostart_command():
    if getattr(sys, "frozen", False):
        return sys.executable, "--autostart"
    py = sys.executable
    return py, f'"{os.path.abspath(__file__)}" --autostart'


def _schtasks_disabled():
    """测试/受限环境下可跳过任务计划程序调用（FINEOPS_NO_TASKSCHED=1）"""
    return os.environ.get("FINEOPS_NO_TASKSCHED") == "1"


RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "FineOps周报填报"


def _current_user():
    ud, un = os.environ.get("USERDOMAIN"), os.environ.get("USERNAME")
    return f"{ud}\\{un}" if ud and un else None


def _write_task_xml(cfg) -> str:
    hh, mm = (cfg.get("morning_start") or "07:00").split(":")[:2]
    startboundary = f"2000-01-01T{int(hh):02d}:{int(mm):02d}:00"
    cmd, arg = _autostart_command()
    xml = TASK_XML.format(startboundary=startboundary, command=cmd,
                          arguments=arg, userid=_current_user() or "")
    tmp = os.path.join(tempfile.gettempdir(), "fineops_task.xml")
    with io.open(tmp, "w", encoding="utf-16") as fh:
        fh.write(xml)
    return tmp


def _schtasks_create(tmp):
    """方式一：schtasks 命令行"""
    r = subprocess.run(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", tmp, "/F"],
                       capture_output=True, timeout=60)
    msg = (r.stdout or r.stderr or b"").decode("gbk", errors="replace").strip()
    if r.returncode != 0:                       # 已存在时先删再建
        subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"], capture_output=True)
        r = subprocess.run(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", tmp, "/F"],
                           capture_output=True, timeout=60)
        msg = (r.stdout or r.stderr or b"").decode("gbk", errors="replace").strip()
    return r.returncode == 0, msg


def _ps_register(tmp):
    """方式二：PowerShell Register-ScheduledTask（走任务计划 COM 接口，
    路径与 schtasks.exe 不同，能绕过针对 schtasks 程序本身的拦截）"""
    ps = ("$x = Get-Content -LiteralPath '{p}' -Raw -Encoding Unicode; "
          "Register-ScheduledTask -TaskName '{n}' -Xml $x -Force | Out-Null"
          ).format(p=tmp.replace("'", "''"), n=TASK_NAME.replace("'", "''"))
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                            "-Command", ps], capture_output=True, timeout=120)
    except Exception as ex:
        return False, str(ex)
    msg = (r.stdout or r.stderr or b"").decode("gbk", errors="replace").strip()
    return r.returncode == 0, msg


def _elevated_create(tmp):
    """方式三：弹 UAC，用管理员权限跑 schtasks（ShellExecuteW runas）。
    注册在用户确认后异步完成，靠轮询确认结果。"""
    import ctypes
    ret = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", "schtasks.exe",
        f'/Create /TN "{TASK_NAME}" /XML "{tmp}" /F', None, 0)
    if ret <= 32:                # 用户取消 UAC 或启动失败
        return False, f"管理员权限未获得（ShellExecute 返回 {ret}）"
    for _ in range(40):          # 最多等 40 秒
        time.sleep(1)
        if autostart_enabled():
            return True, "已用管理员权限注册成功"
    return False, "管理员权限已确认，但注册未能验证成功"


def _runkey_set():
    """方式四（兜底）：HKCU 登录启动项。仅登录时触发，无每日定时/延迟语义。"""
    import winreg
    cmd, arg = _autostart_command()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0,
                        winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, RUN_VALUE_NAME, 0, winreg.REG_SZ, f'"{cmd}" {arg}')


def _runkey_remove():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0,
                            winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, RUN_VALUE_NAME)
        return True
    except OSError:
        return False


def _runkey_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as k:
            winreg.QueryValueEx(k, RUN_VALUE_NAME)
            return True
    except OSError:
        return False


def enable_autostart(cfg, allow_elevate=False, allow_runkey=False):
    """注册开机自启动。返回 (ok, msg, mode)；mode: task / task-elevated / runkey / None"""
    if _schtasks_disabled():
        return False, "当前环境禁用了任务计划程序", None
    tmp = _write_task_xml(cfg)
    errs = []

    ok, msg = _schtasks_create(tmp)
    if ok:
        return True, "已注册计划任务（登录/每日定时触发）", "task"
    errs.append("schtasks: " + (msg or "失败"))

    ok, msg = _ps_register(tmp)
    if ok:
        return True, "已注册计划任务（PowerShell 方式，登录/每日定时触发）", "task"
    errs.append("Register-ScheduledTask: " + (msg or "失败"))

    if allow_elevate:
        ok, msg = _elevated_create(tmp)
        if ok:
            return True, msg, "task-elevated"
        errs.append("提权重试: " + msg)
        if allow_runkey and not _runkey_enabled():
            try:
                _runkey_set()
                return True, ("计划任务注册被策略拦截，已退化为「登录启动项」"
                              "（仅登录时触发，无每日定时）"), "runkey"
            except OSError as ex:
                errs.append("登录启动项: " + str(ex))
    elif allow_runkey and not _runkey_enabled():
        try:
            _runkey_set()
            return True, "计划任务注册失败，已退化为「登录启动项」（仅登录时触发）", "runkey"
        except OSError as ex:
            errs.append("登录启动项: " + str(ex))

    return False, "\n".join(errs), None


def _task_query_ok():
    r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME], capture_output=True, timeout=60)
    return r.returncode == 0


def _schtasks_delete():
    r = subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                       capture_output=True, timeout=60)
    msg = (r.stdout or r.stderr or b"").decode("gbk", errors="replace").strip()
    return r.returncode == 0, msg


def _ps_unregister():
    """PowerShell Unregister-ScheduledTask（COM 通道，与 schtasks.exe 路径不同）"""
    ps = ("Unregister-ScheduledTask -TaskName '{n}' -Confirm:$false | Out-Null"
          ).format(n=TASK_NAME.replace("'", "''"))
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                            "-Command", ps], capture_output=True, timeout=120)
    except Exception as ex:
        return False, str(ex)
    msg = (r.stdout or r.stderr or b"").decode("gbk", errors="replace").strip()
    return r.returncode == 0, msg


def _elevated_delete():
    """弹 UAC 用管理员权限删除（计划任务是提权注册的，普通权限删不动）"""
    import ctypes
    ret = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", "schtasks.exe", f'/Delete /TN "{TASK_NAME}" /F', None, 0)
    if ret <= 32:
        return False, f"管理员权限未获得（ShellExecute 返回 {ret}）"
    for _ in range(40):
        time.sleep(1)
        if not _task_query_ok():
            return True, "已用管理员权限删除计划任务"
    return False, "管理员权限已确认，但删除未能验证成功"


def disable_autostart(allow_elevate=False):
    """删除自启动。提权注册的任务需要提权删除，所以和注册一样逐级尝试。返回 (ok, msg)"""
    if _schtasks_disabled():
        return False, "当前环境禁用了任务计划程序"
    msgs, errs = [], []
    task_gone = not _task_query_ok()
    if task_gone:
        msgs.append("计划任务不存在")
    else:
        ok, msg = _schtasks_delete()
        if ok:
            task_gone = True
            msgs.append("已删除计划任务")
        else:
            ok2, msg2 = _ps_unregister()
            if ok2:
                task_gone = True
                msgs.append("已删除计划任务(PowerShell)")
            else:
                errs.append("schtasks 删除: " + (msg or "失败"))
                errs.append("Unregister-ScheduledTask: " + (msg2 or "失败"))
                if allow_elevate:
                    ok3, msg3 = _elevated_delete()
                    if ok3:
                        task_gone = True
                        msgs.append(msg3)
                    else:
                        errs.append("提权删除: " + msg3)
    if _runkey_enabled():
        if _runkey_remove():
            msgs.append("已删除登录启动项")
        else:
            errs.append("登录启动项删除失败")
    if task_gone and not _runkey_enabled():
        if errs and not msgs:
            return False, "\n".join(errs)
        return True, "；".join(msgs) or "自启动未启用"
    return False, "\n".join(errs + msgs)


def autostart_enabled():
    if _schtasks_disabled():
        return False
    if _runkey_enabled():
        return True
    return _task_query_ok()


# ============================== 周期解析 ==============================
def parse_week(src, start, end):
    """解析统计周期；解析不到抛 ValueError（GUI 也要能接住）"""
    if start and end:
        s = dt.datetime.strptime(start, "%Y-%m-%d")
        e = dt.datetime.strptime(end, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
        return s, e
    m = re.search(r'(\d{4})-W(\d+)', os.path.basename(src or ""))
    m2 = re.search(r'[（(]\s*(\d+)\.(\d+)\s*-\s*(\d+)\.(\d+)\s*[)）]', os.path.basename(src or ""))
    if m and m2:
        y = int(m.group(1))
        return (dt.datetime(y, int(m2.group(1)), int(m2.group(2))),
                dt.datetime(y, int(m2.group(3)), int(m2.group(4)), 23, 59, 59))
    raise ValueError("无法从文件名解析统计周期，请手工指定开始/结束日期")


# ============================== 核心动作 ==============================
def do_fill(cfg, src, out, start, end, use_saved_thr, dry=False):
    fo = FineOps(cfg).login()
    log("已登录，cookie + accessToken 就绪")

    apply_thr = None
    if use_saved_thr:
        apply_thr = load_saved_thresholds()

    data = collect(fo, int(start.timestamp()), int(end.timestamp()),
                   conc={"BI": cfg.get("conc_limit_bi"), "FR": cfg.get("conc_limit_fr")},
                   cpu_window=cfg.get("cpu_window", "5m"),
                   gc_pct=float(cfg.get("gc_percentile", 0.99)))

    log("\n===== 服务器负载 =====")
    hdr = f"{'IP':<16}{'CPU峰':>8}{'CPU均':>8}{'内存峰':>8}{'内存均':>8}{'数据盘峰':>10}{'Inode峰':>9}"
    log(hdr)
    for ip in ("10.136.13.183", "10.136.13.138", "10.136.13.10", "10.136.13.160",
               "10.136.13.21", "10.136.13.184", "10.136.13.80"):
        d = data["servers"].get(ip, {})
        g = lambda k, f: (f"{d.get(k,{}).get(f):.2f}" if d.get(k, {}).get(f) is not None else "-")
        log(f"{ip:<16}{g('cpu','peak'):>8}{g('cpu','avg'):>8}{g('mem','peak'):>8}"
            f"{g('mem','avg'):>8}{g('disk','peak'):>10}{g('inode','peak'):>9}")

    log("\n===== 应用指标 =====")
    for label, _k, kind, _t in APP_METRICS:
        bi = data["apps"]["BI"].get(label, {}).get("peak")
        fr = data["apps"]["FR"].get(label, {}).get("peak")
        if kind == "gc":
            log(f"  {label:<26} BI={bi:>8.2f}s  FR={fr:>8.2f}s")
        else:
            f = lambda v: f"{v:.4f}" if v is not None else "-"
            log(f"  {label:<26} BI={f(bi):>10}  FR={f(fr):>10}")

    real, eff = fill(src, out, data, dry=dry, apply_thr=apply_thr)
    save_thresholds(eff)
    return real


def do_autostart_run():
    """开机自启动入口：静默做每日采集；配置了「填写周报」时也会顺手填一次"""
    cfg = load_config()
    log._file = io.open(LOG_FILE, "a", encoding="utf-8")     # 静默模式写文件便于排查
    try:
        _do_autostart(cfg)
    finally:
        try:
            getattr(log, "_file").close()
        except Exception:
            pass
        log._file = None


def _do_autostart(cfg):
    if not cfg.get("autostart_enabled"):
        log("[自启动] 未启用，退出")
        return
    # 时间窗 + 延迟
    delay = int(cfg.get("boot_delay_min") or 0)
    if delay > 0:
        log(f"[自启动] 开机/唤醒后等待 {delay} 分钟 ...")
        time.sleep(delay * 60)
    try:
        h0, m0 = (cfg.get("morning_start") or "07:00").split(":")[:2]
        h1, m1 = (cfg.get("morning_end") or "10:00").split(":")[:2]
        now = dt.datetime.now()
        lo = now.replace(hour=int(h0), minute=int(m0), second=0, microsecond=0)
        hi = now.replace(hour=int(h1), minute=int(m1), second=59, microsecond=0)
        if not (lo <= now <= hi):
            log(f"[自启动] 当前 {now:%H:%M} 不在早晨窗口 {h0}:{m0}~{h1}:{m1} 内，退出")
            return
    except Exception as e:
        log(f"[自启动] 时间窗解析失败({e})，按不限窗口处理")

    # ---------- 环境检查（网络 + 飞书登录态） ----------
    log("[自启动] 先做一次环境检查 …")
    try:
        res = env_check(cfg, allow_atrust=True, popup_if_logged_out=True)
        if not res.get("network", {}).get("ok"):
            log("[自启动] 内网仍不可达，本次采集跳过（下次触发会重试）")
            return
    except Exception as ex:
        log(f"[自启动] 环境检查异常（继续尝试采集）: {ex}")

    fo = FineOps(cfg).login()
    collect_daily(fo, cfg)
    log("[自启动] 每日采集完成（周报请手动在界面里填写）")


# ============================== 命令行 ==============================
def cli_main(argv):
    ap = argparse.ArgumentParser(description="FineOps 运维周报「负载情况」自动填写（命令行）")
    ap.add_argument("--src")
    ap.add_argument("--out")
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--no-gui", action="store_true", help="不弹系统文件对话框")
    ap.add_argument("--thresholds", choices=["ask", "file", "saved"], default="ask")
    ap.add_argument("--dry-run", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if unknown:
        print("忽略未知参数:", unknown)

    cfg = load_config()
    src = args.src
    if not src:
        src = pick_xlsx(use_gui=not args.no_gui)
    if not src or not os.path.isfile(src):
        raise SystemExit("未选择有效的周报文件")
    src = os.path.abspath(src)
    print("源文件:", src)

    s, e = parse_week(src, args.start, args.end)
    out = args.out or suggest_output(src, s, e)
    print(f"统计区间: {s:%Y-%m-%d %H:%M} ~ {e:%Y-%m-%d %H:%M}")
    print("输出文件:", out)

    use_saved = False
    if args.thresholds == "saved":
        use_saved = True
    elif args.thresholds == "ask":
        cur = read_thresholds(load_workbook(src)[SHEET])
        sv = load_saved_thresholds()
        if sv and sv != cur:
            print("文件里  :", _brief(cur))
            print("上次保存:", _brief(sv))
            use_saved = input("沿用上次保存的阈值？(Y/n) ").strip().lower() in ("", "y", "yes", "是")

    try:
        real = do_fill(cfg, src, out, s, e, use_saved, dry=args.dry_run)
    except ValueError as ex:
        raise SystemExit(str(ex))
    if real:
        print(f"\n已生成: {real}")


def pick_xlsx(use_gui=True):
    if use_gui:
        try:
            return _win_open_dialog("请选择要填写的运维周报 (.xlsx)", _desktop())
        except Exception as e:
            print(f"[提示] 图形文件选择不可用（{e}），改用编号列表")
    cands = []
    for d in (_desktop(), os.getcwd()):
        try:
            for n in sorted(os.listdir(d)):
                if n.lower().endswith(".xlsx") and not n.startswith("~$"):
                    f = os.path.join(d, n)
                    if f not in cands:
                        cands.append(f)
        except Exception:
            pass
    if not cands:
        return None
    print("\n可填写的 Excel 文件：")
    for i, f in enumerate(cands, 1):
        print(f"  [{i}] {f}")
    s = input("请输入编号（回车取消）: ").strip()
    return cands[int(s) - 1] if s.isdigit() and 1 <= int(s) <= len(cands) else None


def _win_open_dialog(title, initial_dir):
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class OPENFILENAMEW(ctypes.Structure):
        _fields_ = [
            ("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND),
            ("hInstance", wintypes.HINSTANCE), ("lpstrFilter", wintypes.LPCWSTR),
            ("lpstrCustomFilter", wintypes.LPWSTR), ("nMaxCustFilter", wintypes.DWORD),
            ("nFilterIndex", wintypes.DWORD), ("lpstrFile", wintypes.LPWSTR),
            ("nMaxFile", wintypes.DWORD), ("lpstrFileTitle", wintypes.LPWSTR),
            ("nMaxFileTitle", wintypes.DWORD), ("lpstrInitialDir", wintypes.LPCWSTR),
            ("lpstrTitle", wintypes.LPCWSTR), ("Flags", wintypes.DWORD),
            ("nFileOffset", wintypes.WORD), ("nFileExtension", wintypes.WORD),
            ("lpstrDefExt", wintypes.LPCWSTR), ("lCustData", ctypes.c_ssize_t),
            ("lpfnHook", ctypes.c_void_p), ("lpTemplateName", wintypes.LPCWSTR),
            ("pvReserved", ctypes.c_void_p), ("dwReserved", wintypes.DWORD),
            ("FlagsEx", wintypes.DWORD)]

    buf = ctypes.create_unicode_buffer(32768)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.lpstrFilter = "Excel 工作簿 (*.xlsx)\0*.xlsx\0所有文件 (*.*)\0*.*\0\0"
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = len(buf)
    ofn.lpstrInitialDir = initial_dir
    ofn.lpstrTitle = title
    ofn.lpstrDefExt = "xlsx"
    ofn.Flags = 0x00001000 | 0x00000800 | 0x00080000 | 0x00000008
    try:
        ok = ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn))
    except Exception as e:
        print(f"[提示] 无法调起系统文件对话框: {e}")
        return None
    if ok:
        return buf.value or None
    err = ctypes.windll.comdlg32.CommDlgExtendedError()
    if err:
        print(f"[提示] 系统文件对话框出错(代码 {err})，改用编号列表")
    return None


def _desktop():
    """真实桌面目录（动态读取：桌面可能被重定向到 OneDrive / 其他盘符）"""
    # 1) Shell API：CSIDL_DESKTOPDIRECTORY = 0x0010
    try:
        buf = ctypes.create_unicode_buffer(320)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0 and buf.value:
            return buf.value
    except Exception:
        pass
    # 2) 注册表 User Shell Folders（可含 %USERPROFILE% 等变量）
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion"
                            r"\Explorer\User Shell Folders") as k:
            v, _ = winreg.QueryValueEx(k, "Desktop")
            d = os.path.expandvars(v)
            if os.path.isdir(d):
                return d
    except Exception:
        pass
    # 3) 兜底
    d = os.path.join(os.path.expanduser("~"), "Desktop")
    return d if os.path.isdir(d) else os.path.expanduser("~")


def create_desktop_shortcut():
    """在桌面创建本工具的快捷方式（WScript.Shell COM，覆盖式创建）。返回 (ok, lnk路径/错误)"""
    if getattr(sys, "frozen", False):
        target = sys.executable
        arguments = ""
        workdir = os.path.dirname(sys.executable)
    else:
        pyw = sys.executable.replace("python.exe", "pythonw.exe")
        target = pyw if os.path.isfile(pyw) else sys.executable
        arguments = f'"{os.path.abspath(__file__)}"'
        workdir = os.path.dirname(os.path.abspath(__file__))
    lnk = os.path.join(_desktop(), "FineOps周报填报.lnk")

    def q(s):
        return s.replace("'", "''")
    ps = ("$ws = New-Object -ComObject WScript.Shell; "
          f"$s = $ws.CreateShortcut('{q(lnk)}'); "
          f"$s.TargetPath = '{q(target)}'; "
          f"$s.Arguments = '{q(arguments)}'; "
          f"$s.WorkingDirectory = '{q(workdir)}'; "
          "$s.Save()")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                            "-Command", ps], capture_output=True, timeout=60)
    except Exception as ex:
        return False, str(ex)
    if r.returncode == 0 and os.path.exists(lnk):
        return True, lnk
    err = (r.stderr or r.stdout or b"").decode("gbk", errors="replace").strip()
    return False, err or "创建失败（未知原因）"


# ============================== 飞书多维表格（巡检登记） ==============================
FEISHU_API = "https://open.feishu.cn/open-apis"
FEISHU_CONTENT_PRESSURE = "调度压力峰值(%)"
FEISHU_DEFAULT_ITEMS = {
    "BI": [("数据更新任务", "无失败任务"), ("定时调度任务", "无失败调度")],
    "FR": [("定时调度任务", "无失败调度")],
}


# ============================== 飞书网页会话模式（M1） ==============================
# 原理：用专属 Edge 打开飞书表格页 → CDP 注入钩子抓启动帧（拿到 user_ticket / 表版本号）
#      → 在页面内存里发现字段/选项 id → 组 USER_CHANGES 帧经页面 WebSocket 发送
#      → 校验 ACCEPT_COMMIT / APPLY_FINISH。不依赖飞书开放平台授权，跨租户通用。
FEISHU_WEB_PORT = 9333


def _dir_writable(path):
    """目录可写性探测（不存在则尝试创建）"""
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write_probe")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def _profile_dir():
    """专属浏览器的数据目录。
    ⚠ 不能只放在程序/工作区目录：目录被整体拷贝、设成只读或被别的 Edge 实例占用时，
      Edge 会直接弹「无法读取和写入其数据目录」而完全打不开（实测用户遇到）。
    策略：程序目录下已有可用（非空且可写）的旧 profile → 继续沿用（免重新扫码）；
          否则用用户级固定目录 %LOCALAPPDATA%\\FineOps周报填报\\feishu_profile。"""
    legacy = os.path.join(app_dir(), "feishu_profile")
    try:
        if os.path.isdir(legacy) and os.listdir(legacy) and _dir_writable(legacy):
            return legacy
    except Exception:
        pass
    base = (os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
            or os.path.expanduser("~"))
    return os.path.join(base, "FineOps周报填报", "feishu_profile")


FEISHU_WEB_PROFILE = _profile_dir()
FEISHU_WEB_LEDGER = os.path.join(app_dir(), "feishu_ledger.json")
FEISHU_EDGE_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)
# 昨日抓包得到的一张 USER_CHANGES 帧（protobuf 外壳模板；发送时替换第 8 字段=内层 JSON）
_TEMPLATE_FRAME_B64 = (
"CAEQARgCIAEqDAoGcmVxX2lkEgIxNCqJAQoHY29udGV4dBJ+b3M9d2luZG93czthcHBfdmVyc2lvbj0xLjAuMjAuMTQ1MTtvc192"
    "ZXJzaW9uPTEwO3BsYXRmb3JtPXdlYjtyZXF1ZXN0X2lkPURZMkF6cmlINTVTbC0yYzg1OWI3YWUxNzUzYmZlNWQzODkzZDA5OTEx"
    "MGFiNGE4YmY3NDQzKosBCgp1c2VyX2FnZW50En1Nb3ppbGxhLzUuMCAoV2luZG93cyBOVCAxMC4wOyBXaW42NDsgeDY0KSBBcHBs"
    "ZVdlYktpdC81MzcuMzYgKEtIVE1MLCBsaWtlIEdlY2tvKSBDaHJvbWUvMTUxLjAuMC4wIFNhZmFyaS81MzcuMzYgRWRnLzE1MS4w"
    "LjAuMCokCgl4LWNvbW1hbmQSF2FwaS5iaXRhYmxlLnJjZS5tZXNzYWdlKg8KB2RvYy1iaXoSBExhcmsqEQoGZG9jLW9zEgd3aW5k"
    "b3dzKhMKDGRvYy1wbGF0Zm9ybRIDd2ViKkMKClgtVFQtTE9HSUQSNTAyMTc4OTMxMzM2MTU4OTAwMDAwMDAwMDAwMDAwMDAwMDAw"
    "ZmZmZmIyZjNhYjIyNmE2YzA4OgRqc29uQpsJeyJ0eXBlIjoiQklUQUJMRV9UQUJMRSIsImRhdGEiOnsibWVtYmVyX2lkIjo0Mzk2"
    "NDY4MjMyMjgzNiwidXNlcl90aWNrZXQiOiJZSmF4QUJSTy9MT3RFWTg3dTh3R29CSlZWbEJ4S3pLbEhxSGVCUWVkWnI0UDRKVGJB"
    "RitBYzVFVE9lL0IyWDYzK2tJdnNudFhzZXBXaVdzWEdLV1ptd0tTWFE5UmNhYWZtYm1JczV0bEtMWkxaSmswVEt1M2l3RnFJR29l"
    "bUFPbFJ0ZEEwYlVCQjhYSk5ibHVWcXhud2c9PSIsInR5cGUiOiJVU0VSX0NIQU5HRVMiLCJ0b2tlbiI6InRibGJ0OTRGT2tQNEVY"
    "QUMiLCJsYW5nIjoiemgiLCJzdWl0ZUxhbmciOiJ6aCIsImxvY2FsUmV2Ijo0OTEsIm9wZXJhdGlvbnMiOiJINHNJQUFBQUFBQUNB"
    "MTJRMFc3VE1CU0czOFVYdldvYXgyblhKRktGQm14U0pRUm9BalEwVGRHSmZaeVpPazVuTzhuS0ZDNTRpajNCYm5peXZRVk9LUmZn"
    "cTkvL09lZjdqMzN6U0hqYk5HQUVLY2k1RUZmSVd5dmNGMGJteEIvMlNBbzJKOEM5YW8wanhjM2pTWWRtQVI0VzhIZmkzd0VQbGNi"
    "dGhQU1ZybnkrdlB5dys3aTh1RDUvRTdwNmhjT3gxdU5BMWFmWGVaNEYxeDR4UnovSXZsL0RRSWZyblV0Q2JZb2lSZGdVdFg1NzBs"
    "SUxWMy9kdm5QRGRQdVR2QXB3MEYxUXlUckxHY3N5T3AxeFBHMTBCV1lYK0lyUzFOeXZzanFndVVYd0tDNGV2SVd0a2UwRU05QUVC"
    "SG41OWZUeTh6bjBvSG4vbndOOTJNSit0anFZZDk3dlhSSEhMbzFVSTVYR2hVVGw3am91ekNKOGJldzhlTVVqaTY3dExNZTRUK0kr"
    "TFNsTm1DZ1R3VmVZMExNSXBhRFJNcWVyQ05oWkdqRmFDWkF5cFZ6VVAxNnBCbW9zbmZxT216VjdXTE1aNzN3NXZYZ2pVRUtuZlNT"
    "QjQreStBNjM4WVRPVHJXM0FiNzd0c1o2NWtMMURXNTY4eFlEVm5vemplRHNuN21ENHBZYWFGSFM4L1EwemtldkZDQUlBQUE9PSIs"
    "InNpZ25hdHVyZSI6IjI0YjA1NDM4LTkyOGUtNGI1Ny05ZGMwLTZlNzFiMWVhODQwYiIsImNvbnRlbnRfdHlwZSI6Imd6aXAvYmFz"
    "ZTY0Iiwicm91dGVfa2V5IjoiUk9jMmJqMlo2YU5STTBzSkJZT2M1eTA3bk5oIn0sInZlcnNpb24iOjIsInJlcV9pZCI6MTQsImNv"
    "bnRleHQiOnsib3MiOiJ3aW5kb3dzIiwiYXBwX3ZlcnNpb24iOiIxLjAuMjAuMTQ1MSIsIm9zX3ZlcnNpb24iOiIxMCIsInBsYXRm"
    "b3JtIjoid2ViIiwicmVxdWVzdF9pZCI6IkRZMkF6cmlINTVTbC0yYzg1OWI3YWUxNzUzYmZlNWQzODkzZDA5OTExMGFiNGE4YmY3"
    "NDQzIn19SgA="
)

# 钩子版本号：钩子内容有升级时 +1，旧页面会被强制重载以装载新钩子
_WS_HOOK_V = 3

_WS_HOOK_JS = r"""
(() => {
  try {
    if (self.__fsHooked) return;
    self.__fsHooked = true;
    self.__fsHookV = 3;                 // 钩子版本号：升级后必须重载页面才会生效（v3：只选 OPEN 连接）
    self.__wsLog = []; self.__wsRecv = []; self.__fsSocks = []; self.__wsSock = null;
    self.__wsN = 0;                     // 帧的全局递增序号：回执判定只看「本次发送之后」的帧
    const note = (arr, e) => {
      try { e.n = ++self.__wsN; arr.push(e); if (arr.length > 400) arr.shift(); } catch (x) {}
    };
    const Orig = self.WebSocket;
    const b64 = (buf, off, len) => {
      try {
        return btoa(String.fromCharCode.apply(null,
               new Uint8Array(buf, off || 0, Math.min(len, 200000))));
      } catch (x) { return ''; }
    };
    const desc = (d) => {
      try {
        if (typeof d === 'string') return {s: d.slice(0, 60000)};
        if (d instanceof ArrayBuffer) return {b: b64(d, 0, d.byteLength)};
        if (d && d.buffer instanceof ArrayBuffer)
          return {b: b64(d.buffer, d.byteOffset || 0, d.byteLength)};
      } catch (x) {}
      return null;
    };
    function W(url, proto) {
      const sock = proto ? new Orig(url, proto) : new Orig(url);
      const rec = {url: String(url), s: 0, r: 0, sock: sock};
      try { self.__fsSocks.push(rec); } catch (x) {}
      try {
        const os = sock.send;
        sock.send = function (d) {
          try {
            rec.s++;
            const e = desc(d);
            if (e) { e.u = rec.url.slice(0, 90); note(self.__wsLog, e); }
            self.__wsSock = sock;
          } catch (x) {}
          return os.call(this, d);
        };
      } catch (x) {}
      try {
        sock.addEventListener('message', ev => {
          try { rec.r++; const e = desc(ev.data); if (e) note(self.__wsRecv, e); } catch (x) {}
        });
      } catch (x) {}
      return sock;
    }
    W.prototype = Orig.prototype;
    W.OPEN = Orig.OPEN; W.CLOSED = Orig.CLOSED;
    W.CONNECTING = Orig.CONNECTING; W.CLOSING = Orig.CLOSING;
    self.WebSocket = W;
    // 引擎连接是 ccm-frontier*.feishu.cn 的那条；同族有多条时挑流量最多的一条。
    // ⚠ 必须**只挑 readyState===1（OPEN）**的连接：页面空闲后 WS 会重连，
    //   旧连接已 CLOSED 但累计收发计数最高，只看流量会把帧发到死连接上（静默丢弃、无任何回执）
    self.__fsPick = () => {
      const all = self.__fsSocks || [];
      const open = all.filter(x => x.sock && x.sock.readyState === 1);
      if (!open.length) return null;
      const fr = open.filter(x => /frontier/.test(x.url));
      const cands = (fr.length ? fr : open).slice();
      cands.sort((a, b) => (b.s + b.r) - (a.s + a.r));
      return cands[0].sock;
    };
    self.__fsPickUrl = () => {
      const s = self.__fsPick();
      return s ? String(s.url).slice(0, 120) : null;
    };
    self.__fsSockInfo = () => JSON.stringify((self.__fsSocks || []).map(x => ({
      open: !!(x.sock && x.sock.readyState === 1), s: x.s, r: x.r,
      u: String(x.url).slice(0, 60)})));
    self.__fsDump = () => JSON.stringify((self.__fsSocks || []).map(x => ({
      u: x.url.slice(0, 120), s: x.s, r: x.r, st: x.sock.readyState})));
  } catch (x) {}
})()
"""

# 在页面内存里发现字段 id / 单选选项 id
# ⚠ 页面里同一个字段可能出现在多处（有的带 name、有的带 options），必须**按 id 合并**；
#   用 name 做 key 会出三类错：同名字段（如「无权限访问字段」）互相覆盖、空名对象污染、
#   选项挂在无名对象上被丢弃。
_SCHEMA_JS = r"""
(() => {
  const byId = {};
  const seen = new WeakSet();
  const fldRe = /^fld[a-zA-Z0-9]{4,40}$/;
  const optRe = /^opt[a-zA-Z0-9]{4,40}$/;
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 18) return;
    if (seen.has(o)) return;
    seen.add(o);
    try {
      if (typeof o.id === 'string' && fldRe.test(o.id) && o.type !== undefined) {
        const r = byId[o.id] || (byId[o.id] = {id: o.id, name: '', type: undefined,
                                               options: [], noedit: undefined, tid: ''});
        // 所属表：页面内存里会有同一 base 下**其它表**的字段，必须能区分出来
        if (!r.tid) {
          try {
            const t = o.table;
            if (t && typeof t === 'object' && typeof t.id === 'string') r.tid = t.id;
            else if (typeof o.tableId === 'string') r.tid = o.tableId;
          } catch (e) {}
        }
        if (typeof o.name === 'string' && o.name.trim() && !r.name) r.name = o.name.trim();
        if (o.type !== undefined) r.type = o.type;
        // 编辑权限：allowedEditModes.manual=false 表示我没有该字段的编辑权限
        for (const mk of ['allowedEditModes', '_allowedEditModes']) {
          const em = o[mk];
          if (em && typeof em === 'object' && typeof em.manual === 'boolean') {
            if (em.manual === true) r.noedit = false;            // 可写证据优先
            else if (r.noedit === undefined) r.noedit = true;
          }
        }
        const prop = o.property || {};
        for (const op of (prop.options || [])) {
          if (op && typeof op.id === 'string' && optRe.test(op.id)
              && typeof op.name === 'string' && op.name.trim()) {
            if (!r.options.some(x => x.id === op.id)) r.options.push({name: op.name, id: op.id});
          }
        }
      }
    } catch (e) {}
    let keys;
    try { keys = Object.keys(o); } catch (e) { return; }
    for (const k of keys) {
      let v; try { v = o[k]; } catch (e) { continue; }
      if (v && typeof v === 'object' && !(v instanceof Node)) walk(v, depth + 1);
    }
  };
  try {
    for (const k of Object.keys(window)) {
      let v; try { v = window[k]; } catch (e) { continue; }
      if (!v || typeof v !== 'object') continue;
      if (v instanceof Node || v instanceof Window || v instanceof Location) continue;
      walk(v, 0);
    }
  } catch (e) {}
  return JSON.stringify({byId: Object.keys(byId).map(id => byId[id])});
})()
"""


class _WSClient:
    """极简 WebSocket 客户端（RFC6455，客户端掩码）——只用标准库"""

    def __init__(self, host, port, path):
        self.sock = socket.create_connection((host, port), timeout=30)
        self.sock.settimeout(30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        head, _, rest = buf.partition(b"\r\n\r\n")
        if b"101" not in head.split(b"\r\n")[0]:
            raise RuntimeError("WebSocket 握手失败")
        self._buf = rest

    def _send(self, opcode, payload):
        mask = os.urandom(4)
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _recv_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("连接关闭")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def send_json(self, obj):
        self._send(0x1, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def recv_msg(self, timeout=60):
        self.sock.settimeout(timeout)
        frags = []
        while True:
            b1, b2 = self._recv_exact(2)
            fin, opcode = b1 & 0x80, b1 & 0x0F
            masked, ln = b2 & 0x80, b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._recv_exact(8))[0]
            mkey = self._recv_exact(4) if masked else None
            data = self._recv_exact(ln)
            if mkey:
                data = bytes(b ^ mkey[i % 4] for i, b in enumerate(data))
            if opcode == 0x9:
                self._send(0xA, data)
                continue
            if opcode == 0x8:
                raise ConnectionError("收到 close 帧")
            frags.append(data)
            if fin:
                return json.loads(b"".join(frags).decode("utf-8"))

    def close(self):
        try:
            self._send(0x8, b"")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


class _CDPSession:
    """CDP 会话（页面级）"""

    def __init__(self, ws_url):
        rest = ws_url.split("://", 1)[1]
        host, _, path = rest.partition("/")
        h, _, p = host.partition(":")
        self.ws = _WSClient(h, int(p or 80), "/" + path)
        self._id = 0

    def call(self, method, params=None, timeout=30):
        self._id += 1
        mid = self._id
        self.ws.send_json({"id": mid, "method": method, "params": params or {}})
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = self.ws.recv_msg(timeout=max(1, deadline - time.time()))
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method}: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError(f"CDP {method} 超时")

    def js(self, expression, timeout=30):
        res = self.call("Runtime.evaluate",
                        {"expression": expression, "returnByValue": True}, timeout=timeout)
        return res.get("result", {}).get("value")

    def close(self):
        self.ws.close()


def _pb_read_varint(buf, i):
    v, sh = 0, 0
    while True:
        b = buf[i]
        i += 1
        v |= (b & 0x7F) << sh
        if not (b & 0x80):
            return v, i
        sh += 7


def _pb_write_varint(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def _pb_parse(buf):
    out, i = [], 0
    while i < len(buf):
        key, i = _pb_read_varint(buf, i)
        fno, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _pb_read_varint(buf, i)
            out.append((fno, wt, v))
        elif wt == 2:
            ln, i = _pb_read_varint(buf, i)
            out.append((fno, wt, buf[i:i + ln]))
            i += ln
        elif wt == 5:
            out.append((fno, wt, buf[i:i + 4]))
            i += 4
        elif wt == 1:
            out.append((fno, wt, buf[i:i + 8]))
            i += 8
        else:
            raise RuntimeError(f"未知 protobuf wire type {wt}")
    return out


def _pb_build(fields):
    out = b""
    for fno, wt, v in fields:
        out += _pb_write_varint((fno << 3) | wt)
        out += _pb_write_varint(v) if wt == 0 else _pb_write_varint(len(v)) + v
    return out


def _balanced_json(buf, start):
    """从 buf[start]=='{' 起取配平的 JSON 字节串"""
    depth, i, in_str, esc = 0, start, False, False
    while i < len(buf):
        c = buf[i:i + 1]
        if in_str:
            if esc:
                esc = False
            elif c == b"\\":
                esc = True
            elif c == b'"':
                in_str = False
        else:
            if c == b'"':
                in_str = True
            elif c == b"{":
                depth += 1
            elif c == b"}":
                depth -= 1
                if depth == 0:
                    return buf[start:i + 1]
        i += 1
    return None


def load_feishu_ledger():
    try:
        with open(FEISHU_WEB_LEDGER, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_feishu_ledger(store):
    try:
        with open(FEISHU_WEB_LEDGER, "w", encoding="utf-8") as fh:
            json.dump(store, fh, ensure_ascii=False, indent=2, sort_keys=True)
    except Exception as e:
        log(f"[警告] 飞书台账保存失败: {e}")


def _feishu_parse_base(url):
    m = re.search(r"/base/([A-Za-z0-9]+)", url or "")
    return m.group(1) if m else ""


class FeishuWeb:
    """飞书多维表格网页会话写入器（跨租户通用）"""

    def __init__(self, web_cfg: dict):
        self.cfg = web_cfg or {}
        self.port = int(self.cfg.get("port") or FEISHU_WEB_PORT)
        self.profile = self.cfg.get("profile") or FEISHU_WEB_PROFILE
        self.page = None
        self.ticket = None
        self.member_id = None
        self.revs = {}
        self.tables = {}          # env -> {app, table_id, table_name, view_id, url}
        self.last_schema = None   # 最近一次写入用到的字段/选项（用于回填任务缓存）

    # ---------- 浏览器 ----------
    def _edge_exe(self):
        for p in FEISHU_EDGE_CANDIDATES:
            if os.path.isfile(p):
                return p
        raise RuntimeError("未找到 Edge（msedge.exe）")

    def _cdp_alive(self):
        try:
            with _no_proxy_opener().open(f"http://127.0.0.1:{self.port}/json/version",
                                         timeout=3) as r:
                return json.loads(r.read().decode())
        except Exception:
            return None

    def _check_profile(self):
        """浏览器数据目录体检：返回问题说明（正常返回 ''）"""
        p = self.profile
        if _dir_writable(p):
            return ""
        return ("浏览器数据目录无法读写：\n%s\n\n"
                "常见原因与处理（任选，处理完再点一次）：\n"
                "① 目录是拷贝过来的、或被设成了只读 → 右键属性去掉「只读」，或直接删掉该目录\n"
                "② 有残留 Edge 进程占着它 → 任务管理器里结束所有 msedge.exe\n"
                "③ 公司安全软件拦截该目录 → 直接删掉它，工具会自动改用 "
                "%LOCALAPPDATA%\\FineOps周报填报\\feishu_profile" % p)

    def _wait_port(self, timeout=25):
        """等 CDP 调试端口就绪"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self._cdp_alive():
                return True
            time.sleep(0.5)
        return False

    def ensure_browser(self, url, minimized=True):
        """确保调试端口的浏览器在运行（不在就拉起，窗口独立于本程序）
        minimized=True：自启动/采集场景，最小化启动不打扰（窗口可在任务栏点开）
        ⚠ 不允许「移出屏幕」的启动参数：Windows 会把出屏窗口拉回边缘，恢复后只剩
          一个 ~150px 的残影且最大化也看不到（窗口其实在屏幕外）——实测用户遇到"""
        if self._cdp_alive():
            return "reuse"
        err = self._check_profile()
        if err:
            raise RuntimeError(err)
        edge = self._edge_exe()
        flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | NEW_PROCESS_GROUP
        args = [edge, f"--user-data-dir={self.profile}",
                f"--remote-debugging-port={self.port}",
                "--no-first-run", "--no-default-browser-check",
                "--window-size=1280,880"]
        if minimized:
            args.append("--start-minimized")
        args.append(url)
        subprocess.Popen(args, creationflags=flags, close_fds=True)
        if not self._wait_port(25):
            raise RuntimeError(
                "浏览器已启动，但调试端口 %d 一直没就绪（窗口打不开/被拦截）。\n"
                "处理（任选，处理完再点一次）：\n"
                "  ① 任务管理器结束所有 msedge.exe\n"
                "  ② 把数据目录改名或删除，让工具重建：\n     %s\n"
                "  ③ 若弹了「无法读取和写入其数据目录」，按提示处理该目录\n"
                "  ④ 检查安全软件是否拦截" % (self.port, self.profile))
        return "launched"

    def connect(self, url, wait_login=None):
        """连上页面；返回页面 CDP 会话（顺带判断是否被踢到登录页）"""
        tgt = None
        for _ in range(120):                 # 0.4s × 120 = 最多 48s
            time.sleep(0.4)
            try:
                with _no_proxy_opener().open(f"http://127.0.0.1:{self.port}/json",
                                             timeout=4) as r:
                    tabs = json.loads(r.read().decode())
            except Exception:
                continue
            for t in tabs:
                if t.get("type") == "page" and "feishu.cn" in t.get("url", ""):
                    tgt = t
                    break
            if tgt:
                break
        if not tgt:
            raise RuntimeError("浏览器调试端口未就绪（可能被安全软件拦截）")
        self.page = _CDPSession(tgt["webSocketDebuggerUrl"])
        self.page.call("Page.enable")
        # 提前注入钩子 → 重载后可拿到启动期心跳帧 & 注册全部 WebSocket
        self.page.call("Page.addScriptToEvaluateOnNewDocument", {"source": _WS_HOOK_JS})
        # 钩子升级（看不到新版本号=页面还挂着旧钩子）→ 必须重载，否则回执判定会失真
        try:
            hv = int(self.page.js("Number(window.__fsHookV||0)") or 0)
        except Exception:
            hv = 0
        if not self.page.js("window.__fsHooked") or hv < _WS_HOOK_V:
            self.page.call("Page.reload", {"ignoreCache": False})
            # ⚠ reload 后短时间内 CDP 仍在**旧文档**上下文里求值（会读到旧钩子版本而误判就绪），
            #   所以先等新文档开始创建，之后必须同时满足「钩子版本就绪」+「文档不再 loading」
            time.sleep(2.0)
            t0 = time.time()
            while time.time() - t0 < 20:
                time.sleep(0.5)
                try:
                    ok = self.page.js(
                        "(function(){try{return (window.__fsHookV||0)>=%d"
                        "&&document.readyState!=='loading';}catch(e){return false}})()"
                        % _WS_HOOK_V)
                except Exception:
                    continue
                if ok is True or str(ok).lower() == "true":
                    break
        url_now = str(self.page.js("location.href") or "")
        if "accounts.feishu.cn" in url_now:
            raise RuntimeError("飞书登录态已失效：请用桌面「启动飞书登记浏览器」打开并扫码登录一次")
        return self.page

    # ---------- 参数 ----------
    def wait_params(self, timeout=120, need=None):
        """从心跳帧里取 user_ticket / member_id / 各表 localRev
        need: 必须已取到版本号的表 token 集合（切表后要等新表的心跳，否则会过早返回）"""
        need = set(need or [])
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(2)
            try:
                blob = self.page.js(
                    "JSON.stringify((window.__wsLog||[]).map(f=>f.s||('B'+f.b)))")
                items = json.loads(blob) if isinstance(blob, str) else []
            except Exception:
                continue
            for it in items:
                try:
                    raw = base64.b64decode(it[1:]) if it.startswith("B") else it.encode()
                except Exception:
                    continue
                pos = raw.find(b'{"channels"')
                if pos < 0:
                    continue
                js = _balanced_json(raw, pos)
                if not js:
                    continue
                try:
                    obj = json.loads(js.decode("utf-8"))
                except Exception:
                    continue
                d = obj.get("data") or {}
                if d.get("user_ticket"):
                    self.ticket = d["user_ticket"]
                if d.get("member_id"):
                    self.member_id = int(d["member_id"])
                for ch in obj.get("channels") or []:
                    if ch.get("type") == "BITABLE_TABLE" and ch.get("token"):
                        rv = (ch.get("revisions") or {}).get("engine_channel")
                        if rv:
                            self.revs[ch["token"]] = int(rv)
            if self.ticket and self.member_id and self.revs and need <= set(self.revs):
                break
        if not (self.ticket and self.member_id):
            raise RuntimeError("未能从页面取到飞书会话参数（ticket/member_id）——请确认页面已登录且表格已打开")
        return True

    def discover_schema(self, timeout=60, wait=True, table_id=None):
        """发现当前表格的字段 id / 单选选项 id
        wait=True：轮询等待页面模型就绪（刚打开/刚切表时页面内存里还没有字段）
        table_id：只保留属于这张表的字段（页面内存里同 base 其它表的字段会被剔掉）"""
        deadline = time.time() + (timeout if wait else 0)
        items = []
        while True:
            left = max(10, int(deadline - time.time()) or 10)
            try:
                raw = self.page.js(_SCHEMA_JS, timeout=min(90, left))
                got = (json.loads(raw or "{}") or {}).get("byId") or []
            except Exception:
                got = []
            items = [x for x in got if isinstance(x, dict) and x.get("id")]
            if (items and (not table_id or any(x.get("tid") == table_id for x in items))) \
                    or not wait or time.time() >= deadline:
                break
            time.sleep(2)
        return self._schema_from_items(items, table_id=table_id)

    @staticmethod
    def _schema_from_items(items, table_id=None):
        """把页面里的 fld 对象整理成 {fields:{名:{id,type,options,readonly}}, options:{选项名:选项id}}
        · **只保留属于 table_id 的字段**（页面内存里有同 base 其它表的字段；
          不过滤就会出现"表里只有 10 列却解析出 61 个字段"）
        · 按 id 合并（同名不同 id 才加 (2) 后缀）
        · 无名但带选项的对象 → 「孤儿选项池」，若表里恰好只有一个单选字段缺选项则补给它
          （飞书有时把字段的选项集挂在另一处对象上，可能属于别的表，故池子不做表过滤）"""
        named, orphans = [], []
        for it in items:
            nm = str(it.get("name") or "").strip()
            opts = [o for o in (it.get("options") or []) if isinstance(o, dict) and o.get("id")]
            if nm:
                named.append({"id": it.get("id"), "name": nm, "type": it.get("type"),
                              "options": opts, "noedit": it.get("noedit"),
                              "tid": it.get("tid") or ""})
            elif opts:
                orphans.append({"id": it.get("id"), "options": opts})
        if table_id:
            same = [x for x in named if x.get("tid") == table_id]
            if same:                      # 有明确归属匹配 → 只用这些（取不到归属时不敢乱删）
                named = same
        fields, options = {}, {}
        for it in named:
            nm = it["name"]
            if nm in fields:                       # 重名 → 加后缀，避免互相覆盖
                k = 2
                while "%s(%d)" % (nm, k) in fields:
                    k += 1
                nm = "%s(%d)" % (nm, k)
            fields[nm] = {"id": it["id"], "type": it["type"],
                          "options": list(it["options"]),
                          "readonly": bool(it.get("noedit"))}
            for o in it["options"]:
                options[o["name"]] = o["id"]
        empty_sel = [n for n, f in fields.items()
                     if field_kind(f.get("type")) == "option" and not f["options"]
                     and not f.get("readonly")]
        used_ids = set()
        for f in fields.values():
            used_ids |= set(x["id"] for x in (f.get("options") or []))
        pool = [o for o in orphans if not (set(x["id"] for x in o["options"]) & used_ids)]
        if len(empty_sel) == 1 and len(pool) == 1:
            nm = empty_sel[0]
            fields[nm]["options"] = list(pool[0]["options"])
            for o in pool[0]["options"]:
                options[o["name"]] = o["id"]
        return {"fields": fields, "options": options, "table_id": table_id or ""}

    # ---------- 写入 ----------
    def _wait_socket(self, timeout=25):
        """等页面上存在一条 OPEN 的引擎连接。
        长时间空闲（如等 FineOps 取数）后 WS 会重连，重连期间没有可用连接 —— 
        此时硬发会静默丢弃、拿不到任何回执，所以宁可等一下"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.page.js("!!(window.__fsPick&&window.__fsPick())", timeout=10) is True:
                    return True
            except Exception:
                pass
            time.sleep(0.3)
        return False

    def _latest_server_rev(self, table_id):
        """从最近收到的帧里找该表最新的 APPLY_FINISH 版本 = 服务端当前版本。
        用于「漏收回执导致本地 localRev 落后」时同步（重试前纠正）"""
        try:
            blob = self.page.js(
                "JSON.stringify((window.__wsRecv||[]).map(f=>f.s||('B'+f.b)))")
            items = json.loads(blob) if isinstance(blob, str) else []
        except Exception:
            return None
        best = None
        for it in (items or [])[-60:]:
            try:
                raw = it.encode() if not it.startswith("B") else base64.b64decode(it[1:])
                txt = raw.decode("utf-8", errors="ignore")
            except Exception:
                continue
            if "APPLY_FINISH" not in txt or f'"token":"{table_id}"' not in txt:
                continue
            vs = re.findall(r'"version":(\d+)', txt)
            if vs:
                v = int(vs[-1])
                best = v if best is None else max(best, v)
        return best

    def send_ops(self, table_id, ops, timeout=25, app=None):
        """把 OT 操作发到引擎连接，并用 signature 精确校验回执（防止把别人的提交当成自己的成功）
        app: 该表所属 appToken（新版从任务链接里解析；缺失时退回旧的两表配置）"""
        rev = self.revs.get(table_id)
        if rev is None:
            raise RuntimeError(f"没有 {table_id} 的版本号（localRev）")
        # 发之前先确认页面上有一条 OPEN 的引擎连接（空闲久了会重连，重连期间发出去=石沉大海）
        if not self._wait_socket(timeout=25):
            raise RuntimeError("页面的引擎连接未就绪（正在重连？），本次跳过以免白等超时")
        sig = str(uuid.uuid4())
        # 记录发送前的帧序号：只认「本次发送之后」收到的帧，避免拿历史 APPLY_FINISH 当成自己的回执
        try:
            n0 = int(self.page.js("Number(window.__wsN||0)") or 0)
        except Exception:
            n0 = 0
        body = {"type": "BITABLE_TABLE",
                "data": {"member_id": self.member_id, "user_ticket": self.ticket,
                         "type": "USER_CHANGES", "token": table_id,
                         "lang": "zh", "suiteLang": "zh", "localRev": rev,
                         "operations": base64.b64encode(gzip.compress(
                             json.dumps(ops if isinstance(ops, list) else [ops],
                                        ensure_ascii=False,
                                        separators=(",", ":")).encode("utf-8"))).decode(),
                         "signature": sig, "content_type": "gzip/base64",
                         "route_key": app or self._app_of(table_id)},
                "version": 2, "req_id": random.randint(100, 99999),
                "context": {"os": "windows", "app_version": "1.0.20.1451",
                            "os_version": "10", "platform": "web",
                            "request_id": "".join(random.choice(
                                "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                                "0123456789") for _ in range(11))
                            + "-2c859b7ae1753bfe5d3893d099110ab4a8bf7443"}}
        tpl = base64.b64decode("".join(_TEMPLATE_FRAME_B64))
        frame = _pb_build([(f, wt, json.dumps(body, ensure_ascii=False,
                                             separators=(",", ":")).encode("utf-8")
                            if f == 8 else v) for f, wt, v in _pb_parse(tpl)])
        arr = ",".join(str(b) for b in frame)
        res = self.page.js(
            "(()=>{try{const s=(window.__fsPick?window.__fsPick():window.__wsSock);"
            "if(!s)return 'no-sock';"
            "if(s.readyState!==1)return 'not-open|'+s.readyState;"
            f"s.send(new Uint8Array([{arr}]).buffer);"
            "return 'sent|'+String(s.url).slice(0,70);}catch(e){return 'err|'+e}})()")
        if not str(res).startswith("sent"):
            raise RuntimeError(
                f"页面引擎 WebSocket 不可用（{res}）；连接清单="
                f"{self.page.js('window.__fsSockInfo?window.__fsSockInfo():\"n/a\"')}")
        self.last_sock = str(res).split("|", 1)[-1]
        # 等回执：ACCEPT_COMMIT 必须带我们的 signature；APPLY_FINISH 必须带来新版本号
        deadline = time.time() + timeout
        accepted = False
        while time.time() < deadline:
            time.sleep(0.15)          # 回执通常 <0.5s 到，细粒度轮询（原来固定 1s 白等）
            try:
                blob = self.page.js(
                    f"JSON.stringify((window.__wsRecv||[]).filter(f=>(f.n||0)>{n0})"
                    ".map(f=>f.s||('B'+f.b)))")
                items = json.loads(blob) if isinstance(blob, str) else []
            except Exception:
                continue
            for it in items:
                try:
                    raw = it.encode() if not it.startswith("B") else base64.b64decode(it[1:])
                    txt = raw.decode("utf-8", errors="ignore")
                except Exception:
                    continue
                if sig in txt and "ACCEPT_COMMIT" in txt:
                    accepted = True
                if "APPLY_FINISH" not in txt:
                    continue
                m2 = re.search(r'"token":"' + re.escape(table_id) + r'"[^}]*', txt)
                if not m2:
                    continue
                vs = re.findall(r'"version":(\d+)', txt)
                if vs and int(vs[-1]) > rev:          # 必须是「比当前更新」的版本才算数
                    self.revs[table_id] = int(vs[-1])
                    return True
        if accepted:
            raise RuntimeError(f"服务端已受理但未确认生效（{table_id} 的 localRev 仍是 {rev}）"
                               f"——本次操作很可能没落到表上")
        raise RuntimeError("未收到操作回执（服务端未确认）")

    def _app_of(self, table_id):
        for env, t in self.tables.items():
            if t["table_id"] == table_id:
                return t["app"]
        return self.cfg.get("app") or ""

    def _view_of(self, table_id, view_id=None):
        """取该表的 viewId（配置优先，其次从 base_url 的 view= 参数解析）"""
        if view_id:
            return view_id
        for _env, tt in self.tables.items():
            if tt.get("table_id") == table_id:
                if tt.get("view_id"):
                    return tt["view_id"]
                m = re.search(r"[?&]view=([A-Za-z0-9]+)", tt.get("base_url") or "")
                if m:
                    return m.group(1)
        return ""

    def del_records(self, table_id, record_ids, view_id=None, dry=False, app=None):
        """删除记录（格式来自对真实「删除一行」动作的 CDP 抓包，2026-09-14 验证通过）

        帧结构：
          [{"command":"DeleteRecordsV2","type":2,
            "actions":[{"action":"data.deleteRecordV2","type":2,
                        "tableId":...,"viewId":...,"recordId":<单数>}],"syncFlag":0}]
        ⚠ 键名必须是**单数 recordId**；写成 recordIds 数组会被服务端静默忽略
          （回执里照样有 ACCEPT_COMMIT，只能靠 APPLY_FINISH 的 version 递增判断真假）。
        """
        ids = [str(r) for r in (record_ids or []) if r]
        if not ids:
            return 0
        view = self._view_of(table_id, view_id)
        if dry:
            log(f"  [飞书] [试运行] 将删除 {len(ids)} 条记录：{', '.join(ids)}")
            return 0
        ops = {"command": "DeleteRecordsV2", "type": 2,
               "actions": [{"action": "data.deleteRecordV2", "type": 2,
                            "tableId": table_id, "viewId": view, "recordId": rid}
                           for rid in ids],
               "syncFlag": 0}
        self.send_ops(table_id, ops, app=app)
        log(f"  [飞书] 已删除 {len(ids)} 条记录")
        return len(ids)

    def page_error(self):
        """页面级的确定性错误（链接打不开/无权限/登录页）→ 返回人话提示，正常时返回 ''
        这类错误重试也没用，直接告诉用户去查账号/权限"""
        try:
            title = str(self.page.js("document.title") or "")
            txt = str(self.page.js(
                "(document.body&&document.body.innerText||'').slice(0,400)") or "")
        except Exception:
            return ""
        if "Page not found" in title or "页面不存在" in txt:
            return ("飞书返回「页面不存在」——当前登录的账号打不开这个链接。"
                    "请确认：① 链接域名与登录租户一致（如东风奕派的表要用 "
                    "dongfengyipai.feishu.cn 开头）② 该账号有这张表的访问权限；"
                    "可用主界面的「环境检查」里的浏览器登录一次正确账号再试")
        if "无权限" in txt or "申请权限" in txt or "Permission" in title:
            return "当前账号没有这张表的访问权限，请在飞书里申请/授予权限后再试"
        if "accounts.feishu.cn" in str(self.page.js("location.href") or ""):
            return "飞书登录态已失效，请重新扫码登录"
        return ""

    def goto_table(self, t, wait=90):
        """确保页面确实停在该表上（浏览器会被复用，可能停在别的表），并等到该表的版本号
        wait: 等版本号的最长秒数；**等不到只返回 False，不抛异常**（交给上层重试）
        """
        tid = t.get("table_id") or ""
        if not tid:
            return False
        cur = ""
        try:
            cur = str(self.page.js("location.href") or "")
        except Exception:
            pass
        if tid not in cur:
            self.revs.pop(tid, None)          # 丢掉旧版本号 → 强制等本表的新心跳
            log(f"  [飞书] 页面不在 {t.get('table_name') or tid}，切换中 …")
            try:
                self.page.js(f"location.href='{t['base_url']}'")
                time.sleep(8)
            except Exception as ex:
                log(f"  [飞书] 切换页面失败（{ex}）")
        try:
            if not self.revs.get(tid):
                self.wait_params(timeout=wait, need={tid})
        except Exception as ex:
            log(f"  [飞书] 等待 {tid} 的版本号失败（{ex}）")
        return bool(self.revs.get(tid))

    def write_task_records(self, task, day, records, dry=False):
        """按任务模板写记录（记录 = 若干字段的取值规则，值已解析好）
        records: [{"name": 记录名, "cells": {字段名: {"kind":…, "value":…}}}]
        返回 [(记录名, recordId, 是否成功)]
        字段 id 优先用任务里缓存的 schema（免得每次都要在页面里重新发现）；
        缓存里缺的字段名再用实时结果补齐。
        """
        if not self.revs.get(task.get("table_id")):
            # 提前拦下：没有版本号说明页面没就绪，连帧都发不出去（也不必提"回滚残留"）
            raise RuntimeError("未取到该表的版本号（页面未就绪/未登录），本次跳过")
        cached = task.get("schema") or {}
        fields = dict(cached.get("fields") or {})
        opts = dict(cached.get("options") or {})
        need = set()
        for rec in records:
            need |= set((rec.get("cells") or {}).keys())
        missing = [n for n in need if n not in fields]
        if not fields or missing:
            live = self.discover_schema(wait=False, table_id=task.get("table_id"))
            lf = live.get("fields") or {}
            for n in missing:
                if n in lf:
                    fields[n] = lf[n]
            for k, v in (live.get("options") or {}).items():
                opts.setdefault(k, v)
            if missing and not cached:
                log("  [飞书] 任务里没有字段缓存，已实时解析 %d 个字段" % len(lf))
            elif missing:
                got = [n for n in missing if n in fields]
                if got:
                    log("  [飞书] 缓存里缺 %s，已实时补齐" % "、".join(got))
        view_id = task.get("view_id") or self._view_of(task["table_id"])
        # 视图为空时服务端会「静默不接受」（收不到 APPLY_FINISH），先拦下来，避免误判为成功
        if not view_id:
            raise RuntimeError("该任务没有 viewId（链接里缺 view= 参数），请重新填上表格的完整链接")
        out = []
        live_fields = None                 # 选项匹配不上时惰性拉取的最新字段（含选项）
        self.last_missing = []
        for rec in records:
            name = rec.get("name") or "(未命名记录)"
            date_cells, other_cells, missing = {}, {}, []
            for fname, cell in (rec.get("cells") or {}).items():
                f = fields.get(fname)
                if not f or cell is None:
                    missing.append(fname)
                    continue
                if f.get("readonly"):
                    missing.append(f"{fname}(无编辑权限，跳过)")
                    continue
                fid = f.get("id")
                kind = field_kind(f.get("type"))
                if kind == "unsupported":
                    missing.append(f"{fname}({field_type_name(f.get('type'))}暂不支持)")
                    continue
                val = cell.get("value")
                if kind == "date":
                    if not isinstance(val, (int, float)):
                        try:
                            d = dt.datetime.strptime(str(val)[:10], "%Y-%m-%d").date()
                            val = int(dt.datetime.combine(d, dt.time()).timestamp() * 1000)
                        except Exception:
                            missing.append(f"{fname}(日期值无效)")
                            continue
                    date_cells[fid] = {"type": 5, "value": int(val)}
                elif kind == "option":
                    oid = _pick_option(f, val)
                    if not oid:
                        # 缓存里的选项可能过期/不全 → 实时拉一次字段（含选项）再试
                        if live_fields is None:
                            live_fields = (self.discover_schema(
                                wait=False, table_id=task.get("table_id")).get("fields") or {})
                            log("  [飞书] 有选项匹配不上，已实时刷新字段与选项后再试")
                        oid = _pick_option(live_fields.get(fname) or {}, val)
                    if not oid:
                        missing.append(f"{fname}(选项「{val}」不在该字段的选项里)")
                        continue
                    other_cells[fid] = {"type": 3, "value": oid}
                elif kind == "multi":
                    vals = val if isinstance(val, list) else [val]
                    oids = []
                    for x in vals:
                        o = _pick_option(f, x)
                        if not o:
                            if live_fields is None:
                                live_fields = (self.discover_schema(
                                    wait=False, table_id=task.get("table_id")).get("fields") or {})
                            o = _pick_option(live_fields.get(fname) or {}, x)
                        if not o:
                            oids = None
                            break
                        oids.append(o)
                    if not oids:
                        missing.append(f"{fname}(多选项不在该字段的选项里)")
                        continue
                    other_cells[fid] = {"type": 4, "value": oids}
                elif kind == "number":
                    try:
                        fv = float(val)
                    except (TypeError, ValueError):
                        missing.append(f"{fname}(不是数字)")
                    else:
                        # ⚠ 数字字段要保留小数：0.5 不能变成 0（只有整数才写 int）
                        other_cells[fid] = {"type": 2,
                                            "value": int(fv) if fv == int(fv) else fv}
                else:                          # text
                    other_cells[fid] = {"type": 1,
                                        "value": [{"type": "text", "text": str(val)}]}
            if missing:
                log(f"  [飞书] ⚠ {name}: 以下字段未写入 → {'、'.join(missing)}")
                for _m in missing:
                    self.last_missing.append("%s/%s" % (name, _m))
            if dry:
                flat = {k: v for k, v in list(date_cells.items()) + list(other_cells.items())}
                log(f"  [飞书] [彩排] {name}: {flat}")
                out.append((name, None, False))
                continue
            rec_id = "rec" + "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789")
                                     for _ in range(11))
            rank = "i" + _b36(int(time.time() * 1000) % (36 ** 6)).rjust(8, "0")
            add = {"command": "AddRecordsV2", "type": 2, "actions": [{
                "action": "data.addRecordV2", "type": 2, "tableId": task["table_id"],
                "viewId": view_id, "recordId": rec_id,
                "data": {"cellData": date_cells, "tableRank": rank,
                         "createdExtraInfo": {"name": task.get("user_name") or "自动登记",
                                              "enName": task.get("user_name") or "自动登记",
                                              "avatarUrl": ""}}}], "syncFlag": 0}
            setr = None
            if other_cells:
                setr = {"command": "SetRecord", "type": 2, "actions": [{
                    "action": "data.setRecord", "type": 2, "tableId": task["table_id"],
                    "viewId": view_id, "recordId": rec_id, "viewType": 1,
                    "data": other_cells}], "syncFlag": 0}
            ops_frame = [add] + ([setr] if setr else [])
            try:
                self.send_ops(task["table_id"], ops_frame, app=task.get("app"))
            except Exception as ex:
                # 空闲久了常见两类瞬时故障：连接刚重连、localRev 落后 → 纠正后重试一次
                log(f"  [飞书] ⚠ {name} 第一次发送未成功（{ex}）")
                try:
                    nv = self._latest_server_rev(task["table_id"])
                    cur = self.revs.get(task["table_id"]) or 0
                    if nv and nv > cur:
                        log(f"  [飞书] 检测到服务端版本已到 {nv}（本地 {cur}），同步后重试")
                        self.revs[task["table_id"]] = nv
                    else:
                        self.revs.pop(task["table_id"], None)
                        self.wait_params(timeout=25, need={task["table_id"]})
                    time.sleep(0.4)
                    self.send_ops(task["table_id"], ops_frame, app=task.get("app"))
                    log(f"  [飞书] 已写入 {day} {name}（重试成功）")
                except Exception as ex2:
                    log(f"  [飞书] ⚠ {name} 写入失败（{ex2}），回滚该条 …")
                    try:
                        self.del_records(task["table_id"], [rec_id], view_id=view_id,
                                         app=task.get("app"))
                        log("  [飞书] 已回滚本条")
                    except Exception as ex3:
                        log(f"  [飞书] ⚠ 回滚失败（{ex3}）；残留 recordId={rec_id}，"
                            f"可用「撤销今天登记」清理")
                    out.append((name, rec_id, False))
                    continue
            log(f"  [飞书] 已写入 {day} {name}")
            out.append((name, rec_id, True))
            time.sleep(0.2)
        self.last_schema = {"fields": fields, "options": opts}   # 供任务回填字段缓存
        return out


def _b36(n):
    alpha = "0123456789abcdefghijklmnopqrstuvwxyz"
    if n <= 0:
        return "0"
    s = ""
    while n:
        s = alpha[n % 36] + s
        n //= 36
    return s


def _no_proxy_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def feishu_web_configured(cfg):
    """网页模式是否已配置可用（至少一个环境的链接）"""
    web = cfg.get("feishu_web") or {}
    tabs = web.get("tables") or {}
    return any((t or {}).get("base_url") for t in tabs.values())


# ============================== 飞书填报任务（v4） ==============================
# 一个「填报任务」= 一张飞书表 + 若干条记录模板；每条模板 = 若干字段的取值规则。
# 字段规则按字段类型分四类：日期 / 选项(单选) / 文本 / 数字（其它类型留空不填）
FEISHU_FIELD_TYPES = {
    1: "文本", 2: "数字", 3: "单选", 4: "多选", 5: "日期", 7: "复选框",
    11: "人员", 13: "电话", 15: "超链接", 17: "附件", 18: "关联",
    19: "查找引用", 20: "公式", 21: "双向关联",
    1001: "创建时间", 1002: "最后更新时间", 1003: "创建人", 1004: "修改人",
    403: "无权限",
}


def close_feishu_browser(fe):
    """解析完成后关闭专属浏览器窗口（登录态保存在 profile 里，下次自动拉起不用重新扫码）"""
    try:
        _browser_cmd(int(fe.port), [("Browser.close", {})])
        log("[飞书] 已关闭解析用的浏览器窗口（登录态已保存，下次自动拉起）")
        return True
    except Exception as ex:
        log("[飞书] 关闭浏览器窗口失败（不影响解析结果）：%s" % ex)
        return False


def field_kind(ftype):
    """飞书字段类型 → 可配置类别（unsupported 的字段一律留空不写）
    ⚠ 创建时间/创建人/最后更新时间/修改人 是系统字段：形态像日期/人员但**不可写入**"""
    try:
        t = int(ftype or 0)
    except (TypeError, ValueError):
        t = 0
    if t in (1001, 1002, 1003, 1004):
        return "unsupported"
    if t == 5:
        return "date"
    if t == 3:
        return "option"
    if t == 4:
        return "multi"
    if t == 2:
        return "number"
    if t == 1:
        return "text"
    return "unsupported"


def _pick_option(field, val):
    """在该字段**自己的选项**里按名字找 optionId。
    ⚠ 不能用全局「选项名 → id」映射：不同字段可能有同名选项而 id 不同，
      用全局表会拿到别的字段的 id → 服务端忽略 → 字段留空（实测踩坑）。
    名字比较容忍首尾/中间空格与全角空格差异。"""
    key = str(val if val is not None else "").strip()
    if not key:
        return None
    cands = field.get("options") or []
    for o in cands:
        if str(o.get("name")) == key:
            return o.get("id")
    norm = key.replace(" ", "").replace("　", "")
    for o in cands:
        if str(o.get("name")).replace(" ", "").replace("　", "") == norm:
            return o.get("id")
    return None


def field_skip_reason(ftype):
    """不可写入的字段给一句人话解释（界面提示用）"""
    try:
        t = int(ftype or 0)
    except (TypeError, ValueError):
        t = 0
    if t == 403:
        return "无权限：需在飞书表格里给该字段授权后才能读取"
    if t in (1001, 1002):
        return "系统字段（自动生成时间），不可写入"
    if t in (1003, 1004):
        return "系统字段（记录创建人/修改人），不可写入"
    return "该类型暂不支持，将留空"


def field_type_name(ftype):
    try:
        return FEISHU_FIELD_TYPES.get(int(ftype or 0), f"类型{ftype}")
    except (TypeError, ValueError):
        return f"类型{ftype}"


# FineOps 取值来源（任务里「取自 FineOps」时可选）
TASK_SOURCES = [
    ("BI · 调度压力峰值", "调度压力", "BI"),
    ("FR · 调度压力峰值", "调度压力", "FR"),
    ("BI · 并发用户峰值", "并发用户", "BI"),
    ("FR · 并发用户峰值", "并发用户", "FR"),
]
TASK_SOURCE_LABELS = [s[0] for s in TASK_SOURCES]


def _match_source(label):
    """把来源标签映射到标准项。容错：空格差异、缺「峰值」、旧格式（如 "BI·调度压力"）"""
    s = str(label or "").strip()
    if not s:
        return None
    for p in TASK_SOURCES:                                   # 1) 精确
        if p[0] == s:
            return p
    low = s.replace(" ", "").replace("　", "").replace("·", "")
    for p in TASK_SOURCES:                                   # 2) 去空格/间隔符精确
        if p[0].replace(" ", "").replace("·", "") == low:
            return p
    env = next((e for e in ("BI", "FR") if e in s.upper()), None)   # 3) 模糊：环境 + 指标
    if not env:
        return None
    if "并发" in s or "用户" in s:
        metric = "并发用户"
    elif "调度" in s or "压力" in s:
        metric = "调度压力"
    else:
        return None
    return next((p for p in TASK_SOURCES if p[1] == metric and p[2] == env), None)


def resolve_source(cfg, label, day, fo_box=None, override=None):
    """按来源标签取当天的值：先读本地日累计，没有就实时查一次 FineOps
    fo_box: 长度 1 的 list，用于缓存 FineOps 会话（避免重复登录）"""
    pair = _match_source(label)
    if not pair:
        raise RuntimeError(
            "未知的取值来源：%s（可选：%s）" % (label, "、".join(TASK_SOURCE_LABELS)))
    label, metric, env = pair
    d0 = dt.datetime.combine(day, dt.time())
    d1 = dt.datetime.combine(day, dt.time(23, 59, 59))
    if metric == "调度压力":
        v = store_coverage(load_pressure_store(), d0, d1)[env]["max"]
        if v is None and override and override.get(env) is not None:
            v = override[env]
        if v is not None:
            return _as_int(v)
        mx, n, _t0, _t1 = _fo_of(cfg, fo_box).schedule_pressure(ENVS[env]["group"])
        log(f"  [取值] {label} 当天无累计，实时取 24h 峰值 = {mx}%")
        v = _as_int(mx)
        if v is not None:                     # 顺手记入日累计：同一天再执行就不用再查一次
            try:
                ps = load_pressure_store()
                store_daily_max(ps, day.isoformat(), {env: v})
                save_pressure_store(ps)
            except Exception:
                pass
        return v
    v = store_coverage(load_usercnt_store(), d0, d1)[env]["max"]
    if v is not None:
        return _as_int(v)
    st = int(d0.timestamp())
    info = _fo_of(cfg, fo_box).user_count_peak(ENVS[env]["group"], st * 1000,
                                              (st + 86399) * 1000)
    log(f"  [取值] {label} 当天无累计，实时取峰值 = {info.get('max')}")
    v = _as_int(info.get("max"))
    if v is not None:
        try:
            us = load_usercnt_store()
            store_daily_max(us, day.isoformat(), {env: v})
            save_usercnt_store(us)
        except Exception:
            pass
    return v


def _fo_of(cfg, fo_box):
    """复用 FineOps 会话（fo_box 为长度 1 的 list）"""
    if fo_box:
        if not fo_box[0]:
            fo_box[0] = FineOps(cfg).login()
        return fo_box[0]
    return FineOps(cfg).login()


def _task_table_meta(base_url):
    """从链接里拆出 app / table_id / view_id"""
    app = _feishu_parse_base(base_url or "")
    m = re.search(r"[?&]table=([A-Za-z0-9]+)", base_url or "")
    tid = m.group(1) if m else ""
    m = re.search(r"[?&]view=([A-Za-z0-9]+)", base_url or "")
    vid = m.group(1) if m else ""
    return app, tid, vid


def load_tasks(cfg):
    """取任务列表；为空时尝试从旧的两表配置迁移"""
    tasks = cfg.get("feishu_tasks")
    if tasks:
        if normalize_source_labels(cfg):
            try:
                save_config(cfg)
                log("[飞书] 已把任务里的旧「取值来源」标签规整为标准标签")
            except Exception:
                pass
        return tasks
    return migrate_feishu_tasks(cfg)


def normalize_source_labels(cfg):
    """把任务里旧的/写法不规范的来源标签改成标准标签（如 "BI·调度压力" → "BI · 调度压力峰值"）"""
    changed = False
    for t in (cfg.get("feishu_tasks") or []):
        for r in (t.get("records") or []):
            for _fn, rule in (r.get("values") or {}).items():
                if isinstance(rule, dict) and rule.get("mode") == "source":
                    p = _match_source(rule.get("value"))
                    if p and p[0] != rule.get("value"):
                        rule["value"] = p[0]
                        changed = True
    return changed


def migrate_feishu_tasks(cfg):
    """把旧的 feishu_web.tables（帆软BI 3 行 / 帆软Report 2 行）迁成两个预置任务"""
    tabs = (cfg.get("feishu_web") or {}).get("tables") or {}
    legacy = {
        "BI": ("帆软BI 每日巡检",
               [(FEISHU_CONTENT_PRESSURE, ("source", "BI · 调度压力峰值")),
                ("数据更新任务", ("text", "无失败任务")),
                ("定时调度任务", ("text", "无失败调度"))]),
        "FR": ("帆软Report 每日巡检",
               [(FEISHU_CONTENT_PRESSURE, ("source", "FR · 调度压力峰值")),
                ("定时调度任务", ("text", "无失败调度"))]),
    }
    out = []
    for env in ("BI", "FR"):
        t = tabs.get(env) or {}
        if not t.get("base_url"):
            continue
        name, rows = legacy[env]
        records = []
        for content, (mode, val) in rows:
            result_rule = ({"mode": "source", "value": val, "kind": "text"}
                           if mode == "source" else
                           {"mode": "manual", "value": val, "kind": "text"})
            records.append({"name": content, "values": {
                "巡检日期": {"mode": "today", "kind": "date"},
                "巡检内容": {"mode": "option", "value": content, "kind": "option"},
                "巡检结果": result_rule}})
        out.append({
            "id": f"legacy-{env.lower()}",
            "name": name,
            "enabled": True,
            "base_url": t["base_url"],
            "table_name": t.get("table_name") or env,
            "records": records,
        })
    return out


def new_task_id():
    return "t" + dt.datetime.now().strftime("%m%d%H%M%S")


def resolve_record(cfg, rec, day, fo_box=None, override=None):
    """把一条记录模板的规则解析成 {字段名: {"kind":…, "value":…}}"""
    cells = {}
    for fname, rule in (rec.get("values") or {}).items():
        rule = rule or {}
        mode = rule.get("mode") or "skip"
        if mode == "skip":
            continue
        kind = rule.get("kind") or "text"
        if kind == "date":
            if mode == "today":
                v = int(dt.datetime.combine(day, dt.time()).timestamp() * 1000)
            elif mode == "fixed":
                try:
                    d = dt.datetime.strptime(str(rule.get("value"))[:10], "%Y-%m-%d").date()
                except Exception:
                    log(f"  [飞书] ⚠ 字段「{fname}」的固定日期无效，跳过")
                    continue
                v = int(dt.datetime.combine(d, dt.time()).timestamp() * 1000)
            else:
                continue
        elif mode == "source":
            v = resolve_source(cfg, str(rule.get("value")), day, fo_box, override)
            if v is None:
                log(f"  [飞书] ⚠ 字段「{fname}」来源「{rule.get('value')}」当前无数据，跳过")
                continue
        else:                                  # option / manual
            v = rule.get("value")
            if v is None or v == "":
                continue
        cells[fname] = {"kind": kind, "value": v}
    return {"name": rec.get("name") or "", "cells": cells}


def push_inspection_web(cfg, day, pressures=None, dry=False, only_ids=None):
    """按任务列表登记（pressures 仅作为 BI/FR 调度压力的兜底来源）"""
    tasks = [t for t in load_tasks(cfg)
             if t.get("records") and (only_ids is None or t.get("id") in only_ids)]
    if not tasks:
        raise RuntimeError("没有可执行的飞书填报任务（请先在⑥区块添加任务）")
    enabled = [t for t in tasks if t.get("enabled")]
    if only_ids is None and not enabled:
        raise RuntimeError("所有飞书填报任务都未启用")

    fe = FeishuWeb(cfg.get("feishu_web") or {})
    ledger = load_feishu_ledger()
    key = day.isoformat()
    done, ids = ledger_read_day(ledger, key)
    fo_box = [None]
    total = 0
    started = False
    cfg_dirty = False        # 写成功后是否需要把字段缓存回填到配置
    for task in tasks:
        if only_ids is None and not task.get("enabled"):
            continue
        app, tid, vid = _task_table_meta(task.get("base_url"))
        if not tid:
            log(f"  [飞书/{task.get('name')}] ⚠ 任务里没解析出 table_id，跳过")
            continue
        t = dict(task, app=app, table_id=tid, view_id=task.get("view_id") or vid)
        done_names = set(done.get(task["id"]) or [])
        recs = [r for r in task["records"] if (r.get("name") or "") not in done_names]
        if not recs:
            log(f"  [飞书/{task.get('name')}] 今天已登记过，跳过")
            continue
        if not started:
            mode = fe.ensure_browser(t["base_url"])
            log(f"[飞书] 浏览器 {mode}（端口 {fe.port}）")
            fe.connect(t["base_url"])
            err = fe.page_error()          # 链接打不开/无权限 → 说清楚，别让用户猜
            if err:
                log(f"  [飞书/{task.get('name')}] ❌ {err}")
                continue
            try:
                fe.wait_params()
            except Exception as ex:
                log(f"  [飞书/{task.get('name')}] ⚠ {ex}")
                continue
            started = True
        if not fe.goto_table(t):
            err = fe.page_error()
            if err:
                log(f"  [飞书/{task.get('name')}] ❌ {err}")
                continue
            log(f"  [飞书/{task.get('name')}] ⚠ 未取到该表版本号（页面未加载完/未登录），本次跳过")
            continue
        planned = [resolve_record(cfg, r, day, fo_box, pressures) for r in recs]
        try:
            res = fe.write_task_records(t, day, planned, dry=dry)
        except Exception as ex:
            log(f"  [飞书/{task.get('name')}] ❌ 写入异常：{ex}")
            continue
        ok_names = [n for n, _r, ok in res if ok]
        if getattr(fe, "last_missing", None):
            log(f"  [飞书/{task.get('name')}] ⚠ 有 {len(fe.last_missing)} 个字段没写进去："
                f"{'；'.join(fe.last_missing[:6])}"
                f"（常见原因：选项名在当前表格里不存在，请点「编辑」看提示或重新解析表格）")
        if not dry and ok_names:
            done[task["id"]] = sorted(done_names | set(ok_names))
            ids.setdefault(task["id"], [])
            ids[task["id"]] += [r for _n, r, ok in res if ok and r]
            ledger_write_day(ledger, key, done, ids)
            save_feishu_ledger(ledger)
            if not task.get("schema") and fe.last_schema:
                task["schema"] = fe.last_schema      # 顺手把字段缓存回填给任务，下次编辑免解析
                cfg_dirty = True
        total += len(ok_names)
    if cfg_dirty and not dry:
        try:
            save_config(cfg)
            log("[飞书] 已把本次解析到的字段缓存写入任务（下次编辑不用重新解析）")
        except Exception as ex:
            log(f"[飞书] 字段缓存回填失败（不影响登记）：{ex}")
    if started and not dry and total:
        try:
            fe.page.js("setTimeout(()=>location.reload(),800);'ok'")
            log("[飞书] 已刷新页面（浏览器里可直接看到新行）")
        except Exception:
            pass
    return total


def undo_inspection_web(cfg, day, dry=False, only_ids=None):
    """撤销某天已登记的行（按本地台账记录的 recordId 删除）"""
    web = cfg.get("feishu_web") or {}
    ledger = load_feishu_ledger()
    key = day.isoformat()
    done, ids = ledger_read_day(ledger, key)
    if not any(ids.values()):
        raise RuntimeError(f"本地台账里没有 {key} 的 recordId 记录，无法撤销"
                           f"（只有工具写入的行才能撤销）")
    tasks = {t.get("id"): t for t in load_tasks(cfg)}
    fe = FeishuWeb(web)
    started = False
    removed = 0
    for tid_key, rec_ids in list(ids.items()):
        rec_ids = [r for r in rec_ids if r]
        if not rec_ids:
            continue
        if only_ids is not None and tid_key not in only_ids:
            continue
        task = tasks.get(tid_key)
        if not task:
            log(f"  [飞书] ⚠ 台账里的任务 {tid_key} 已不存在，无法撤销")
            continue
        app, table_id, vid = _task_table_meta(task.get("base_url"))
        t = dict(task, app=app, table_id=table_id, view_id=task.get("view_id") or vid)
        if not started:
            fe.ensure_browser(t["base_url"])
            fe.connect(t["base_url"])
            fe.wait_params()
            started = True
        if not fe.goto_table(t):
            log(f"  [飞书/{task.get('name')}] ⚠ 未取到该表版本号，跳过撤销")
            continue
        n = fe.del_records(table_id, rec_ids, view_id=t.get("view_id"), dry=dry,
                           app=app)
        removed += n
        if not dry:
            done[tid_key] = []
            ids[tid_key] = []
    if not dry:
        ledger_write_day(ledger, key, done, ids)
        save_feishu_ledger(ledger)
    if started and not dry and removed:
        try:
            fe.page.js("setTimeout(()=>location.reload(),800);'ok'")
        except Exception:
            pass
    return removed


def ledger_read_day(ledger, key):
    """读台账某天记录 → (content:{env:set}, ids:{env:list})；兼容旧的纯内容列表格式"""
    rec = ledger.get(key) or {}
    if isinstance(rec, dict) and ("content" in rec or "ids" in rec):
        content = {e: set(v or []) for e, v in (rec.get("content") or {}).items()}
        ids = {e: list(v or []) for e, v in (rec.get("ids") or {}).items()}
        return content, ids
    return {e: set(v or []) for e, v in rec.items()}, {}


def ledger_write_day(ledger, key, content, ids):
    ledger[key] = {"content": {e: sorted(v) for e, v in content.items() if v},
                   "ids": {e: list(v) for e, v in ids.items() if v}}


def clear_ledger_day(day):
    """作废某天的台账记录（表格里的行已被手工删除时用，之后可重新登记）"""
    led = load_feishu_ledger()
    led.pop(day.isoformat(), None)
    save_feishu_ledger(led)
    return day.isoformat()


if _TK_OK:
    class TaskEditor(tk.Toplevel):
        """添加/编辑一个飞书填报任务：解析表格 → 添加一行 → 就地逐字段配取值 → 保存"""

        def __init__(self, master, task=None):
            super().__init__(master)
            self.title("飞书填报任务")
            self.result = None
            src = task or {}
            self.schema = src.get("schema") or {"fields": {}, "options": {}}
            if not isinstance(self.schema.get("fields"), dict):
                self.schema = {"fields": {}, "options": {}}
            self.records = [{"name": r.get("name") or "", "values": dict(r.get("values") or {})}
                            for r in (src.get("records") or [])]
            self.cur = 0
            self.base_url = src.get("base_url", "")
            self.table_name = src.get("table_name", "")
            self._orig_id = src.get("id") or ""
            self._rows = {}            # fname -> {"kind", "widgets", "vars"}

            pad = dict(padx=6, pady=4)
            # 顶部：任务名 / 链接 / 解析（独立 frame，不和左右两栏共享列宽）
            top = ttk.Frame(self); top.pack(side="top", fill="x", padx=8, pady=(8, 0))
            ttk.Label(top, text="任务名").grid(row=0, column=0, sticky="e", **pad)
            self.e_name = ttk.Entry(top, width=30)
            self.e_name.grid(row=0, column=1, sticky="we", **pad)
            self.v_on = tk.BooleanVar(value=bool(src.get("enabled", True)))
            ttk.Checkbutton(top, text="启用（每天自动执行）", variable=self.v_on).grid(
                row=0, column=2, sticky="w", **pad)
            self.e_name.insert(0, src.get("name") or "新任务")

            ttk.Label(top, text="表格链接").grid(row=1, column=0, sticky="e", **pad)
            self.e_url = ttk.Entry(top, width=46)
            self.e_url.grid(row=1, column=1, sticky="we", **pad)
            self.e_url.insert(0, self.base_url)
            ttk.Button(top, text="解析表格", command=self.parse_table).grid(
                row=1, column=2, **pad)
            self.lbl = ttk.Label(top, text="（填好链接后点「解析表格」）")
            self.lbl.grid(row=2, column=0, columnspan=3, sticky="w", **pad)
            top.grid_columnconfigure(1, weight=1)

            # 底部按钮（先 pack 占住底边）
            bbar = ttk.Frame(self)
            bbar.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
            ttk.Button(bbar, text="保存任务", command=self.save).pack(side="right", padx=4)
            ttk.Button(bbar, text="取消", command=self.destroy).pack(side="right", padx=4)

            # 主体：左（记录列表）+ 右（字段取值，吃掉全部剩余宽度）
            body = ttk.Frame(self)
            body.pack(side="top", fill="both", expand=True, padx=8, pady=4)

            lf = ttk.LabelFrame(body, text="要写入的行（一行 = 一条记录）")
            lf.pack(side="left", anchor="nw", fill="y", padx=(0, 6))
            self.lb = tk.Listbox(lf, width=16, height=12, exportselection=False)
            self.lb.pack(side="top", fill="both", expand=True, padx=4, pady=4)
            self.lb.bind("<<ListboxSelect>>", lambda e: self.on_pick())
            bf = ttk.Frame(lf); bf.pack(fill="x", padx=4, pady=(0, 4))
            for i, (txt, cmd) in enumerate((("添加行", self.add_record),
                                            ("复制", self.copy_record),
                                            ("改名", self.rename_record),
                                            ("删除", self.del_record))):
                ttk.Button(bf, text=txt, command=cmd, width=5).grid(
                    row=i // 2, column=i % 2, sticky="we", padx=2, pady=2)
            bf.grid_columnconfigure(0, weight=1)
            bf.grid_columnconfigure(1, weight=1)

            rf = ttk.LabelFrame(body, text="当前这一行的字段取值")
            rf.pack(side="left", fill="both", expand=True)
            self.row_lbl = ttk.Label(rf, text="（先解析表格）")
            self.row_lbl.pack(side="top", anchor="w", padx=4, pady=(2, 0))
            wrap = ttk.Frame(rf); wrap.pack(fill="both", expand=True, padx=2, pady=2)
            self.f_canvas = tk.Canvas(wrap, highlightthickness=0, borderwidth=0)
            vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.f_canvas.yview)
            self.f_canvas.configure(yscrollcommand=vsb.set)
            hsb = ttk.Scrollbar(wrap, orient="horizontal", command=self.f_canvas.xview)
            self.f_canvas.configure(xscrollcommand=hsb.set)
            vsb.pack(side="right", fill="y")
            hsb.pack(side="bottom", fill="x")
            self.f_canvas.pack(side="left", fill="both", expand=True)
            self.f_inner = ttk.Frame(self.f_canvas)
            self._fwin = self.f_canvas.create_window((0, 0), window=self.f_inner, anchor="nw")
            self.f_inner.bind("<Configure>",
                              lambda e: self.f_canvas.configure(
                                  scrollregion=self.f_canvas.bbox("all")))
            # 内容比可视区宽时保留内容宽度 → 横向滚动条可用
            self.f_canvas.bind(
                "<Configure>",
                lambda e: self.f_canvas.itemconfigure(
                    self._fwin, width=max(e.width, self.f_inner.winfo_reqwidth())))
            self.f_canvas.bind("<MouseWheel>",
                               lambda e: self.f_canvas.yview_scroll(
                                   -3 if e.delta > 0 else 3, "units"))

            self.f_canvas.bind("<MouseWheel>", self._wheel_fields)
            self.lb.bind("<MouseWheel>", self._wheel_list)

            self.refresh_records()
            cached_tid = (self.schema or {}).get("table_id") or ""
            now_tid = _task_table_meta(self.base_url or "")[1] if self.base_url else ""
            if self.schema.get("fields") and cached_tid and now_tid and cached_tid != now_tid:
                # 缓存是另一张表的字段（换过链接）→ 不能拿来配，要求重新解析
                self.schema = {"fields": {}, "options": {}}
                self.lbl.config(text="⚠ 缓存里的字段属于另一张表（链接换过了），请点「解析表格」重新解析")
            elif self.schema.get("fields"):
                # 任务里带了字段缓存 → 直接可用，不必重新解析
                self._build_field_rows()
                self._load_current()
                miss = self._missing_cached_fields()
                # 同一张表内字段名不会重复 → 出现 "(2)" 说明缓存混进了同 base 其它表的字段
                # （「无权限访问字段(2)」这类同表占位字段不算，它们本来就会重名）
                dup = [n for n, f in (self.schema.get("fields") or {}).items()
                       if n.endswith(")") and "(" in n
                       and field_kind(f.get("type")) != "unsupported"]
                if dup:
                    self.lbl.config(
                        text="⚠ 缓存里的字段有重名（%s…），可能混进了同一文档里其它表的字段，"
                             "请点「解析表格」刷新一次" % "、".join(dup[:3]))
                else:
                    self.lbl.config(
                        text="✅ 已用缓存的 %d 个字段，可直接配置%s；字段有变动时点「解析表格」刷新"
                             % (len(self.schema["fields"]),
                                ("（⚠ 缓存里没有：%s）" % "、".join(miss)) if miss else ""))
            # 窗口尺寸按屏幕自适应（高分屏/缩放设备也显示完整，且不超出屏幕）
            try:
                sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
                gw = min(1100, max(680, sw - 120))
                gh = min(720, max(470, sh - 130))
                self.geometry("%dx%d+%d+%d" % (
                    gw, gh, max(10, (sw - gw) // 2), max(10, (sh - gh) // 3)))
            except Exception:
                self.geometry("900x640")
            try:
                self.minsize(680, 460)
            except Exception:
                pass
            self.transient(master)
            self.grab_set()
            try:
                self.resizable(True, True)
            except Exception:
                pass

        # ---------- 解析 ----------
        def parse_table(self):
            url = self.e_url.get().strip()
            if not url:
                messagebox.showinfo("飞书", "请先填表格链接")
                return
            self.lbl.config(text="正在打开浏览器并解析表格 …")
            cfg = load_config()

            def go():
                fe = FeishuWeb(cfg.get("feishu_web") or {})
                last = ""
                for attempt in range(1, 4):        # 未成功自动重试，最多 3 次
                    try:
                        fe.ensure_browser(url)
                        fe.connect(url)
                        err = fe.page_error()      # 链接打不开/无权限 → 重试无意义，直接报错
                        if err:
                            last = err
                            break
                        fe.wait_params(timeout=30)
                        app, tid, vid = _task_table_meta(url)
                        t = {"base_url": url, "table_id": tid, "view_id": vid, "table_name": ""}
                        if not fe.goto_table(t, wait=30):
                            raise RuntimeError("没等到该表的版本号（页面还在加载/未登录）")
                        err = fe.page_error()
                        if err:
                            last = err
                            break
                        schema = fe.discover_schema(timeout=40, table_id=tid)
                        if not (schema.get("fields") or {}):
                            raise RuntimeError("没解析到字段（页面可能未加载完）")
                        close_feishu_browser(fe)   # 成功 → 关掉解析用的浏览器窗口
                        self.after(0, lambda s=schema: self.on_parsed(s, url, tid))
                        return
                    except Exception as ex:
                        last = str(ex)
                        log("[飞书] 第 %d 次解析未成功：%s" % (attempt, last))
                        if attempt < 3:
                            self.after(0, lambda a=attempt: self.lbl.config(
                                text="第 %d 次解析未成功，自动重试 …" % a))
                            time.sleep(2)
                self.after(0, lambda: self.lbl.config(text="❌ 解析失败：" + last))
                log("[飞书] 解析表格失败：" + last)
            import threading
            threading.Thread(target=go, daemon=True).start()

        def on_parsed(self, schema, url, tid):
            self.schema = schema
            self.base_url = url
            if not self.e_url.get().strip():
                self.e_url.delete(0, "end")
                self.e_url.insert(0, url)
            fl = schema.get("fields") or {}
            self.table_name = tid
            self.lbl.config(text="✅ 已解析 %d 个字段（解析浏览器已关闭）。左侧「添加行」= 新增一条记录，右侧逐字段配取值。"
                            % len(fl))
            if not self.records:
                self.records = [{"name": "记录1", "values": {}}]
            self._build_field_rows()
            self.refresh_records()
            self._load_current()

        # ---------- 滚轮 ----------
        def _wheel_fields(self, ev):
            self.f_canvas.yview_scroll(-3 if getattr(ev, "delta", 0) > 0 else 3, "units")
            return "break"

        def _wheel_list(self, ev):
            self.lb.yview_scroll(-2 if getattr(ev, "delta", 0) > 0 else 2, "units")
            return "break"

        def _bind_wheel_tree(self, w):
            """把滚轮事件挂到字段区所有子控件上（否则鼠标悬停在输入框上时滚不动）"""
            try:
                w.bind("<MouseWheel>", self._wheel_fields)
                for c in w.winfo_children():
                    self._bind_wheel_tree(c)
            except Exception:
                pass

        # ---------- 记录列表 ----------
        def _missing_cached_fields(self):
            """记录模板里用到、但缓存 schema 里没有的字段名"""
            have = set((self.schema.get("fields") or {}).keys())
            used = set()
            for r in self.records:
                used |= set((r.get("values") or {}).keys())
            return sorted(used - have)

        def refresh_records(self):
            self.lb.delete(0, "end")
            for i, r in enumerate(self.records):
                self.lb.insert("end", "%d. %s" % (i + 1, r.get("name") or "(未命名)"))
            if 0 <= self.cur < len(self.records):
                self.lb.selection_clear(0, "end")
                self.lb.selection_set(self.cur)
            self.row_lbl.config(text=self._row_title())

        def on_pick(self):
            sel = self.lb.curselection()
            if sel and int(sel[0]) != self.cur:
                self._collect_current()
                self.cur = int(sel[0])
                self._load_current()

        def add_record(self):
            self._collect_current()
            n = len(self.records) + 1
            rec = {"name": "记录%d" % n, "values": {}}
            for fname, f in (self.schema.get("fields") or {}).items():
                if field_kind(f.get("type")) == "date":
                    rec["values"][fname] = {"mode": "today", "kind": "date"}
            self.records.append(rec)
            self.cur = len(self.records) - 1
            self.refresh_records(); self._load_current()

        def copy_record(self):
            self._collect_current()
            if not self.records:
                return
            import copy as _copy
            r = _copy.deepcopy(self.records[self.cur])
            r["name"] = (r.get("name") or "记录") + "-副本"
            self.records.insert(self.cur + 1, r)
            self.cur += 1
            self.refresh_records(); self._load_current()

        def rename_record(self):
            if not self.records:
                return
            cur = self.records[self.cur].get("name") or ""
            dlg = SimplePrompt(self, "记录名", cur)
            self.wait_window(dlg)
            if dlg.result is not None:
                self.records[self.cur]["name"] = dlg.result
                self.refresh_records()

        def del_record(self):
            self._collect_current()
            if len(self.records) <= 1:
                messagebox.showinfo("飞书", "至少保留一条记录")
                return
            self.records.pop(self.cur)
            self.cur = max(0, self.cur - 1)
            self.refresh_records(); self._load_current()

        # ---------- 字段行（就地编辑；每个字段两行：①取值方式 ②值输入） ----------
        def _build_field_rows(self):
            for w in self.f_inner.winfo_children():
                w.destroy()
            self._rows = {}
            fl = self.schema.get("fields") or {}
            r = 0
            for fname, f in fl.items():
                kind = field_kind(f.get("type"))
                if kind != "unsupported" and f.get("readonly"):
                    kind = "readonly"              # 我没有编辑权限的字段：不参与配置
                e = {"kind": kind, "widgets": {}, "vars": {}}
                ttk.Label(self.f_inner, text=fname, width=10, anchor="w").grid(
                    row=r, column=0, sticky="nw", padx=(4, 2), pady=(5, 0))
                ttk.Label(self.f_inner, text=field_type_name(f.get("type")), width=4,
                          anchor="w").grid(row=r, column=1, sticky="nw", padx=2, pady=(5, 0))
                box = ttk.Frame(self.f_inner)          # 第 1 行：取值方式
                box.grid(row=r, column=2, sticky="w", padx=4, pady=(2, 0))
                vbox = ttk.Frame(self.f_inner)         # 第 2 行：值输入
                vbox.grid(row=r + 1, column=2, sticky="w", padx=(4, 4), pady=(1, 6))
                e["box"] = box
                if kind == "readonly":
                    ttk.Label(box, text="— 无编辑权限（只读字段），将留空 —").pack(
                        side="left", anchor="w")
                elif kind == "date":
                    vm = tk.StringVar(value="today"); e["vars"]["mode"] = vm
                    vv = tk.StringVar(value=dt.date.today().isoformat()); e["vars"]["val"] = vv
                    ttk.Radiobutton(box, text="今天", value="today", variable=vm).pack(side="left")
                    ttk.Radiobutton(box, text="固定", value="fixed", variable=vm).pack(
                        side="left", padx=(8, 0))
                    ttk.Radiobutton(box, text="不填", value="skip", variable=vm).pack(
                        side="left", padx=(8, 0))
                    ttk.Label(vbox, text="固定日期:").pack(side="left")
                    ent = ttk.Entry(vbox, textvariable=vv, width=12)
                    ent.pack(side="left")
                    ttk.Label(vbox, text="（YYYY-MM-DD）").pack(side="left", padx=6)
                    e["widgets"]["entry"] = ent

                    def _sync_date(mv=vm, en=ent):
                        try:
                            en.config(state=("normal" if mv.get() == "fixed" else "disabled"))
                        except Exception:
                            pass
                    # ⚠ 必须把函数对象固化进 lambda 默认参数：否则所有字段的 trace 都引用
                    #   循环结束后指向的「最后一个」sync 函数 → 联动错乱（点 A 的 radio 却改 B 的控件）
                    _f = _sync_date
                    vm.trace_add("write", lambda *a, fn=_f: fn())
                    e["sync"] = _f
                    _f()
                elif kind == "option":
                    opts = [o.get("name") for o in (f.get("options") or [])]
                    vv = tk.StringVar(value=""); e["vars"]["val"] = vv
                    ttk.Label(box, text="选项:").pack(side="left")
                    ttk.Combobox(box, textvariable=vv, values=["(不填)"] + opts,
                                 state="readonly", width=24).pack(side="left")
                    if not opts:
                        ttk.Label(box, text="⚠ 没解析到选项（加选项后重新解析）").pack(
                            side="left", padx=6)
                elif kind == "multi":
                    opts = [o.get("name") for o in (f.get("options") or [])]
                    lst = tk.Listbox(vbox, selectmode="extended",
                                     height=min(4, max(1, len(opts))), width=24,
                                     exportselection=False)
                    for o in opts:
                        lst.insert("end", o)
                    lst.pack(side="left", anchor="w")
                    e["widgets"]["val"] = lst
                    ttk.Label(vbox, text="（Ctrl 可多选；不选=不填）").pack(
                        side="left", padx=6)
                elif kind in ("text", "number"):
                    vm = tk.StringVar(value="manual"); e["vars"]["mode"] = vm
                    vv = tk.StringVar(value=""); e["vars"]["val"] = vv
                    vs = tk.StringVar(value=TASK_SOURCE_LABELS[0]); e["vars"]["src"] = vs
                    ttk.Radiobutton(box, text="自定义", value="manual", variable=vm).pack(
                        side="left")
                    ttk.Radiobutton(box, text="指标", value="source",
                                    variable=vm).pack(side="left", padx=(8, 0))
                    ttk.Radiobutton(box, text="不填", value="skip", variable=vm).pack(
                        side="left", padx=(8, 0))
                    ent = ttk.Entry(vbox, textvariable=vv, width=12)
                    ent.pack(side="left", padx=(0, 8))
                    cb = ttk.Combobox(vbox, textvariable=vs, values=TASK_SOURCE_LABELS,
                                      state="readonly", width=17)
                    cb.pack(side="left")
                    e["widgets"]["entry"] = ent
                    e["widgets"]["cb"] = cb

                    def _sync_txt(mv=vm, en=ent, bx=cb):
                        try:
                            m = mv.get()
                            en.config(state=("normal" if m == "manual" else "disabled"))
                            bx.config(state=("readonly" if m == "source" else "disabled"))
                        except Exception:
                            pass
                    _f = _sync_txt                   # 同理：把函数对象固化，避免闭包晚绑定
                    vm.trace_add("write", lambda *a, fn=_f: fn())
                    e["sync"] = _f
                    _f()
                else:
                    ttk.Label(box, text="— " + field_skip_reason(f.get("type")) + " —").pack(
                        side="left", anchor="w")
                self._rows[fname] = e
                r += 2
            if not fl:
                ttk.Label(self.f_inner, text="（解析表格后这里会列出字段，逐行配置）").grid(
                    row=0, column=0, columnspan=3, sticky="w", padx=6, pady=6)
            self._bind_wheel_tree(self.f_inner)

        def _row_title(self):
            if not (0 <= self.cur < len(self.records)):
                return "（先解析表格）"
            r = self.records[self.cur]
            return "正在配置：第 %d 行「%s」" % (self.cur + 1, r.get("name") or "(未命名)")

        def _collect_current(self):
            """把控件里的取值写回 self.records[self.cur]
            ⚠ 「不填」也要显式写成 {"mode":"skip"}：否则保存后再次打开无法区分
              「用户明确选了不填」和「从未配置」，会被重置成默认值"""
            if not (0 <= self.cur < len(self.records)):
                return
            values = {}
            for fname, e in self._rows.items():
                kind = e["kind"]
                if kind in ("readonly", "unsupported"):
                    continue
                rule = {"mode": "skip", "kind": kind}
                if kind == "date":
                    m = e["vars"]["mode"].get()
                    if m == "today":
                        rule = {"mode": "today", "kind": "date"}
                    elif m == "fixed":
                        v = (e["vars"]["val"].get() or "").strip()
                        rule = ({"mode": "fixed", "kind": "date", "value": v} if v
                                else {"mode": "skip", "kind": "date"})
                elif kind == "option":
                    v = (e["vars"]["val"].get() or "").strip()
                    if v and v != "(不填)":
                        rule = {"mode": "manual", "kind": "option", "value": v}
                elif kind == "multi":
                    lst = e["widgets"]["val"]
                    vals = [lst.get(i) for i in lst.curselection()]
                    if vals:
                        rule = {"mode": "manual", "kind": "multi", "value": vals}
                elif kind in ("text", "number"):
                    m = e["vars"]["mode"].get()
                    if m == "manual":
                        v = (e["vars"]["val"].get() or "").strip()
                        rule = ({"mode": "manual", "kind": kind, "value": v} if v
                                else {"mode": "skip", "kind": kind})
                    elif m == "source":
                        rule = {"mode": "source", "kind": kind,
                                "value": e["vars"]["src"].get()}
                values[fname] = rule
            self.records[self.cur]["values"] = values

        def _load_current(self):
            rec = self.records[self.cur] if (0 <= self.cur < len(self.records)) else {}
            values = rec.get("values") or {}
            for fname, e in self._rows.items():
                rule = values.get(fname) or {}
                kind = e["kind"]
                if kind == "date":
                    e["vars"]["mode"].set(rule.get("mode") or "today")
                    e["vars"]["val"].set(str(rule.get("value") or dt.date.today().isoformat()))
                elif kind == "option":
                    e["vars"]["val"].set(str(rule.get("value") or "(不填)"))
                elif kind == "multi":
                    lst = e["widgets"]["val"]
                    lst.selection_clear(0, "end")
                    opts = [lst.get(i) for i in range(lst.size())]
                    for v in (rule.get("value") or []):
                        if v in opts:
                            lst.selection_set(opts.index(v))
                elif kind in ("text", "number"):
                    m = rule.get("mode") or "manual"
                    e["vars"]["mode"].set(m)
                    if m == "source":
                        p = _match_source(rule.get("value"))
                        e["vars"]["src"].set(p[0] if p else TASK_SOURCE_LABELS[0])
                        e["vars"]["val"].set("")
                    else:
                        e["vars"]["val"].set(str(rule.get("value") or ""))
                sy = e.get("sync")
                if sy:                             # 按取值方式灰化/启用值控件
                    sy()
            self.row_lbl.config(text=self._row_title())

        # ---------- 保存 ----------
        def save(self):
            self._collect_current()
            name = self.e_name.get().strip() or "未命名任务"
            url = self.e_url.get().strip()
            if not url:
                messagebox.showinfo("飞书", "请填表格链接")
                return
            if not self.schema.get("fields"):
                if not messagebox.askyesno("飞书", "还没解析表格（字段未识别），仍要保存吗？"):
                    return
            app, tid, vid = _task_table_meta(url)
            if not tid:
                messagebox.showinfo("飞书", "链接里没有 table= 参数，请用表格页的完整链接")
                return
            records = [r for r in self.records
                       if any((c or {}).get("mode") != "skip"
                              for c in (r.get("values") or {}).values())]
            if not records:
                messagebox.showinfo("飞书", "至少给一行配置一个要写入的字段（当前每行都是「不填」）")
                return
            # 校验选项：值必须在该字段自己的选项里，否则执行时会被静默留空
            fl = self.schema.get("fields") or {}
            bad = []
            for r in records:
                for fname, rule in (r.get("values") or {}).items():
                    if (rule or {}).get("mode") != "manual":
                        continue
                    f = fl.get(fname) or {}
                    if field_kind(f.get("type")) != "option":
                        continue
                    if not _pick_option(f, (rule or {}).get("value")):
                        bad.append("%s=%s" % (fname, (rule or {}).get("value")))
            if bad:
                if not messagebox.askyesno(
                        "飞书", "以下选项在当前表格的字段里找不到，执行时这一格会留空：\n\n"
                                + "、".join(sorted(set(bad))[:8])
                                + "\n\n可点「解析表格」刷新选项后再配。仍要保存吗？"):
                    return
            self.result = {
                "id": self._orig_id or new_task_id(),
                "name": name,
                "enabled": bool(self.v_on.get()),
                "base_url": url,
                "table_name": self.table_name or tid,
                "view_id": vid,
                "records": records,
            }
            if self.schema.get("fields"):        # 顺手把字段缓存存进任务，下次编辑不用重新解析
                self.result["schema"] = {
                    "fields": {n: {"id": f.get("id"), "type": f.get("type"),
                                   "options": [{"name": o.get("name"), "id": o.get("id")}
                                               for o in (f.get("options") or [])]}
                               for n, f in (self.schema.get("fields") or {}).items()},
                    "options": dict(self.schema.get("options") or {}),
                    "table_id": self.schema.get("table_id") or tid,
                }
            self.destroy()
    class SimplePrompt(tk.Toplevel):
        """单行输入小对话框"""

        def __init__(self, master, title, initial=""):
            super().__init__(master)
            self.title(title)
            self.result = None
            pad = dict(padx=8, pady=6)
            self.e = ttk.Entry(self, width=30)
            self.e.grid(row=0, column=0, columnspan=2, sticky="we", **pad)
            self.e.insert(0, initial)
            self.e.focus_set()
            ttk.Button(self, text="确定", command=self.ok).grid(row=1, column=0, sticky="e", **pad)
            ttk.Button(self, text="取消", command=self.destroy).grid(row=1, column=1, sticky="w", **pad)
            self.bind("<Return>", lambda e: self.ok())
            self.transient(master)
            self.grab_set()

        def ok(self):
            self.result = self.e.get().strip()
            self.destroy()

    class RuleEditor(tk.Toplevel):
        """配置单个字段的取值规则"""

        def __init__(self, master, fname, field, kind, rule=None):
            super().__init__(master)
            self.title(f"字段取值 · {fname}")
            self.result = None
            self.kind = kind
            rule = rule or {}
            pad = dict(padx=8, pady=5)
            ttk.Label(self, text=f"字段「{fname}」（{field_type_name(field.get('type'))}）").grid(
                row=0, column=0, columnspan=3, sticky="w", **pad)
            self.v_mode = tk.StringVar(value=rule.get("mode") or "skip")
            self.e_val = None
            self.cb = None
            self.lb = None

            if kind == "date":
                ttk.Radiobutton(self, text="取今天", value="today", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="固定日期", value="fixed", variable=self.v_mode).grid(
                    row=2, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="不填", value="skip", variable=self.v_mode).grid(
                    row=3, column=0, sticky="w", **pad)
                self.e_val = ttk.Entry(self, width=16)
                self.e_val.grid(row=2, column=1, sticky="w", **pad)
                self.e_val.insert(0, str(rule.get("value") or dt.date.today().isoformat()))
                ttk.Label(self, text="（YYYY-MM-DD，按当天 00:00 写入）").grid(
                    row=2, column=2, sticky="w", **pad)
            elif kind == "option":
                opts = [o.get("name") for o in (field.get("options") or [])]
                ttk.Radiobutton(self, text="选择选项", value="manual", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="不填", value="skip", variable=self.v_mode).grid(
                    row=2, column=0, sticky="w", **pad)
                self.cb = ttk.Combobox(self, values=opts, width=30, state="readonly")
                self.cb.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
                self.cb.set(rule.get("value") if rule.get("value") in opts
                            else (opts[0] if opts else ""))
                if not opts:
                    ttk.Label(self, text="⚠ 该字段没解析到选项（可在表格里给字段加几个选项后重新解析）").grid(
                        row=3, column=0, columnspan=3, sticky="w", **pad)
            elif kind == "multi":
                opts = [o.get("name") for o in (field.get("options") or [])]
                ttk.Radiobutton(self, text="选择多个", value="manual", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="不填", value="skip", variable=self.v_mode).grid(
                    row=2, column=0, sticky="w", **pad)
                self.lb = tk.Listbox(self, selectmode="extended", height=5, width=30)
                for o in opts:
                    self.lb.insert("end", o)
                self.lb.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
                for i, o in enumerate(opts):
                    if o in (rule.get("value") or []):
                        self.lb.selection_set(i)
            else:                                   # text / number
                ttk.Radiobutton(self, text="自定义值", value="manual", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="取自 FineOps 指标", value="source",
                                variable=self.v_mode).grid(row=2, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="不填", value="skip", variable=self.v_mode).grid(
                    row=3, column=0, sticky="w", **pad)
                self.e_val = ttk.Entry(self, width=26)
                self.e_val.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
                self.cb = ttk.Combobox(self, values=TASK_SOURCE_LABELS, width=26, state="readonly")
                self.cb.grid(row=2, column=1, columnspan=2, sticky="w", **pad)
                self.cb.set(str(rule.get("value")) if rule.get("mode") == "source"
                            else TASK_SOURCE_LABELS[0])
                if rule.get("mode") != "source":
                    self.e_val.insert(0, str(rule.get("value") or ""))
            ttk.Button(self, text="确定", command=self.ok).grid(row=9, column=1, sticky="e", **pad)
            ttk.Button(self, text="取消", command=self.destroy).grid(row=9, column=2, sticky="w", **pad)
            self.transient(master)
            self.grab_set()

        def ok(self):
            m = self.v_mode.get()
            k = self.kind
            if m == "skip":
                self.result = {"mode": "skip"}
            elif k == "date":
                if m == "today":
                    self.result = {"mode": "today", "kind": "date"}
                else:
                    v = (self.e_val.get() or "").strip()
                    try:
                        dt.datetime.strptime(v[:10], "%Y-%m-%d")
                    except Exception:
                        messagebox.showinfo("飞书", "日期格式应为 YYYY-MM-DD")
                        return
                    self.result = {"mode": "fixed", "kind": "date", "value": v[:10]}
            elif k == "option":
                v = (self.cb.get() or "").strip()
                if not v:
                    messagebox.showinfo("飞书", "请选择选项")
                    return
                self.result = {"mode": "manual", "kind": "option", "value": v}
            elif k == "multi":
                vals = [self.lb.get(i) for i in self.lb.curselection()]
                if not vals:
                    messagebox.showinfo("飞书", "请至少选一个选项")
                    return
                self.result = {"mode": "manual", "kind": "multi", "value": vals}
            else:
                if m == "source":
                    self.result = {"mode": "source", "kind": k, "value": self.cb.get()}
                else:
                    v = (self.e_val.get() or "").strip()
                    if not v:
                        messagebox.showinfo("飞书", "请填值")
                        return
                    if k == "number":
                        try:
                            float(v)
                        except Exception:
                            messagebox.showinfo("飞书", "数字字段请填数字")
                            return
                    self.result = {"mode": "manual", "kind": k, "value": v}
            self.destroy()


# ============================== 图形界面 ==============================
def gui_main():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, scrolledtext

    # 高 DPI（Windows 缩放 >100%）下声明 DPI 感知，避免系统拉伸导致模糊/尺寸失真
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    cfg = load_config()

    # ---------- 日期选择控件（tkinter 无内置日期选择器，自己画个月历） ----------
    import calendar as _cal

    def _date_popup(parent, on_pick, initial: dt.date):
        top = tk.Toplevel(parent)
        top.title("选择日期")
        top.transient(parent.winfo_toplevel())
        top.resizable(False, False)
        top.attributes("-topmost", True)
        cur = {"y": initial.year, "m": initial.month}
        tf = ttk.Frame(top); tf.pack(fill="both", expand=True, padx=6, pady=6)
        hdr = ttk.Frame(tf); hdr.pack(fill="x")
        lbl = ttk.Label(hdr, width=16, anchor="center")
        grid = ttk.Frame(tf); grid.pack()

        def redraw():
            lbl.config(text=f"{cur['y']} 年 {cur['m']} 月")
            for c in grid.winfo_children():
                c.destroy()
            for i, d in enumerate("一二三四五六日"):
                ttk.Label(grid, text=d, width=4, anchor="center").grid(row=0, column=i)
            first_wd, ndays = _cal.monthrange(cur["y"], cur["m"])
            r, c0 = 1, first_wd
            for day in range(1, ndays + 1):
                ttk.Button(grid, text=str(day), width=4,
                           command=(lambda dd: (lambda: (_set(dd), top.destroy())))(
                               day)).grid(row=r, column=c0, padx=1, pady=1)
                c0 += 1
                if c0 == 7:
                    c0, r = 0, r + 1

        def _set(day):
            on_pick(dt.date(cur["y"], cur["m"], day))

        def shift(n):
            mm = cur["m"] + n
            if mm == 0:
                cur["m"], cur["y"] = 12, cur["y"] - 1
            elif mm == 13:
                cur["m"], cur["y"] = 1, cur["y"] + 1
            else:
                cur["m"] = mm
            redraw()

        ttk.Button(hdr, text="◀", width=3, command=lambda: shift(-1)).pack(side="left")
        lbl.pack(side="left", expand=True, fill="x")
        ttk.Button(hdr, text="▶", width=3, command=lambda: shift(1)).pack(side="right")
        redraw()
        top.update_idletasks()
        try:
            top.geometry(f"+{parent.winfo_rootx() + 40}+{parent.winfo_rooty() + 30}")
        except Exception:
            pass
        return top

    class DateEntry(ttk.Frame):
        def __init__(self, master, width=12):
            ttk.Frame.__init__(self, master)
            self.var = tk.StringVar()
            ttk.Entry(self, textvariable=self.var, width=width).pack(side="left")
            ttk.Button(self, text="📅", width=3, command=self._pick).pack(side="left", padx=(2, 0))

        def get(self):
            return self.var.get().strip()

        def set(self, v):
            self.var.set(v)

        def date(self):
            try:
                return dt.datetime.strptime(self.var.get().strip(), "%Y-%m-%d").date()
            except Exception:
                return None

        def _pick(self):
            init = self.date() or dt.date.today()
            _date_popup(self, lambda d: self.var.set(f"{d:%Y-%m-%d}"), init)

    class App(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title("FineOps 运维周报自动填报")
            # 按屏幕尺寸自适应（高 DPI 缩放 / 小屏也不会超出屏幕）
            self.update_idletasks()
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            w = max(720, min(1150, sw - 60))
            h = max(420, min(880, sh - 120))
            self.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")
            self.minsize(700, 400)
            self._build()
            self._load()
            self.protocol("WM_DELETE_WINDOW", self._close)

        # ---------- 控件 ----------
        def _build(self):
            pad = dict(padx=6, pady=4)

            # ---------- 可滚动容器：内容再长也能滚，高缩放设备不丢控件 ----------
            outer = ttk.Frame(self)
            outer.pack(fill="both", expand=True)
            self.canvas = tk.Canvas(outer, highlightthickness=0, borderwidth=0)
            vsb = ttk.Scrollbar(outer, orient="vertical", command=self.canvas.yview)
            self.canvas.configure(yscrollcommand=vsb.set)
            vsb.pack(side="right", fill="y")
            self.canvas.pack(side="left", fill="both", expand=True)
            hsb = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
            self.canvas.configure(xscrollcommand=hsb.set)
            hsb.pack(side="bottom", fill="x")

            root = ttk.Frame(self.canvas)
            win_id = self.canvas.create_window((0, 0), window=root, anchor="nw")

            def _sync_scrollregion(*_a):
                self.canvas.configure(scrollregion=self.canvas.bbox("all"))

            def _fit_width(ev):
                # 内容比可视区窄时铺满；更宽时保留最小宽度以支持横向滚动
                self.canvas.itemconfigure(win_id, width=max(ev.width, root.winfo_reqwidth()))
                _sync_scrollregion()

            root.bind("<Configure>", _sync_scrollregion)
            self.canvas.bind("<Configure>", _fit_width)

            def _wheel(ev):
                w = self.winfo_containing(ev.x_root, ev.y_root)
                if isinstance(w, tk.Text):      # 指针在日志框上时让它自己滚
                    return
                self.canvas.yview_scroll(-3 if ev.delta > 0 else 3, "units")
                return "break"
            self.bind_all("<MouseWheel>", _wheel)

            lf1 = ttk.LabelFrame(root, text="① FineOps 服务器账号"); lf1.pack(fill="x", **pad)
            self.e_host = ttk.Entry(lf1, width=22)
            self.e_user = ttk.Entry(lf1, width=11)
            self.e_pwd = ttk.Entry(lf1, width=11, show="*")
            self.v_show = tk.BooleanVar(value=False)
            ttk.Label(lf1, text="服务器地址").grid(row=0, column=0, sticky="e", **pad)
            self.e_host.grid(row=0, column=1, sticky="w", **pad)
            ttk.Label(lf1, text="账号").grid(row=0, column=2, sticky="e", **pad)
            self.e_user.grid(row=0, column=3, sticky="w", **pad)
            ttk.Label(lf1, text="密码").grid(row=0, column=4, sticky="e", **pad)
            self.e_pwd.grid(row=0, column=5, sticky="w", **pad)
            ttk.Checkbutton(lf1, text="显示", variable=self.v_show,
                            command=lambda: self.e_pwd.config(
                                show="" if self.v_show.get() else "*")).grid(row=0, column=6, **pad)
            ttk.Button(lf1, text="测试连接", command=self.test_conn).grid(row=0, column=7, **pad)

            lf2 = ttk.LabelFrame(root, text="② 周报填写"); lf2.pack(fill="x", **pad)
            self.e_src = ttk.Entry(lf2)
            ttk.Label(lf2, text="模板/源文件").grid(row=0, column=0, sticky="e", **pad)
            self.e_src.grid(row=0, column=1, columnspan=4, sticky="we", **pad)
            ttk.Button(lf2, text="浏览…", command=self.pick_src).grid(row=0, column=5, **pad)
            ttk.Label(lf2, text="统计开始").grid(row=1, column=0, sticky="e", **pad)
            self.d_start = DateEntry(lf2); self.d_start.grid(row=1, column=1, sticky="w", **pad)
            ttk.Label(lf2, text="结束").grid(row=1, column=2, sticky="e", **pad)
            self.d_end = DateEntry(lf2); self.d_end.grid(row=1, column=3, sticky="w", **pad)
            ttk.Button(lf2, text="按文件名识别", command=self.auto_period).grid(row=1, column=4, **pad)
            self.d_start.var.trace_add("write", lambda *a: self.refresh_out())
            self.d_end.var.trace_add("write", lambda *a: self.refresh_out())
            ttk.Label(lf2, text="输出文件").grid(row=2, column=0, sticky="e", **pad)
            self.e_out = ttk.Entry(lf2)
            self.e_out.grid(row=2, column=1, columnspan=4, sticky="we", **pad)
            ttk.Button(lf2, text="浏览…", command=self.pick_out).grid(row=2, column=5, **pad)
            self.v_saved_thr = tk.BooleanVar(value=False)
            ttk.Checkbutton(lf2, text="沿用上次保存的阈值（不勾=用文件里的）",
                            variable=self.v_saved_thr).grid(row=3, column=1, columnspan=3, sticky="w", **pad)
            self.v_dry = tk.BooleanVar(value=False)
            ttk.Checkbutton(lf2, text="试运行（不写文件）", variable=self.v_dry).grid(
                row=3, column=4, sticky="w", **pad)
            ttk.Button(lf2, text="开始填写周报", command=self.run_fill).grid(row=4, column=1, **pad)

            lf3 = ttk.LabelFrame(root, text="③ 每日自动采集（调度压力 24h 峰值）"); lf3.pack(fill="x", **pad)
            self.v_auto = tk.BooleanVar(value=False)
            ttk.Checkbutton(lf3, text="开机自启动（登录/每天定时都会触发）",
                            variable=self.v_auto).grid(row=0, column=0, columnspan=2, sticky="w", **pad)
            ttk.Label(lf3, text="早晨时间窗").grid(row=1, column=0, sticky="e", **pad)
            self.e_m0 = ttk.Entry(lf3, width=8); self.e_m0.grid(row=1, column=1, sticky="w", **pad)
            ttk.Label(lf3, text="~").grid(row=1, column=2)
            self.e_m1 = ttk.Entry(lf3, width=8); self.e_m1.grid(row=1, column=3, sticky="w", **pad)
            ttk.Label(lf3, text="开机/唤醒后延迟(分钟)").grid(row=2, column=0, sticky="e", **pad)
            self.e_delay = ttk.Entry(lf3, width=8); self.e_delay.grid(row=2, column=1, sticky="w", **pad)
            ttk.Label(lf3, text="（自动采集只记调度压力；填写周报用上方「开始填写周报」手动做）").grid(
                row=2, column=2, columnspan=3, sticky="w", **pad)
            ttk.Button(lf3, text="保存并启用自启动", command=self.enable_auto).grid(row=3, column=1, **pad)
            ttk.Button(lf3, text="取消自启动", command=self.disable_auto).grid(row=3, column=2, **pad)
            ttk.Button(lf3, text="立即采集一次", command=self.run_collect).grid(row=3, column=3, **pad)
            ttk.Button(lf3, text="创建桌面快捷方式", command=self.make_shortcut).grid(row=3, column=4, **pad)
            ttk.Label(lf3, text="已启用:" ).grid(row=0, column=3, sticky="e", **pad)
            self.lbl_auto = ttk.Label(lf3, text="-"); self.lbl_auto.grid(row=0, column=4, sticky="w", **pad)

            lf4 = ttk.LabelFrame(root, text="④ aTrust 与环境检查"); lf4.pack(fill="x", **pad)
            ttk.Label(lf4, text="aTrust 程序").grid(row=0, column=0, sticky="e", **pad)
            self.e_atrust = ttk.Entry(lf4)
            self.e_atrust.grid(row=0, column=1, columnspan=2, sticky="we", **pad)
            ttk.Button(lf4, text="自动查找", command=self.detect_atrust).grid(row=0, column=3, **pad)
            ttk.Button(lf4, text="浏览…", command=self.pick_atrust).grid(row=0, column=4, **pad)
            ttk.Label(lf4, text="等待秒数").grid(row=1, column=0, sticky="e", **pad)
            self.e_wait = ttk.Entry(lf4, width=8); self.e_wait.grid(row=1, column=1, sticky="w", **pad)
            ttk.Button(lf4, text="环境检查（网络 + 飞书登录态）",
                       command=self.run_env_check).grid(row=1, column=2, columnspan=3, sticky="w", **pad)
            ttk.Label(lf4, text=("自动查找顺序：桌面 aTrust 快捷方式 → 注册表已安装程序 → 常见安装目录；"
                                 "找到后自动记住。环境检查在每天自启动时会先自动跑一次")).grid(
                row=2, column=0, columnspan=5, sticky="w", **pad)

            # 并发承载上限（放在日志前面，避免被日志挤到窗口外看不见）
            lf6 = ttk.LabelFrame(root, text="⑤ 并发承载上限（算「并发用户峰值占比」的分母）")
            lf6.pack(fill="x", **pad)
            self.e_cl_bi = ttk.Entry(lf6, width=8)
            self.e_cl_fr = ttk.Entry(lf6, width=8)
            ttk.Label(lf6, text="FineBI").grid(row=0, column=0, sticky="e", **pad)
            self.e_cl_bi.grid(row=0, column=1, sticky="w", **pad)
            ttk.Label(lf6, text="FineReport").grid(row=0, column=2, sticky="e", **pad)
            self.e_cl_fr.grid(row=0, column=3, sticky="w", **pad)
            ttk.Label(lf6, text="（改完会自动保存到 config.json）").grid(row=0, column=4, sticky="w", **pad)

            lf7 = ttk.LabelFrame(root, text="⑥ 飞书填报任务（巡检自动登记）"); lf7.pack(fill="x", **pad)
            self.v_fs = tk.BooleanVar(value=False)
            ttk.Checkbutton(lf7, text="启用（每天采集后自动执行「已启用」的任务）",
                            variable=self.v_fs).grid(row=0, column=0, columnspan=3, sticky="w", **pad)
            self.v_fs_dry = tk.BooleanVar(value=False)
            ttk.Checkbutton(lf7, text="仅彩排（不写入）", variable=self.v_fs_dry).grid(
                row=0, column=3, columnspan=2, sticky="w", **pad)
            tv_wrap = ttk.Frame(lf7)
            tv_wrap.grid(row=1, column=0, columnspan=7, sticky="we", **pad)
            self.tv_tasks = ttk.Treeview(tv_wrap, columns=("name", "table", "recs", "on"),
                                         show="headings", height=5)
            for c, txt, w in (("name", "任务名", 220), ("table", "飞书表(table_id)", 165),
                              ("recs", "记录数", 60), ("on", "启用", 50)):
                self.tv_tasks.heading(c, text=txt)
                self.tv_tasks.column(c, width=w, anchor="w",
                                     stretch=(c in ("name", "table")))
            tv_vsb = ttk.Scrollbar(tv_wrap, orient="vertical", command=self.tv_tasks.yview)
            self.tv_tasks.configure(yscrollcommand=tv_vsb.set)
            tv_vsb.pack(side="right", fill="y")
            self.tv_tasks.pack(side="left", fill="both", expand=True)
            self.tv_tasks.bind("<MouseWheel>", self._wheel_tasks)
            # 按钮分两行排，避免最后一列被窗口右边缘截断
            for i, (txt, fn) in enumerate((("添加任务", self.add_task), ("编辑", self.edit_task),
                                           ("删除", self.del_task),
                                           ("启用/停用", self.toggle_task))):
                ttk.Button(lf7, text=txt, command=fn).grid(row=2, column=i, sticky="w", **pad)
            for i, (txt, fn) in enumerate((("执行选中", self.run_task_sel),
                                           ("执行全部已启用任务", self.run_feishu_now),
                                           ("撤销今天登记", self.undo_feishu_now))):
                ttk.Button(lf7, text=txt, command=fn).grid(row=3, column=i, sticky="w", **pad)
            ttk.Label(lf7, text=("任务 = 一张飞书表 + 若干条记录模板；每条模板按字段配取值："
                                 "日期（今天/固定日期/不填）、选项（从表里解析出的选项）、"
                                 "文本·数字（自定义或取自 FineOps 指标）。\n"
                                 "同一天不会写重；若你手工删过表里的行，执行时会问你是否作废台账重写。"
                                 "首次加任务请先点「测试」确认浏览器已登录")).grid(
                row=4, column=0, columnspan=7, sticky="w", **pad)

            lf5 = ttk.LabelFrame(root, text="日志"); lf5.pack(fill="x", **pad)
            self.txt = scrolledtext.ScrolledText(lf5, height=11)
            self.txt.pack(fill="both", expand=True, **pad)
            log._widget = self.txt

            # 长说明文字自动换行：tk 的 Label 默认不换行，一整段说明会把内容区撑得比窗口还宽
            # → 右侧的列/按钮被裁掉（实测 ⑥ 区那条说明单独就占 1375px）
            self._wrap_long_labels(root)

        # ---------- 配置读写 ----------
        def _load(self):
            self.e_host.insert(0, cfg.get("host", ""))
            self.e_user.insert(0, cfg.get("username", ""))
            self.e_pwd.insert(0, cfg.get("password", ""))
            self.e_atrust.insert(0, cfg.get("atrust_exe", ""))
            self.e_wait.insert(0, str(cfg.get("atrust_wait", 20)))
            self.e_m0.insert(0, cfg.get("morning_start", "07:00"))
            self.e_m1.insert(0, cfg.get("morning_end", "10:00"))
            self.e_delay.insert(0, str(cfg.get("boot_delay_min", 10)))
            self.e_cl_bi.insert(0, str(cfg.get("conc_limit_bi", 300)))
            self.e_cl_fr.insert(0, str(cfg.get("conc_limit_fr", 200)))
            self.v_auto.set(bool(cfg.get("autostart_enabled")))
            self.v_fs.set(bool(cfg.get("feishu_enable")))
            self.v_fs_dry.set(bool(cfg.get("feishu_dry_run")))
            self.tasks = load_tasks(cfg)
            self.refresh_tasks()
            # 默认统计周期：6 天前 ~ 今天
            self.d_start.set(f"{dt.date.today() - dt.timedelta(days=6):%Y-%m-%d}")
            self.d_end.set(f"{dt.date.today():%Y-%m-%d}")
            try:
                self.lbl_auto.config(text="已启用" if autostart_enabled() else "未启用")
            except Exception:
                self.lbl_auto.config(text="未知")

        def _collect_cfg(self):
            cfg.update({
                "host": self.e_host.get().strip(),
                "username": self.e_user.get().strip(),
                "password": self.e_pwd.get(),
                "atrust_exe": self.e_atrust.get().strip(),
                "atrust_wait": int(self.e_wait.get() or 20),
                "morning_start": self.e_m0.get().strip() or "07:00",
                "morning_end": self.e_m1.get().strip() or "10:00",
                "boot_delay_min": int(self.e_delay.get() or 0),
                "autostart_enabled": bool(self.v_auto.get()),
                "conc_limit_bi": int(self.e_cl_bi.get() or 300),
                "conc_limit_fr": int(self.e_cl_fr.get() or 200),
                "feishu_enable": bool(self.v_fs.get()),
                "feishu_dry_run": bool(self.v_fs_dry.get()),
                "feishu_tasks": self.tasks,
                "feishu_web": dict(cfg.get("feishu_web") or {"port": FEISHU_WEB_PORT}),
            })
            save_config(cfg)
            return cfg

        # ---------- 动作 ----------
        def pick_src(self):
            p = filedialog.askopenfilename(title="选择模板/源周报", initialdir=_desktop(),
                                           filetypes=[("Excel", "*.xlsx")])
            if p:
                self.e_src.delete(0, "end"); self.e_src.insert(0, p)
                self.refresh_out()

        def pick_out(self):
            p = filedialog.asksaveasfilename(title="输出文件", defaultextension=".xlsx",
                                             initialfile=os.path.basename(self.e_out.get() or "周报.xlsx"))
            if p:
                self.e_out.delete(0, "end"); self.e_out.insert(0, p)

        def pick_atrust(self):
            p = filedialog.askopenfilename(title="选择 aTrust 程序或快捷方式")
            if p:
                self.e_atrust.delete(0, "end"); self.e_atrust.insert(0, p)

        def refresh_out(self):
            """按当前统计周期刷新输出文件名（模板命名规则）"""
            s, e = self.d_start.date(), self.d_end.date()
            if s and e and self.e_src.get().strip():
                self.e_out.delete(0, "end")
                self.e_out.insert(0, suggest_output(self.e_src.get().strip(),
                                                    dt.datetime.combine(s, dt.time()),
                                                    dt.datetime.combine(e, dt.time(23, 59, 59))))

        def auto_period(self):
            """按源文件名识别统计周期"""
            try:
                s, e = parse_week(self.e_src.get(), None, None)
            except ValueError as ex:
                messagebox.showwarning("提示", str(ex)); return
            self.d_start.set(f"{s:%Y-%m-%d}")
            self.d_end.set(f"{e:%Y-%m-%d}")
            self.e_out.delete(0, "end")
            self.e_out.insert(0, suggest_output(self.e_src.get(), s, e))

        def _bg(self, fn):
            def worker():
                try:
                    fn()
                except Exception:
                    err = traceback.format_exc(limit=4)
                    log("[出错] " + err)
                    messagebox.showerror("出错", err)
                finally:
                    pass
            import threading
            threading.Thread(target=worker, daemon=True).start()

        def test_conn(self):
            cfg = self._collect_cfg()
            def go():
                FineOps(cfg).login()
                log("✅ 连接成功")
                messagebox.showinfo("连接", "登录成功")
            self._bg(go)

        def run_fill(self):
            cfg = self._collect_cfg()
            src, out = self.e_src.get().strip(), self.e_out.get().strip()
            if not src or not os.path.isfile(src):
                messagebox.showwarning("提示", "请先选择模板/源文件"); return
            s_d, e_d = self.d_start.date(), self.d_end.date()
            if not s_d or not e_d:
                messagebox.showwarning("提示", "请选择统计开始/结束日期"); return
            if s_d > e_d:
                messagebox.showwarning("提示", "统计开始日期不能晚于结束日期"); return
            s = dt.datetime.combine(s_d, dt.time())
            e = dt.datetime.combine(e_d, dt.time(23, 59, 59))
            if not out:
                out = suggest_output(src, s, e)
            self._bg(lambda: do_fill(cfg, src, out, s, e,
                                     use_saved_thr=self.v_saved_thr.get(),
                                     dry=self.v_dry.get()))

        def run_collect(self):
            cfg = self._collect_cfg()
            self._bg(lambda: collect_daily(FineOps(cfg).login(), cfg))

        # ---------- aTrust / 环境检查 ----------
        def detect_atrust(self):
            def work():
                path, how = find_atrust(load_config(), save=True)
                if path:
                    self.after(0, lambda: (self.e_atrust.delete(0, "end"),
                                           self.e_atrust.insert(0, path)))
                    log(f"[aTrust] 已找到（{how}）：{path}")
                    messagebox.showinfo("aTrust", f"已找到（{how}）：\n{path}")
                else:
                    log(f"[aTrust] 未找到：{how}")
                    messagebox.showwarning("aTrust", f"没找到 aTrust：{how}")
            self._bg(work)

        def run_env_check(self):
            cfg = self._collect_cfg()
            def work():
                log("========== 环境检查 ==========")
                res = env_check(cfg, allow_atrust=True, popup_if_logged_out=True)
                net = res.get("network") or {}
                fs = res.get("feishu") or {}
                lines = [f"网络：{'✅' if net.get('ok') else '❌'} {net.get('msg')}",
                         f"飞书：{'✅' if fs.get('ok') else '⚠'} {fs.get('msg')}"]
                messagebox.showinfo("环境检查", "\n".join(lines))
            self._bg(work)

        # ---------- 任务管理 ----------
        def _wrap_long_labels(self, w, limit=800, minlen=44):
            """给长说明 Label 加自动换行（不然一整段文字会把内容区撑超出窗口宽度）"""
            try:
                for c in w.winfo_children():
                    try:
                        if c.winfo_class() in ("TLabel", "TCheckbutton"):
                            t = str(c.cget("text") or "")
                            if len(t) >= minlen:
                                c.configure(wraplength=limit, justify="left")
                    except Exception:
                        pass
                    self._wrap_long_labels(c, limit, minlen)
            except Exception:
                pass

        def _wheel_tasks(self, ev):
            self.tv_tasks.yview_scroll(-2 if getattr(ev, "delta", 0) > 0 else 2, "units")
            return "break"

        def refresh_tasks(self):
            try:
                self.tv_tasks.delete(*self.tv_tasks.get_children())
            except Exception:
                pass
            for i, t in enumerate(self.tasks):
                tid = _task_table_meta(t.get("base_url"))[1] or "-"
                self.tv_tasks.insert("", "end", iid=str(i),
                                     values=(t.get("name") or "(未命名)", tid,
                                             len(t.get("records") or []),
                                             "是" if t.get("enabled") else "否"))
            # 高度按任务数自适应：≤10 个全部显示，更多则出现滚动条
            try:
                self.tv_tasks.configure(height=max(3, min(len(self.tasks), 10)))
            except Exception:
                pass

        def _sel_task_idx(self):
            sel = self.tv_tasks.selection()
            if not sel:
                messagebox.showinfo("任务", "请先在列表里选中一个任务")
                return None
            return int(sel[0])

        def _save_tasks(self):
            cfg = self._collect_cfg()
            cfg["feishu_tasks"] = self.tasks
            save_config(cfg)

        def add_task(self):
            dlg = TaskEditor(self, None)
            self.wait_window(dlg)
            if dlg.result:
                self.tasks.append(dlg.result)
                self._save_tasks()
                self.refresh_tasks()

        def edit_task(self):
            i = self._sel_task_idx()
            if i is None:
                return
            dlg = TaskEditor(self, self.tasks[i])
            self.wait_window(dlg)
            if dlg.result:
                self.tasks[i] = dlg.result
                self._save_tasks()
                self.refresh_tasks()

        def del_task(self):
            i = self._sel_task_idx()
            if i is None:
                return
            if messagebox.askyesno("删除任务", f"删除任务「{self.tasks[i].get('name')}」？"):
                self.tasks.pop(i)
                self._save_tasks()
                self.refresh_tasks()

        def toggle_task(self):
            i = self._sel_task_idx()
            if i is None:
                return
            self.tasks[i]["enabled"] = not self.tasks[i].get("enabled")
            self._save_tasks()
            self.refresh_tasks()

        def run_task_sel(self):
            i = self._sel_task_idx()
            if i is None:
                return
            t = self.tasks[i]
            self._run_feishu_tasks([t["id"]], t.get("name") or "")

        def run_feishu_now(self):
            self._run_feishu_tasks(None, "全部已启用任务")

        def _run_feishu_tasks(self, only_ids, name=""):
            cfg = self._collect_cfg()
            today = dt.date.today()
            key = today.isoformat()
            if cfg.get("feishu_dry_run"):
                if not messagebox.askyesno(
                        "仅彩排", "当前勾选了「仅彩排（不写入）」，本次不会真正写入表格。\n\n"
                                "是否取消勾选，改成真正登记？"):
                    self._bg(lambda: self._do_feishu(cfg, today, only_ids, True))
                    return
                self.v_fs_dry.set(False)
                cfg["feishu_dry_run"] = False
                save_config(cfg)
            ids = (only_ids if only_ids is not None
                   else [t["id"] for t in self.tasks if t.get("enabled")])
            if not ids:
                messagebox.showinfo("飞书", "没有「已启用」的任务（可用「启用/停用」切换）")
                return
            done, _ids0 = ledger_read_day(load_feishu_ledger(), key)
            already = {k: sorted(v) for k, v in (done or {}).items() if k in ids and v}
            lines = [f"将执行：{name}（{today}）"]
            if already:
                lines.append("")
                lines.append("⚠ 本地台账显示以下任务今天已登记过：")
                for k, v in already.items():
                    nm = next((t.get("name") for t in self.tasks if t.get("id") == k), k)
                    lines.append(f"   {nm}：{'、'.join(v)}")
                lines.append("若你已在表格里手工删过这些行，选「是」= 作废台账并重新登记")
            lines.append("")
            lines.append("作废台账并重新登记？" if already else "确认执行？")
            if not messagebox.askyesno("飞书填报", "\n".join(lines)):
                log("[飞书] 已取消")
                return
            if already:
                clear_ledger_day(today)
                log(f"[飞书] 已作废 {key} 的台账记录，按新登记处理")
            self._bg(lambda: self._do_feishu(cfg, today, only_ids, False))

        def _do_feishu(self, cfg, today, only_ids, dry):
            log(f"[飞书] 执行填报任务 {today}（写入={not dry}）")
            try:
                n = push_inspection_web(cfg, today, None, dry=dry, only_ids=only_ids)
            except Exception as ex:
                log(f"[飞书] ❌ 执行失败：{ex}")
                messagebox.showerror("飞书", f"执行失败：\n{ex}")
                return
            if dry:
                log("[飞书] 彩排结束，未写入任何数据")
                messagebox.showinfo("飞书", "彩排完成：**没有写入任何数据**。\n\n"
                                            "要真正写入请取消勾选「仅彩排」后再点一次。")
            else:
                log(f"[飞书] ✅ 完成，共写入 {n} 条")
                messagebox.showinfo("飞书", f"完成，共写入 {n} 条。\n\n表格页面已自动刷新。")

        def undo_feishu_now(self):
            cfg = self._collect_cfg()
            today = dt.date.today()
            if not messagebox.askyesno(
                    "撤销今天登记",
                    f"将删除本地台账里记录的 {today} 已登记行。\n\n"
                    f"（只删工具自己写入的行；手工加的行不受影响）\n\n继续？"):
                return

            def go():
                log(f"[飞书] 撤销 {today} 的登记")
                try:
                    n = undo_inspection_web(cfg, today, dry=False)
                    log(f"  已删除 {n} 条")
                    messagebox.showinfo("飞书", f"已撤销，删除 {n} 条。")
                except Exception as ex:
                    log(f"[飞书] ❌ 撤销失败：{ex}")
                    messagebox.showerror("飞书", f"撤销失败：\n{ex}")
            self._bg(go)

        def test_feishu(self):
            cfg = self._collect_cfg()
            tasks = self.tasks
            if not tasks:
                messagebox.showinfo("飞书", "请先「添加任务」")
                return

            def go():
                url = tasks[0]["base_url"]
                app, tid, vid = _task_table_meta(url)
                fe = FeishuWeb(cfg.get("feishu_web") or {})
                log(f"[飞书] 打开/复用专属浏览器（配置目录 {FEISHU_WEB_PROFILE}）…")
                log(f"  浏览器: {fe.ensure_browser(url)}（调试端口 {fe.port}）")
                fe.connect(url)
                fe.wait_params()
                log(f"  会话就绪: ticket✓ member_id={fe.member_id} 已知表 {list(fe.revs.keys())}")
                t = dict(tasks[0], table_id=tid, view_id=tasks[0].get("view_id") or vid)
                if not fe.goto_table(t):
                    raise RuntimeError("未能切换到任务指定的表格页（检查链接/登录态）")
                schema = fe.discover_schema()
                fl = schema.get("fields") or {}
                log(f"  字段 {len(fl)} 个: " + "、".join(
                    f"{n}({field_type_name(v.get('type'))})" for n, v in list(fl.items())[:12]))
                messagebox.showinfo("飞书", f"会话与字段识别成功 ✓\n"
                                            f"member_id={fe.member_id}\n字段 {len(fl)} 个")
            self._bg(go)

        def make_shortcut(self):
            def work():
                ok, info = create_desktop_shortcut()
                (messagebox.showinfo if ok else messagebox.showerror)(
                    "桌面快捷方式",
                    f"已创建: {info}" if ok else f"创建失败：\n{info}")
            self._bg(work)

        def enable_auto(self):
            cfg = self._collect_cfg()
            if not cfg.get("autostart_enabled"):
                messagebox.showinfo("提示", "请先勾选「开机自启动」"); return
            self._bg(lambda: self._do_enable(cfg))

        def _do_enable(self, cfg):
            ok, msg, mode = enable_autostart(cfg)
            if not ok:
                wants = messagebox.askyesno(
                    "自启动",
                    "普通权限注册失败：\n" + (msg or "未知错误") +
                    "\n\n是否弹出 UAC 用管理员权限重试？\n（仍失败会退化为「登录启动项」，仅登录时触发）")
                if wants:
                    ok, msg, mode = enable_autostart(cfg, allow_elevate=True, allow_runkey=True)
            self.lbl_auto.config(text={"task": "已启用", "task-elevated": "已启用(管理员注册)",
                                       "runkey": "已启用(仅登录)"}.get(mode, "失败" if not ok else "已启用"))
            (messagebox.showinfo if ok else messagebox.showerror)("自启动", msg or ("成功" if ok else "失败"))
            if ok:
                cfg["autostart_mode"] = mode; save_config(cfg)

        def disable_auto(self):
            self._bg(lambda: self._do_disable())

        def _do_disable(self):
            ok, msg = disable_autostart()
            if not ok:
                wants = messagebox.askyesno(
                    "自启动",
                    "普通权限删除失败：\n" + (msg or "未知错误") +
                    "\n\n该计划任务可能是用管理员权限注册的，需要同样提权才能删除。\n"
                    "是否弹出 UAC 用管理员权限删除？")
                if wants:
                    ok, msg = disable_autostart(allow_elevate=True)
            if ok:
                cfg = load_config()
                cfg["autostart_enabled"] = False
                cfg.pop("autostart_mode", None)
                save_config(cfg)
                self.v_auto.set(False)
                self.lbl_auto.config(text="未启用")
                messagebox.showinfo("自启动", "已取消自启动" + ("；" + msg if msg else ""))
            else:
                self.lbl_auto.config(text="已启用")
                messagebox.showerror("自启动", msg or "删除失败")

        def _close(self):
            try:
                self._collect_cfg()
            except Exception:
                pass
            self.destroy()

    App().mainloop()


# ============================== 入口 ==============================
def main():
    argv = sys.argv[1:]
    if not argv or "--gui" in argv:
        if load_workbook is None:
            raise SystemExit("缺少 openpyxl")
        gui_main()
        return
    if "--autostart" in argv:
        do_autostart_run()
        return
    cli_main(argv)


if __name__ == "__main__":
    _pause = (getattr(sys, "frozen", False) and len(sys.argv) == 1
              and sys.stdin is not None and sys.stdout is not None)
    try:
        main()
    except SystemExit as ex:
        if isinstance(ex.code, str):
            print("\n[错误] " + ex.code)
    except Exception:
        print("\n[发生异常]")
        traceback.print_exc()
    finally:
        if _pause:
            try:
                input("\n按回车键退出 ...")
            except Exception:
                pass
