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
import hashlib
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
import copy
import queue
import threading
if "--data-dir" in sys.argv:
    _index = sys.argv.index("--data-dir")
    if _index + 1 >= len(sys.argv):
        raise ValueError("--data-dir 缺少路径")
    os.environ["FINEOPS_DATA_DIR"] = os.path.abspath(sys.argv[_index + 1])
import fineops_peaks as peaks
import fineops_schedule as peak_schedule
from fineops_runtime import (VERSION, data_dir, atomic_json, FileLock, cancellation,
                             TaskCancelled, Cancelled, check_cancelled, interruptible_wait,
                             redact, register_secret, protect_secret, unprotect_secret,
                             validate_config)

try:
    from openpyxl import load_workbook
    from openpyxl.styles import PatternFill
except ImportError:
    load_workbook = None
    PatternFill = None

try:                                    # 仅 GUI 需要；无 tkinter 的环境（沙箱 CLI）可缺省
    import tkinter as tk
    from tkinter import ttk, filedialog, scrolledtext
    import fineops_messages as messagebox
    from fineops_messages import ModalWindow
    from fineops_ui import Button, Entry, CheckBox, ComboBox, RadioButton, label, card, BG, CARD, TEXT, SUB, SOFT, PRIMARY, FONT
    import customtkinter as ctk
    _TK_OK = True
except Exception:
    _TK_OK = False


# Bind all demo paths before creating any config, log or ledger constants.
DEMO_MODE = "--demo" in sys.argv[1:]
if DEMO_MODE:
    os.environ["FINEOPS_DATA_DIR"] = os.path.join(data_dir(), "demo")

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
    "feishu_base_url": "",
    "feishu_web": {"port": 9333, "tables": {}},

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

CONFIG = copy.deepcopy(DEFAULT_CONFIG)


def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


CONFIG_FILE = os.path.join(data_dir(), "config.json")
THRESH_FILE = os.path.join(data_dir(), "thresholds.json")
PRESSURE_FILE = os.path.join(data_dir(), "pressure_store.json")
USERCNT_FILE = os.path.join(data_dir(), "user_count_store.json")
LOG_FILE = os.path.join(data_dir(), "run.log")
SHEET = "负载情况"

# PyInstaller --windowed 打包后 sys.stdout/stderr 为 None，print 会抛 "lost sys.stdout"
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")


def load_config(*, require_existing=False):
    global CONFIG
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    try:
        with open(CONFIG_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
        if not isinstance(d, dict):
            raise ValueError("配置根节点必须是对象")
        cfg.update(d)
        if "feishu_tasks" not in d:
            cfg["feishu_tasks"] = [t for t in migrate_feishu_tasks(d)
                                   if "YOUR_" not in str(t.get("base_url", ""))]
        if d.get("password_protected"):
            try:
                cfg["password"] = unprotect_secret(d["password_protected"])
            except Exception as ex:
                log("[配置] " + str(ex))
                cfg["password"] = ""
    except FileNotFoundError:
        if require_existing:
            cfg["_config_error"] = "找不到定时统计配置文件"
        elif os.path.isfile(os.path.join(app_dir(), "config.json")):
            log("[配置] 发现程序目录中的旧配置，请在设置页选择「导入旧配置」迁移；旧文件保持原样")
    except (OSError, ValueError) as ex:
        if not require_existing:
            log("[配置] 读取失败，请修复或导入备份；当前使用默认配置：" + str(ex))
        cfg["_config_error"] = str(ex)
    for key in ("host", "username", "password"):
        env = "FINOPS_" + key.upper()
        if env in os.environ:
            cfg[key] = os.environ[env]
    register_secret(cfg.get("password"))
    register_secret(cfg.get("username"))
    if not require_existing:
        CONFIG = cfg
    return cfg


def save_config(cfg=None):
    cfg = CONFIG if cfg is None else cfg
    try:
        if cfg.get("_config_error"):
            raise ValueError("现有配置损坏，已阻止覆盖。请在设置中导入有效配置或修复原文件")
        saved = copy.deepcopy(cfg)
        password = saved.pop("password", "")
        saved.pop("password_protected", None)
        if saved.get("remember_password") and password and "FINOPS_PASSWORD" not in os.environ:
            saved["password_protected"] = protect_secret(password)
        for key in ("host", "username"):
            if "FINOPS_" + key.upper() in os.environ:
                saved.pop(key, None)
        atomic_json(CONFIG_FILE, saved)
        return True
    except Exception as e:
        log(f"[警告] 配置保存失败: {e}")
        return False


def log(msg):
    """Redacted log queue: workers never call Tk, even via after()."""
    line = f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {redact(msg)}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        q = getattr(log, "_queue", None)
        if q is not None:
            q.put(line)
    except Exception:
        pass
    try:
        with _LOG_LOCK:
            if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 2_000_000:
                os.replace(LOG_FILE, LOG_FILE + ".1")
            with open(LOG_FILE, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    except OSError:
        pass


_LOG_LOCK = threading.Lock()


# ============================== HTTP（标准库） ==============================
import math
from fineops_runtime import TaskCancelled, check_cancelled, interruptible_wait

REPORT_TZ = dt.timezone(dt.timedelta(hours=8), name="Asia/Shanghai")


def report_datetime(timestamp):
    """FineOps 的无时区日期始终按业务时区解释，不依赖运行电脑设置。"""
    return dt.datetime.fromtimestamp(timestamp, REPORT_TZ).replace(tzinfo=None)


def report_timestamp(value):
    return value.replace(tzinfo=REPORT_TZ).timestamp() if value.tzinfo is None else value.timestamp()


def finite_number(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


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

    def request(self, method, url, params=None, json_body=None, headers=None, timeout=30):
        check_cancelled()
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
                result = r.status, r.headers, r.read()
                check_cancelled()
                return result
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            raise NetError(f"{method} {urllib.parse.urlsplit(url).path}: 网络连接失败或超时（{type(e).__name__}）") from e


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
        check_cancelled()
        wait = min(max(int(self.cfg.get("atrust_wait") or 0), 1), 60)
        exe = (self.cfg.get("atrust_exe") or "").strip()
        if _is_atrust_login_helper(exe):
            exe = ""
        timeout = min(max(float(self.cfg.get("request_timeout", 30)), 1), 60)
        kw["timeout"] = min(float(kw.get("timeout", timeout)), timeout)
        # 仅重试本客户端的只读请求和登录；外部写操作绝不经此重试。
        retry_safe = method.upper() == "GET" or "/skywalking_oap/query/" in url or url.endswith("/ops/decision/login")
        max_try = min(max(int(self.cfg.get("request_attempts", 3)), 1), 3) if retry_safe else 1
        endpoint = f"{method} {urllib.parse.urlsplit(url).path}"
        for attempt in range(max_try):
            check_cancelled()
            try:
                result = self.s.request(method, url, **kw)
                if result[0] not in (429, 502, 503, 504) or attempt == max_try - 1:
                    return result
                self._log(f"[网络] {endpoint}: HTTP {result[0]}，有限重试 {attempt + 1}/{max_try - 1}")
            except NetError as e:
                if attempt == max_try - 1:
                    raise
                self._log(f"[网络] {endpoint}: {e}，有限重试 {attempt + 1}/{max_try - 1}")
                if exe and attempt == 0:
                    _launch_atrust(exe)
                    interruptible_wait(wait)
            interruptible_wait(min(2 ** attempt, 4))

    # ---- 登录 / 会话 ----
    def login(self):
        url = f"{self.base}/ops/decision/login"
        st, hdr, body = self._req("POST", url, json_body={
            "username": self.cfg.get("username"), "password": self.cfg.get("password")}, timeout=30)
        try:
            result = json.loads(body.decode("utf-8"))
            token = (result.get("data") or {}).get("accessToken")
        except (ValueError, AttributeError, UnicodeError):
            token = None
        if st != 200 or not isinstance(token, str) or not token:
            raise RuntimeError(f"POST /ops/decision/login: 登录失败（HTTP {st}），请检查账号、密码或网络登录页")
        self.token = token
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
        return False

    def relogin(self):
        # opsClusterID 是项目选择器而非凭据；重登后保留本次只读查询的目标项目。
        selectors = [(c.name, c.value, c.domain, c.path) for c in self.s.jar if c.name == "opsClusterID"]
        for c in list(self.s.jar):
            self.s.jar.clear(c.domain, c.path, c.name)
        self.token = None
        self._pid.clear()
        self.login()
        for name, value, domain, path in selectors:
            self.s.add_cookie(name, value, domain, path)
        return self

    def request(self, method, url, **kw):
        """统一出口：会话失效自动重登重试一次"""
        authorized = "Authorization" in (kw.get("headers") or {})
        if self.token is None:
            self.login()
            if authorized:
                kw["headers"] = {**kw["headers"], **self._auth}
        st, hdr, body = self._req(method, url, **kw)
        check_cancelled()
        if self._is_auth_fail(st, hdr, body, authorized):
            self._log("[会话] 已失效，重新登录后重试 ...")
            self.relogin()
            if authorized:
                kw["headers"] = {**kw["headers"], **self._auth}
            st, hdr, body = self._req(method, url, **kw)
        endpoint = f"{method} {urllib.parse.urlsplit(url).path}"
        if self._is_auth_fail(st, hdr, body, authorized):
            raise RuntimeError(f"{endpoint}: 重新登录后鉴权仍失效（HTTP {st}）")
        if not 200 <= st < 300:
            raise RuntimeError(f"{endpoint}: HTTP {st}" + ("，没有访问权限" if st == 403 else ""))
        self._last_endpoint = endpoint
        return st, hdr, body

    def json_of(self, st, hdr, body):
        try:
            result = json.loads(body.decode("utf-8", errors="strict"))
            if not isinstance(result, dict):
                raise ValueError("JSON root is not an object")
            return result
        except Exception as e:
            raise RuntimeError(f"{getattr(self, '_last_endpoint', '接口')}: 返回无效 JSON（HTTP {st}）") from e

    # ---- /ops/decision/ops/* ----
    def project_id(self, group: str) -> str:
        if group in self._pid:
            return self._pid[group]
        st, hdr, body = self.request("GET", f"{self.base}/ops/decision/ops/config/clusters",
                                     headers=self._auth, timeout=60)
        j = self.json_of(st, hdr, body)
        if "data" not in j:
            raise RuntimeError(f"GET /ops/decision/ops/config/clusters: 查询项目列表失败（HTTP {st}）")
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
            raise RuntimeError(f"GET /ops/decision/ops/load/schedule/pressure: 返回结构异常（HTTP {st}）")
        vals = j["data"]["values"]
        if not vals:
            return None, 0, None, None
        pts = [(v["value"][0], finite_number(v["value"][1])) for v in vals
               if isinstance(v, dict) and isinstance(v.get("value"), (list, tuple)) and len(v["value"]) >= 2]
        pts = [(stamp, value) for stamp, value in pts if value is not None]
        # Preserve the four-value public contract while retaining actual timestamps.
        normalized = peaks.samples(pts)
        if not normalized:
            return None, 0, None, None
        return peaks.PressureResult(max(v for _, v in normalized), len(normalized),
                                    min(stamp for stamp, _ in pts), max(stamp for stamp, _ in pts), normalized)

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
        payload = self.json_of(st, hdr, body)
        if "data" not in payload or not isinstance(payload["data"], list):
            raise RuntimeError("POST /skywalking_oap/query/metrics/service: 返回结构异常")
        rows = payload["data"]
        pts = []
        s, e = report_datetime(start_ms / 1000), report_datetime(end_ms / 1000)
        for x in rows:
            value = finite_number(x.get("value"))
            if value is None:
                continue
            ts = None
            ds = str(x.get("date") or "")
            m = re.match(r"(\d{2}):(\d{2})\s+(\d{2})-(\d{2})$", ds)
            if m:
                hh, mm, mo, dd = (int(g) for g in m.groups())
                # 接口没有年份；从请求区间推断，并严格裁掉区间外的点。
                candidates = []
                for year in range(s.year, e.year + 1):
                    try:
                        candidate = int(report_timestamp(dt.datetime(year, mo, dd, hh, mm)) * 1000)
                        if start_ms <= candidate <= end_ms:
                            candidates.append(candidate)
                    except ValueError:
                        continue
                if candidates:
                    ts = min(candidates)
            if ts is not None:
                pts.append((ts, value, ds))
        if not pts:
            return {"max": None, "when": None, "n": 0, "first_ms": None,
                    "clamped": True, "empty": True}
        mx = max(v for _t, v, _d in pts)
        when = next(d for _t, v, d in pts if v == mx)
        real = [t for t, _v, _d in pts if t]
        first_ms = min(real) if real else None
        clamped = bool(first_ms and first_ms - start_ms > peaks.USER_START_SECONDS * 1000)
        return {"max": mx, "when": when, "n": len(pts), "first_ms": first_ms,
                "last_ms": max(real) if real else None,
                "samples": peaks.samples([(t, v) for t, v, _ in pts]),
                "clamped": clamped, "empty": False}

    def user_count_peak_history(self, group: str, start_ms: int, end_ms: int) -> dict:
        """「健康观测 → 历史分析」用的月度接口：能取到整月，弥补实时接口只留 7 天的问题。
        粒度为 3 小时（step=3）。返回 {"max","when","n","months"}"""
        s = report_datetime(start_ms / 1000)
        e = report_datetime(end_ms / 1000)
        y, mo = s.year, s.month
        months = []
        while (y, mo) <= (e.year, e.month):
            months.append(f"{y:04d}-{mo:02d}")
            mo += 1
            if mo > 12:
                y, mo = y + 1, 1

        best, when, n, errors = None, None, 0, []
        for ym in months:
            check_cancelled()
            try:
                st, hdr, body = self.request(
                    "POST", f"{self.base}/skywalking_oap/query/metrics/history/service?groupId={group}",
                    json_body={"step": 3, "groupId": group, "workType": "", "date": ym,
                               "metricTable": "service_user_count"},
                    timeout=90)
                payload = self.json_of(st, hdr, body)
                if "data" not in payload or not isinstance(payload["data"], list):
                    raise RuntimeError("POST /skywalking_oap/query/metrics/history/service: 返回结构异常")
            except TaskCancelled:
                raise
            except Exception as ex:
                errors.append(f"历史分析/{ym}: {ex}")
                continue
            for x in payload["data"]:
                value = finite_number(x.get("value"))
                if value is None:
                    continue
                mt = re.match(r"(\d{2}):(\d{2})\s+(\d{2})-(\d{2})$", str(x.get("date") or ""))
                if not mt:
                    continue
                hh, mi, mo, dd = (int(g) for g in mt.groups())   # 形如 "03:00 09-01" = MM-DD
                try:
                    ts = dt.datetime(int(ym[:4]), mo, dd, hh, mi)
                except ValueError:
                    continue
                if mo != int(ym[5:]) or not (start_ms <= int(report_timestamp(ts) * 1000) <= end_ms):
                    continue
                n += 1
                if best is None or value > best:
                    best, when = value, x["date"]
        if len(errors) == len(months) and months:
            raise RuntimeError("；".join(errors))
        return {"max": best, "when": when, "n": n, "months": months, "errors": errors}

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
        if not isinstance(j.get("data"), dict) or not isinstance(j["data"].get("result"), list):
            raise RuntimeError("GET /ops/prometheus/api/v1/query: 返回结果结构异常")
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
        return finite_number(res[0]["value"][1]) if res else None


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
                if (f.lower().endswith(".lnk") and re.search(r"atrust|sangfor|深信服", f, re.I)
                        and not _is_atrust_login_helper(f)):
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


def _is_atrust_login_helper(path):
    """Reject known login-assistant/bootstrapping shortcuts and executables."""
    name = os.path.basename(str(path or "")).casefold()
    compact = re.sub(r"[\s_.-]+", "", name)
    return any(token in compact for token in
               ("loginassistant", "loginhelper", "logonassistant", "登录助手", "登陆助手", "认证助手"))


def _is_atrust_client_executable(path):
    """Automatic discovery accepts the VPN client/tray executables only."""
    if not path or _is_atrust_login_helper(path):
        return False
    name = os.path.basename(str(path)).casefold()
    return name in {"atrust.exe", "atrusttray.exe", "sangforvpn.exe", "sangforclient.exe"}


def find_atrust(cfg=None, save=True):
    """找一个能拉起 aTrust 的可执行程序；返回 (路径, 来源说明)"""
    cfg = cfg or {}
    cur = (cfg.get("atrust_exe") or "").strip()
    if cur and os.path.exists(cur) and not _is_atrust_login_helper(cur):
        return cur, "已保存的配置"

    # ① 桌面快捷方式
    for lnk in _atrust_desktop_lnks():
        tgt, args = _resolve_lnk(lnk)
        cand = _exe_from_text(tgt) or _exe_from_text(args)
        if _is_atrust_client_executable(cand):
            if save:
                _remember_atrust(cand)
            return cand, f"桌面快捷方式（{os.path.basename(lnk)}）"

    # ② 注册表已安装程序
    for txt in _reg_atrust_texts():
        cand = _exe_from_text(txt)
        if _is_atrust_client_executable(cand):
            if save:
                _remember_atrust(cand)
            return cand, "注册表已安装程序"
        # InstallLocation 目录下找常见名字
        d = txt.strip().strip('"')
        if os.path.isdir(d):
            for nm in ("aTrustTray.exe", "aTrust.exe"):
                p = os.path.join(d, nm)
                if os.path.isfile(p) and _is_atrust_client_executable(p):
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
    return "", "未找到 aTrust 客户端（已排除登录助手；可手动点「浏览…」指定客户端程序）"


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
        interruptible_wait(3)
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
    """只对配置中的实际目标检查；返回 (state, msg)，取消向上层传播。"""
    check_cancelled()
    tasks = _feishu_tasks_readonly(cfg)
    task = next((t for t in tasks if t.get("base_url")), None)
    if not task:
        return "unavailable", "没有配置飞书表格链接"
    try:
        target = _feishu_target(task)
    except (ValueError, TypeError) as ex:
        return "unavailable", str(ex)
    url = target["url"]
    fe = FeishuWeb(cfg.get("feishu_web") or {})
    launched = False
    try:
        if not fe._cdp_alive():
            fe.ensure_browser(url, minimized=True)
            launched = True
        check_cancelled()
        try:
            fe.connect(url)
        except Cancelled:
            raise
        except Exception as ex:
            if "登录" in str(ex) or "扫码" in str(ex):
                if popup_if_logged_out:
                    show_edge_window(cfg, bring_to_front=True)
                return "logged_out", "飞书登录态已失效，请在专属浏览器中手动扫码登录"
            raise
        current = str(fe.page.js("location.href") or "")
        if "accounts.feishu.cn" in current or "/login" in urllib.parse.urlsplit(current).path:
            if popup_if_logged_out:
                show_edge_window(cfg, bring_to_front=True)
            return "logged_out", "飞书登录态已失效，请在专属浏览器中手动扫码登录"
        t = dict(task, app=target["app"], table_id=target["table_id"], view_id=target["view_id"])
        if not fe.goto_table(t, wait=25):
            error = fe.page_error()
            if "登录" in error or "扫码" in error:
                if popup_if_logged_out:
                    show_edge_window(cfg, bring_to_front=True)
                return "logged_out", error
            return "unavailable", error or "未能打开目标租户及表格，请在专属浏览器核对访问权限"
        error = fe.page_error()
        if error:
            return "unavailable", error
        fe.wait_params(timeout=25, need={target["table_id"]})
        # 检查成功只说明该目标的会话和页面参数可用，不推断其它租户。
        msg = "目标表格登录态正常（%s，table=%s）" % (target["host"], target["table_id"])
        if launched:
            msg += "；专属浏览器已启动"
        return "ok", msg
    except Cancelled:
        raise
    except Exception as ex:
        return "unavailable", "浏览器或目标页面不可用：" + str(ex)
    finally:
        if fe.page:
            try:
                fe.page.close()
            except Exception:
                pass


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
            result = json.load(fh)
            if not isinstance(result, dict):
                raise ValueError("根节点必须是对象")
            return result
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as ex:
        raise RuntimeError(f"调度压力累计文件损坏或不可读，请先备份并修复：{PRESSURE_FILE}（{type(ex).__name__}）") from ex


def save_pressure_store(store):
    try:
        atomic_json(PRESSURE_FILE, store)
    except Exception as e:
        log(f"[警告] 调度压力存储保存失败: {e}")
        raise RuntimeError("调度压力存储保存失败，成功采集的数据尚未落盘") from e


# SkyWalking 只保留约 7 天，并发用户峰值必须像调度压力一样按天累计，
# 否则统计早于留存期的周报时该行会取不到数据。
def load_usercnt_store():
    try:
        with open(USERCNT_FILE, encoding="utf-8") as fh:
            result = json.load(fh)
            if not isinstance(result, dict):
                raise ValueError("根节点必须是对象")
            return result
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as ex:
        raise RuntimeError(f"并发用户累计文件损坏或不可读，请先备份并修复：{USERCNT_FILE}（{type(ex).__name__}）") from ex


def save_usercnt_store(store):
    try:
        atomic_json(USERCNT_FILE, store)
    except Exception as e:
        log(f"[警告] 并发用户存储保存失败: {e}")
        raise RuntimeError("并发用户存储保存失败，成功采集的数据尚未落盘") from e


def _as_int(v):
    """调度压力(%)/并发用户数等指标一律取整数（62.3 → 62，四舍五入，不保留小数）"""
    if v is None:
        return None
    f = finite_number(v)
    return int(round(f)) if f is not None else None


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
    ts = ts or report_datetime(time.time()).replace(microsecond=0).isoformat()
    old = store.get(day_iso) or {}
    day = {}
    for env in ENVS:
        if isinstance(old.get(env), dict) and old[env].get("samples"):
            # A legacy caller without timestamps must not erase exact history.
            day[env] = copy.deepcopy(old[env])
            candidate = finite_number(values.get(env))
            previous = (day[env].get("legacy") or {}).get("v")
            if candidate is not None and (previous is None or candidate >= previous):
                day[env]["legacy"] = {"v": _as_int(candidate), "t": ts}
            continue
        ov, ot = _store_entry(old, env)
        nv = finite_number(values.get(env))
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
    now = now or report_datetime(time.time())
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
        observed = peaks.sample_coverage(store, env, start, end)
        present = set(observed["sample_days"])
        legacy_count = 0
        for dd in dates:
            entry = (store.get(dd.isoformat()) or {}).get(env)
            if isinstance(entry, dict) and entry.get("samples"):
                v, t = _store_entry({env: entry.get("legacy")}, env)
            else:
                v, t = _store_entry(store.get(dd.isoformat()), env)
            if v is None:
                if dd.isoformat() not in present: missing.append(dd)
                continue
            present.add(dd.isoformat())
            legacy_count += 1
            t0 = None
            if t:
                stamps.append((t, dd))
                try:
                    t0 = dt.datetime.fromisoformat(t)
                    if t0.tzinfo is not None:
                        t0 = t0.astimezone(REPORT_TZ).replace(tzinfo=None)
                except ValueError:
                    t0 = None
            # 24h 窗口完全落在区间内 → 同口径；否则（含无采集时刻的旧记录）算可疑
            if t0 is not None and (t0 - dt.timedelta(hours=24)) >= start and t0 <= end:
                strict.append(v)
            else:
                loose.append(v)
                suspect.append((dd, v, t))
        if observed["max"] is not None:
            strict.append(observed["max"])
        allv = strict + loose
        last_t = max(stamps)[0] if stamps else None
        partial_today = False
        if dates and dates[-1] == now.date() and last_t:
            try:
                latest = dt.datetime.fromisoformat(last_t)
                if latest.tzinfo is not None:
                    latest = latest.astimezone(REPORT_TZ).replace(tzinfo=None)
                if latest < end:
                    partial_today = True
            except ValueError:
                pass
        cov[env] = {"max": max(allv) if allv else None,
                    "max_strict": max(strict) if strict else None,
                    "max_loose": max(loose) if loose else None,
                    "suspect": suspect,
                    "n_days": len(present), "days": len(dates),
                    "missing": missing, "last_t": last_t,
                    "partial_today": partial_today,
                    "observed": observed, "legacy_records": legacy_count,
                    "coverage_complete": observed["complete"],
                    "range_start": observed["first"], "range_end": observed["last"]}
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


class DailyResult(dict):
    """Keep the existing per-environment pressure mapping for older callers."""
    def __init__(self, pressures, failures):
        super().__init__(pressures)
        self.failures = tuple(redact(detail) for detail in failures)


def collect_daily(fo: FineOps, cfg: dict | None = None) -> DailyResult:
    """Persist actual source timestamps, split at Beijing midnight, retain partial success."""
    cfg = cfg or load_config()
    check_cancelled()
    store, ust = load_pressure_store(), load_usercnt_store()
    now = report_datetime(time.time())
    now_ms = int(report_timestamp(now) * 1000)
    ts = peaks.iso(now_ms)
    plan = peak_schedule.settings(cfg)
    failures, valid, rec = [], 0, {}
    for env, ecfg in ENVS.items():
        for name, target, fetch, tolerance in (
            ("调度压力", store, lambda: fo.schedule_pressure(ecfg["group"]), 300),
            ("并发用户", ust, lambda: fo.user_count_peak(ecfg["group"],
                now_ms - plan["lookback_hours"] * 3600000, now_ms), peaks.USER_GAP_SECONDS)):
            check_cancelled()
            try:
                info = fetch()
                raw = getattr(info, "samples", []) if name == "调度压力" else info.get("samples", [])
                hours = 24 if name == "调度压力" else plan["lookback_hours"]
                points = [p for p in peaks.samples(raw) if now_ms - hours * 3600000 <= p[0] <= now_ms]
                value = finite_number(info[0] if name == "调度压力" else info.get("max"))
                if points:
                    peaks.merge_samples(target, env, points, ts, tolerance)
                    valid += 1
                    log(f"[峰值统计/{name}/{env}] {peaks.iso(points[0][0])} 至 {peaks.iso(points[-1][0])}，"
                        f"{len(points)} 个采样；按北京时间分日去重保存")
                elif value is not None and not raw:
                    # Compatibility with older adapters: never invent a coverage interval.
                    store_daily_max(target, now.date().isoformat(), {env: value}, ts=ts)
                    failures.append(f"{name}/{env}: 未返回有效时间点，仅保留旧式峰值，覆盖未核实")
                    log("[峰值统计] " + failures[-1])
                    valid += 1
                else:
                    failures.append(f"{name}/{env}: 无有效采样，未按零值记录")
                    log("[峰值统计] " + failures[-1])
                if name == "调度压力":
                    rec[env] = value
            except TaskCancelled:
                raise
            except Exception as ex:
                failures.append(f"{name}/{env}: {redact(ex)}")
                log("[峰值统计] " + failures[-1])
                if name == "调度压力": rec[env] = None
    check_cancelled()
    if not valid:
        raise RuntimeError("峰值统计全部来源无有效数据；未修改累计文件。" + "；".join(failures))
    save_pressure_store(store)
    save_usercnt_store(ust)
    log(f"[峰值统计] 已保存，{len(failures)} 个来源需核对；失败不覆盖已有数据")
    # Scheduled failures must return nonzero so Windows can retry; successful sources are durable.
    if failures and cfg.get("_scheduled_run"):
        raise RuntimeError("定时统计部分失败，已保存成功来源，等待有限重试：" + "；".join(failures))
    return DailyResult(rec, failures)


# ============================== 采集 ==============================
def collect(fo: FineOps, start: int, end: int, conc: dict, cpu_window: str, gc_pct: float,
            pressure_from_daily=True) -> dict:
    check_cancelled()
    if end <= start:
        raise ValueError("统计结束时间必须晚于开始时间")
    if not re.fullmatch(r"[1-9][0-9]*[smhd]", str(cpu_window)):
        raise ValueError("CPU 平滑窗口格式无效（例如 5m）")
    if finite_number(gc_pct) is None or not 0 <= gc_pct <= 1:
        raise ValueError("GC 分位数必须在 0 到 1 之间")
    for env, ecfg in ENVS.items():
        if finite_number(conc.get(env, ecfg["conc_limit"])) is None or float(conc.get(env, ecfg["conc_limit"])) <= 0:
            raise ValueError(f"{env} 并发承载上限必须大于零")
    global CPU_WINDOW, GC_PCT
    CPU_WINDOW, GC_PCT = cpu_window, gc_pct
    data = {"servers": {}, "apps": {e: {} for e in ENVS}, "issues": [],
            "metadata": {"start": start, "end": end, "timezone": "Asia/Shanghai (UTC+08:00)",
                         "prometheus_step": STEP, "cpu_window": cpu_window,
                         "gc_percentile": gc_pct, "gc_step": "2m"}}

    def attempt(label, fn, default=None):
        check_cancelled()
        try:
            result = fn()
            check_cancelled()
            return result, None
        except TaskCancelled:
            raise
        except Exception as ex:
            reason = f"{label}: {ex}"
            data["issues"].append(reason)
            log(f"[采集失败] {reason}")
            return default, reason

    def instance_values(rows):
        result = {}
        for row in rows:
            instance = str(row["metric"]["instance"])
            ip = instance if instance in SERVER_ENV else instance.split(":")[0]
            value = finite_number(row["value"][1])
            if value is not None:
                result[ip] = max(value, result.get(ip, value))
        return result

    for env in ENVS:
        for key, expr in server_metrics(env, cpu_window).items():
            label = f"Prometheus/{env}/{key}"
            pk, pk_error = attempt(label + "/peak", lambda: instance_values(fo.peak_by(expr, start, end)), {})
            av, av_error = attempt(label + "/avg", lambda: instance_values(fo.mean_by(expr, start, end)), {})
            for ip, e2 in SERVER_ENV.items():
                if e2 != env:
                    continue
                peak, avg = pk.get(ip), av.get(ip)
                status = "ok" if peak is not None and avg is not None else ("error" if pk_error or av_error else "missing")
                if status != "ok" and (peak is not None or avg is not None):
                    status = "partial"
                data["servers"].setdefault(ip, {})[key] = {"peak": peak, "avg": avg,
                    "status": status, "source": label, "unit": "%", "query": expr,
                    "reason": "; ".join(x for x in (pk_error, av_error) if x) or ("" if status == "ok" else "该节点缺少有效采样")}

    dt_start, dt_end = report_datetime(start), report_datetime(end)
    pstore, pstore_error = attempt("本地日累计/调度压力", load_pressure_store, {}) if pressure_from_daily else ({}, None)
    ustore, ustore_error = attempt("本地日累计/并发用户", load_usercnt_store, {}) if pressure_from_daily else ({}, None)
    # 覆盖度体检：不是「有没有记录」，而是「记录能否完整覆盖统计区间」
    pcov = store_coverage(pstore, dt_start, dt_end)
    ucov = store_coverage(ustore, dt_start, dt_end)
    now_ts = time.time()
    # 最近 24h 接口的值，只有在统计区间**完整包含**最近 24 小时时才是同口径的可比数据
    rt_full_window = (end >= now_ts and start <= now_ts - 86400)

    def cov_note(cov_env):
        """把覆盖缺陷拼成一句人话（没缺陷返回空串）"""
        bits = []
        observed = cov_env["observed"]
        if observed["samples"]:
            bits.append(f"本机有效采样 {observed['first']} 至 {observed['last']}，{observed['samples']} 点")
            if observed["gaps"]:
                bits.append(f"{len(observed['gaps'])} 段采样覆盖缺口（约 {observed['missing_seconds']/3600:.2f} 小时）")
        if cov_env["legacy_records"]:
            bits.append("含旧式累计：时间范围未核实，不代表完整覆盖")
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
        limit = float(conc.get(env, cfg["conc_limit"]))
        for label, _key, kind, tpl in APP_METRICS:
            check_cancelled()
            issue_start = len(data["issues"])
            src, note, notes, expr = "Prometheus", "", [], None
            if kind == "sched_pressure":
                coverage_partial = False
                if pstore_error:
                    data["issues"].append(pstore_error)
                cov = pcov[env]
                rt_mx = None
                online, _error = attempt(f"decision-ops/{env}/调度压力",
                    lambda: fo.schedule_pressure(cfg["group"]), (None, 0, None, None))
                raw = getattr(online, "samples", [])
                if raw:
                    selected = [p for p in raw if start*1000 <= p[0] <= end*1000]
                    combined = copy.deepcopy(pstore)
                    peaks.merge_samples(combined, env, selected, peaks.iso(int(now_ts*1000)), 300)
                    cov = store_coverage(combined, dt_start, dt_end)[env]
                    rt_mx = max((v for _, v in selected), default=None)
                    log(f"[调度压力/{env}] 在线采样裁剪至统计期，{len(selected)} 点，峰值={rt_mx}")
                elif rt_full_window:
                    rt_mx = finite_number(online[0])
                    log(f"[调度压力/{env}] 旧适配器最近24h峰值={rt_mx}，覆盖未核实")
                mx, src, notes = pick_value(cov, [("最近24h接口", rt_mx)])
                note = cov_note(cov)
                coverage_partial = not cov["coverage_complete"]
                if mx is None:
                    v = None
                    log(f"  [调度压力/{env}] ⚠ 取不到数据（{note or '无累计记录、接口也未返回'}）")
                else:
                    v = mx / 100.0
                    # 统计期已过去且没拿到同口径值（只有跨边界累计/无数据）→ 默认留空，避免错值
                    if src == "日累计(跨边界)" and dt_end < report_datetime(now_ts - 86400):
                        if getattr(fo, "cfg", {}).get("stale_pressure_fill"):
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
                if ustore_error:
                    data["issues"].append(ustore_error)
                cov = ucov[env]
                info, _error = attempt(f"SkyWalking/{env}/实时并发",
                    lambda: fo.user_count_peak(cfg["group"], start * 1000, end * 1000), {})
                hist, _error = attempt(f"SkyWalking/{env}/历史并发",
                    lambda: fo.user_count_peak_history(cfg["group"], start * 1000, end * 1000), {})
                for error in hist.get("errors", []):
                    issue = f"SkyWalking/{env}/{error}"
                    data["issues"].append(issue)
                    log(f"[采集失败] {issue}")
                raw = info.get("samples") or []
                selected = [p for p in peaks.samples(raw) if start*1000 <= p[0] <= end*1000]
                online_max = max((p[1] for p in selected), default=None) if raw else finite_number(info.get("max"))
                hist_max = finite_number(hist.get("max"))
                mx, src, notes = pick_value(cov, [("实时", online_max), ("历史分析", hist_max)])
                observed = peaks.sample_coverage(ustore, env, dt_start, dt_end, online_users=selected)
                coverage_partial = not observed["complete"]
                if observed["samples"]:
                    note = (f"实时与本机合并采样 {observed['first']} 至 {observed['last']}，"
                            f"{observed['samples']} 点")
                    gaps = observed["gaps"]
                    if gaps:
                        notes.append(f"{len(gaps)} 段采样覆盖缺口，首段 {gaps[0][0]} 至 {gaps[0][1]}")
                    elif coverage_partial:
                        notes.append("只有一个有效时间点，无法确认完整覆盖")
                else:
                    note = "无有效时间点，无法确认统计区间覆盖"
                if coverage_partial and hist_max is not None:
                    notes.append("历史分析为 3 小时粒度，无法补齐采样缺口")
                if src and src.startswith("日累计") and cov["legacy_records"] and mx != cov["observed"]["max"]:
                    coverage_partial = True
                    notes.append("采用旧式累计峰值，时间范围未核实")
                if mx is None:
                    v = None
                    log(f"  [并发用户/{env}] 该区间无有效数据，{note}")
                else:
                    v = mx / limit
                    log(f"  [并发用户/{env}] 峰值={mx}（{src}）÷ {limit}；{note}"
                        + ("；" + "；".join(notes) if notes else ""))
            elif kind == "gc":
                expr = tpl.replace("{app}", f'{{target_belong_app="{app}"}}')
                v, _error = attempt(f"Prometheus/{env}/{label}", lambda: fo.one(fo.pct(expr, start, end, gc_pct, step="2m")))
            else:
                expr = tpl.replace("{app}", f'{{target_belong_app="{app}"}}')
                v, _error = attempt(f"Prometheus/{env}/{label}", lambda: fo.one(fo.peak_by(expr, start, end, by=None)))
            v = finite_number(v)
            errors = data["issues"][issue_start:]
            reason = "；".join(errors + ([note] if note else []) + notes)
            if v is None and not errors:
                reason = reason or "该统计区间无有效采样"
            partial = bool(errors) or src == "日累计(跨边界)" or (kind in ("sched_pressure", "concurrent") and coverage_partial)
            data["apps"][env][label] = {"kind": kind, "peak": v,
                "status": ("partial" if partial else "ok") if v is not None else ("error" if errors else "missing"),
                "source": src or ("decision-ops/日累计" if kind == "sched_pressure" else "SkyWalking/日累计"),
                "reason": reason, "query": expr, "unit": "s" if kind == "gc" else "ratio"}
    check_cancelled()
    missing = sum(m["status"] != "ok" for values in data["servers"].values() for m in values.values())
    missing += sum(m["status"] != "ok" for values in data["apps"].values() for m in values.values())
    data["metadata"]["incomplete_metrics"] = missing
    if missing:
        log(f"[采集] {missing} 项数据缺失、失败或覆盖不完整，请在结果预览中检查来源与原因；未按零值代替")
    return data


# ============================== 阈值 ==============================
def _nums(text):
    text = str(text).replace('＞', '>').replace('％', '%')
    return [float(x) for x in re.findall(r'>\s*(\d+(?:\.\d+)?)', text)]


def _norm(text, nums):
    return [n / 100 for n in nums] if any(c in str(text) for c in ('%', '％')) else nums


def parse_header_rule(text):
    if not text:
        return [], None
    nums = _norm(text, _nums(text))
    if len(nums) >= 2:
        return nums[:2], ("and" if any(c in str(text) for c in ('&', '且', '并且')) else "or")
    if len(nums) == 1:
        return nums, "single"
    return [], None


def parse_note(text):
    if not text:
        return None, None
    nums = _norm(text, _nums(text))
    return (nums[0] if len(nums) > 0 else None), (nums[1] if len(nums) > 1 else None)


def _template_layout(ws):
    """Locate rows by their labels; column meanings stay compatible with existing templates."""
    from fineops_runtime import check_cancelled
    check_cancelled()
    header_candidates = []
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 200), min_col=7, max_col=14):
        texts = [str(c.value or '') for c in row]
        if ('CPU' in texts[0].upper() and 'CPU' in texts[1].upper()
                and '内存' in texts[2] and '内存' in texts[3]):
            header_candidates.append(row[0].row)
    if len(header_candidates) != 1:
        raise ValueError('模板需要唯一的服务器阈值表头（G/H: CPU，I/J: 内存，K~N: 磁盘/Inode）')
    header_row = header_candidates[0]
    servers, apps, warnings = {}, {}, []
    for row in ws.iter_rows(min_row=header_row + 1, max_col=1):
        check_cancelled()
        text = str(row[0].value or '').strip()
        ip_match = re.fullmatch(r'.*?\b((?:\d{1,3}\.){3}\d{1,3})\b.*?', text)
        if ip_match and all(int(p) <= 255 for p in ip_match.group(1).split('.')):
            ip = ip_match.group(1)
            if ip in servers:
                raise ValueError(f'模板重复服务器 {ip}：A{servers[ip]}、{row[0].coordinate}')
            servers[ip] = row[0].row
        if not text or text.startswith(('本周', '服务器小结', '应用小结')):
            continue
        entry = match_metric(text)
        if entry:
            canon = entry[0]
            if canon in apps:
                raise ValueError(f'模板重复指标 {canon}：A{apps[canon]}、{row[0].coordinate}')
            apps[canon] = row[0].row
    if not servers:
        raise ValueError('模板未找到服务器 IP 行（A 列）')
    if not apps:
        raise ValueError('模板未找到应用指标行（A 列）')
    for c in range(7, 15):
        if not parse_header_rule(ws.cell(header_row, c).value)[0]:
            raise ValueError(f'阈值无法识别：{ws.cell(header_row, c).coordinate}，请使用 >70% 等格式')
    for canon, row in apps.items():
        for c in (5, 9):
            if parse_note(ws.cell(row, c).value)[0] is None:
                warnings.append(f'{ws.cell(row, c).coordinate}（{canon}）未设置可识别预警阈值，将标记“未设置”')
    missing = [ip for ip in SERVER_ENV if ip not in servers]
    if missing:
        warnings.append('模板没有这些服务器的行：' + '、'.join(missing))
    missing_apps = [entry[0] for entry in APP_METRICS if entry[0] not in apps]
    if missing_apps:
        warnings.append('模板没有这些指标的行：' + '、'.join(missing_apps))
    # Refuse to destroy formulas or merged cells in value/status positions.
    targets = [(r, c) for r in servers.values() for c in range(2, 15)]
    targets += [(r, c) for r in apps.values() for c in (2, 3, 4, 6, 7, 8)]
    for r, c in targets:
        cell = ws.cell(r, c)
        if cell.data_type == 'f' or cell.__class__.__name__ == 'MergedCell':
            raise ValueError(f'模板数据位置 {cell.coordinate} 是公式或合并单元格，已停止以保护模板')
    app_first = min(apps.values())
    app_summary = app_first - 2
    for merged in ws.merged_cells.ranges:
        if (merged.min_col == 1 and merged.max_col >= 9 and merged.min_row == merged.max_row
                and max(servers.values()) < merged.min_row < app_first):
            text = str(ws.cell(merged.min_row, 1).value or '')
            if text.startswith(('本周', '已采集', '应用小结')) or merged.min_row == app_first - 2:
                app_summary = merged.min_row
    return {'header_row': header_row, 'server_rows': servers, 'app_rows': apps,
            'server_summary_row': header_row - 1, 'app_summary_row': app_summary,
            'warnings': warnings}


def read_thresholds(ws) -> dict:
    layout = _template_layout(ws)
    header = {str(c): ws.cell(layout['header_row'], c).value for c in range(7, 15)}
    notes = {canon: [ws.cell(r, 5).value, ws.cell(r, 9).value]
             for canon, r in layout['app_rows'].items()}
    return {'header': header, 'notes': notes}


def apply_thresholds(ws, t: dict):
    layout = _template_layout(ws)
    for c, value in (t.get('header') or {}).items():
        if str(c) not in {str(i) for i in range(7, 15)}:
            raise ValueError(f'阈值快照含不支持的表头列：{c}')
        cell = ws.cell(layout['header_row'], int(c))
        if cell.data_type == 'f' or cell.__class__.__name__ == 'MergedCell':
            raise ValueError(f'阈值位置 {cell.coordinate} 是公式或合并单元格，不能沿用快照')
        cell.value = value
    for canon, row in layout['app_rows'].items():
        pair = (t.get('notes') or {}).get(canon)
        if isinstance(pair, list) and len(pair) == 2:
            for c in (5, 9):
                cell = ws.cell(row, c)
                if cell.data_type == 'f' or cell.__class__.__name__ == 'MergedCell':
                    raise ValueError(f'阈值位置 {cell.coordinate} 是公式或合并单元格，不能沿用快照')
            ws.cell(row, 5).value, ws.cell(row, 9).value = pair
    _template_layout(ws)  # Validate the resulting thresholds before collecting/writing.


def load_saved_thresholds():
    try:
        with open(THRESH_FILE, encoding='utf-8') as fh:
            value = json.load(fh)
        if not isinstance(value, dict):
            raise ValueError('快照应为 JSON 对象')
        return value
    except FileNotFoundError:
        return None
    except (ValueError, OSError) as exc:
        log(f'[警告] 阈值快照无法读取，使用模板阈值：{exc}')
        return None


def save_thresholds(t: dict):
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix='.thresholds-', suffix='.tmp', dir=os.path.dirname(THRESH_FILE))
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump(t, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, THRESH_FILE)
    except (OSError, ValueError) as exc:
        log(f'[警告] 阈值快照保存失败: {exc}')
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)


def _brief(t: dict) -> str:
    h = (t or {}).get('header') or {}
    return ' ; '.join(str(h.get(str(c))).replace('\n', ' ') for c in (7, 9, 11, 13))


def _finite_number(value):
    import math
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def judge(v, warn):
    v, warn = _finite_number(v), _finite_number(warn)
    if v is None:
        return '数据缺失'
    if warn is None:
        return '未设置'
    return '是' if v > warn else '否'


def _judge_server(avg, peak, rule):
    thresholds, mode = rule
    if not thresholds:
        return '未设置'
    avg, peak = _finite_number(avg), _finite_number(peak)
    if peak is None or (len(thresholds) == 2 and avg is None):
        return '数据缺失'
    if len(thresholds) == 1:
        hit = peak / 100 > thresholds[0]
    else:
        hits = (avg / 100 > thresholds[0], peak / 100 > thresholds[1])
        hit = all(hits) if mode == 'and' else any(hits)
    return '是' if hit else '否'


def _open_report_template(src, expected_signature=None):
    import zipfile
    if load_workbook is None:
        raise RuntimeError('缺少 openpyxl，请安装运行依赖')
    if not src or os.path.splitext(src)[1].lower() != '.xlsx':
        raise ValueError('请选择 .xlsx 周报模板（不支持 .xls 或带宏文件）')
    if not os.path.isfile(src):
        raise ValueError(f'模板文件不存在：{src}')
    try:
        # Verify and parse the same snapshot even if Excel replaces the path concurrently.
        with open(src, 'rb') as stream:
            content = stream.read()
            stat = os.fstat(stream.fileno())
        signature = [len(content), stat.st_mtime_ns, hashlib.sha256(content).hexdigest()]
        if expected_signature is not None and list(expected_signature) != signature:
            raise ValueError('模板在预览后已被修改，请重新预检并采集预览后生成周报')
        snapshot = io.BytesIO(content)
        with zipfile.ZipFile(snapshot) as archive:
            unsupported = [name for name in archive.namelist() if name.startswith(
                ('xl/slicers/', 'xl/slicerCaches/', 'xl/activeX/', 'xl/ctrlProps/',
                 'xl/embeddings/', 'xl/threadedComments/', 'customXml/'))]
            if unsupported:
                raise ValueError('模板包含 openpyxl 不能可靠保留的高级对象：' + '、'.join(unsupported[:3]))
            if any(name.startswith('xl/media/') for name in archive.namelist()):
                try:
                    import PIL.Image
                except ImportError as exc:
                    raise ValueError('模板含图片，当前环境缺少 Pillow；请安装完整依赖以保留图片') from exc
        snapshot.seek(0)
        wb = load_workbook(snapshot, data_only=False, keep_links=True)
    except Exception as exc:
        raise ValueError(f'无法读取 Excel 模板，请检查文件是否损坏或被独占：{src}（{exc}）') from exc
    if SHEET not in wb.sheetnames:
        wb.close()
        raise ValueError(f'模板缺少“{SHEET}”工作表，现有工作表：' + '、'.join(wb.sheetnames))
    return wb, signature


def validate_template(src):
    """Read-only preflight. No network access and no file writes."""
    wb, signature = _open_report_template(src)
    try:
        layout = _template_layout(wb[SHEET])
        return dict(layout, sheet=SHEET, source=os.path.abspath(src),
                    thresholds=read_thresholds(wb[SHEET]), template_signature=signature)
    finally:
        wb.close()


def _report_plan(ws, data, conc=None):
    layout = _template_layout(ws)
    warnings, rows, writes = list(layout['warnings']), [], []
    warnings.extend(str(issue) for issue in (data.get('issues') or []))
    server_alerts, app_alerts = [], []
    server_missing = app_missing = app_unconfigured = server_partial = app_partial = 0
    hdr = {c: parse_header_rule(ws.cell(layout['header_row'], c).value) for c in range(7, 15)}
    for ip, row in layout['server_rows'].items():
        from fineops_runtime import check_cancelled
        check_cancelled()
        record = (data.get('servers') or {}).get(ip) or {}
        specs = (('cpu', 'CPU', (2,), 7, 8), ('mem', '内存', (3,), 9, 10),
                 ('disk', '数据/系统目录', (4, 5), 11, 12), ('inode', 'Inode', (6,), 13, 14))
        for key, name, value_cols, warn_col, scale_col in specs:
            item = record.get(key) or {}
            peak, avg = _finite_number(item.get('peak')), _finite_number(item.get('avg'))
            warn = _judge_server(avg, peak, hdr[warn_col])
            scale = _judge_server(avg, peak, hdr[scale_col])
            if peak is None or '数据缺失' in (warn, scale):
                server_missing += 1
            if item.get('status') == 'partial':
                server_partial += 1
                warnings.append(f'{ip} {name} 为部分数据：{item.get("reason") or "覆盖不完整"}；不能据此认定整期正常')
            for col in value_cols:
                writes.append((row, col, round(peak, 1) if peak is not None else None, None))
            writes.extend(((row, warn_col, warn, 'status'), (row, scale_col, scale, 'status')))
            if warn == '是':
                server_alerts.append(f'{ip} {name}')
            if scale == '是':
                server_alerts.append(f'{ip} {name}扩容')
            basis = '；'.join(str(ws.cell(layout['header_row'], c).value).replace('\n', ' ')
                             for c in (warn_col, scale_col))
            rows.append({'section': '服务器', 'target': ip, 'metric': name, 'value': peak, 'avg': avg,
                         'unit': '%', 'warn': warn, 'scale': scale, 'basis': basis,
                         'status': item.get('status') or ('数据缺失' if peak is None else '已采集'),
                         'source': item.get('source') or 'Prometheus',
                         'error': item.get('error') or '',
                         'reason': item.get('reason') or item.get('error') or '',
                         'query': item.get('query') or '',
                         'cell': ' / '.join(ws.cell(row, c).coordinate for c in value_cols),
                         'warn_cell': ws.cell(row, warn_col).coordinate,
                         'scale_cell': ws.cell(row, scale_col).coordinate})
    for canon, row in layout['app_rows'].items():
        entry = next(entry for entry in APP_METRICS if entry[0] == canon)
        kind = entry[2]
        for env, col_value, col_warn, col_scale, col_note in (('BI', 2, 3, 4, 5), ('FR', 6, 7, 8, 9)):
            item = ((data.get('apps') or {}).get(env) or {}).get(canon) or {}
            value = _finite_number(item.get('peak'))
            note = ws.cell(row, col_note).value
            warn_threshold, scale_threshold = parse_note(note)
            warn, scale = judge(value, warn_threshold), judge(value, scale_threshold)
            if value is None:
                app_missing += 1
            if item.get('status') == 'partial':
                app_partial += 1
                warnings.append(f'{env} {canon} 为部分数据：{item.get("reason") or "覆盖不完整"}；不能据此认定整期正常')
            if warn_threshold is None:
                app_unconfigured += 1
            excel_value = None if value is None else (f'{value:.2f}s' if kind == 'gc' else round(value, 4))
            writes.extend(((row, col_value, excel_value, 'pressure' if kind == 'sched_pressure' else None),
                           (row, col_warn, warn, 'status'), (row, col_scale, scale, 'status')))
            if warn == '是':
                app_alerts.append(f'{env} {canon}')
            elif scale == '是':
                app_alerts.append(f'{env} {canon}扩容')
            default_source = ('decision-ops / 日累计' if kind == 'sched_pressure' else
                              'SkyWalking / 日累计' if kind == 'concurrent' else 'Prometheus')
            basis = str(note or '未设置阈值').replace('\n', ' ')
            if kind == 'concurrent' and conc and conc.get(env):
                basis += f'；并发峰值 ÷ 承载上限 {conc[env]}'
            rows.append({'section': '应用', 'target': env, 'metric': canon, 'value': value,
                         'unit': 's' if kind == 'gc' else '比率', 'warn': warn, 'scale': scale,
                         'basis': basis,
                         'status': item.get('status') or ('数据缺失' if value is None else '已采集'),
                         'source': item.get('source') or default_source,
                         'error': item.get('error') or '',
                         'reason': item.get('reason') or item.get('error') or '',
                         'query': item.get('query') or '',
                         'cell': ws.cell(row, col_value).coordinate,
                         'warn_cell': ws.cell(row, col_warn).coordinate,
                         'scale_cell': ws.cell(row, col_scale).coordinate})
    def summary(alerts, missing):
        text = ('本周有 ' + str(len(alerts)) + ' 项达到预警/扩容值：' + '；'.join(alerts[:10])) if alerts else '已采集指标未达到预警/扩容值。'
        return text + (f' 另有 {missing} 项数据缺失，不能判定是否正常。' if missing else '')
    if server_missing or app_missing:
        warnings.append(f'数据缺失：服务器 {server_missing} 项、应用 {app_missing} 项；数值留空，判定标为“数据缺失”')
    server_summary, app_summary = summary(server_alerts, server_missing), summary(app_alerts, app_missing)
    if server_partial:
        server_summary += f' 另有 {server_partial} 项仅有部分数据，不能据此认定整期正常。'
    if app_partial:
        app_summary += f' 另有 {app_partial} 项仅有部分数据，不能据此认定整期正常。'
    if app_unconfigured:
        app_summary += f' 另有 {app_unconfigured} 项未设置预警阈值，未参与正常性判定。'
    for row, value in ((layout['server_summary_row'], server_summary), (layout['app_summary_row'], app_summary)):
        if row > 0:
            cell = ws.cell(row, 1)
            supported_text = str(cell.value or '').startswith(('本周', '已采集', '服务器小结', '应用小结'))
            merged_anchor = any(m.min_row == row == m.max_row and m.min_col == 1 and m.max_col >= 9
                                for m in ws.merged_cells.ranges)
            if cell.data_type == 'f' or cell.__class__.__name__ == 'MergedCell':
                warnings.append(f'{cell.coordinate} 为公式/合并从属单元格，保留原有小结')
            elif not (supported_text or merged_anchor):
                warnings.append(f'{cell.coordinate} 无法确认是小结位置，保留原内容；请在结果预览查看小结')
            else:
                writes.append((row, 1, value, None))
    return {'rows': rows, 'warnings': warnings, 'server_summary': server_summary,
            'app_summary': app_summary, 'thresholds': read_thresholds(ws), '_writes': writes}


def preview_report(src, data, apply_thr=None, conc=None):
    """Use exactly the same row locations, conversion and decisions as fill()."""
    wb, signature = _open_report_template(src)
    try:
        ws = wb[SHEET]
        if apply_thr:
            apply_thresholds(ws, apply_thr)
        result = _report_plan(ws, data, conc=conc)
        result.pop('_writes')
        result.update(source=os.path.abspath(src), sheet=SHEET, template_signature=signature)
        return result
    finally:
        wb.close()


# ============================== 写 Excel ==============================
def _same_report_file(src, out):
    if not src or not out:
        return False
    if os.path.normcase(os.path.realpath(src)) == os.path.normcase(os.path.realpath(out)):
        return True
    try:
        return os.path.samefile(src, out)  # Hard links and Windows short-name aliases.
    except FileNotFoundError:
        return False


def validate_report_output(src, out):
    if not out or os.path.splitext(out)[1].lower() != '.xlsx':
        raise ValueError('输出文件必须是 .xlsx')
    if _same_report_file(src, out):
        raise ValueError('输出文件与原模板相同，请另选文件名或使用建议路径，避免覆盖原模板。')
    if not os.path.isdir(os.path.dirname(os.path.abspath(out))):
        raise ValueError('输出目录不存在，请先选择有效目录')


def _save(wb, src, out):
    """Save beside the target, then atomically replace it; never silently rename a locked target."""
    from fineops_runtime import check_cancelled
    check_cancelled()
    validate_report_output(src, out)
    out = os.path.abspath(out)
    directory = os.path.dirname(out)
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix='.fineops-report-', suffix='.xlsx', dir=directory)
        os.close(fd)
        wb.save(tmp)
        check_cancelled()
        validate_report_output(src, out)
        if os.path.exists(out):
            backup = out + '.bak'
            if os.path.exists(backup):
                backup = out + f'.{dt.datetime.now():%Y%m%d-%H%M%S-%f}.bak'
            shutil.copy2(out, backup)  # A failed backup must prevent overwriting an existing file.
            log(f'[备份] {backup}')
        os.replace(tmp, out)
        return out
    except PermissionError as exc:
        raise PermissionError(f'无法写入“{out}”。请关闭 Excel 中的该文件，并检查目录写入权限后重试；原目标文件保持完整。') from exc
    except OSError as exc:
        raise OSError(f'保存周报失败“{out}”：{exc}；未完成的临时文件将被清理。') from exc
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError as exc:
                log(f'[警告] 临时文件清理失败：{tmp}（{exc}）')


def suggest_output(src: str, start: dt.datetime, end: dt.datetime) -> str:
    iso = end.isocalendar()
    name = f'{iso[0]}-W{iso[1]}-周报（{start.month}.{start.day}-{end.month}.{end.day}）.xlsx'
    output = os.path.join(_desktop(), name)
    if _same_report_file(src, output):
        base = os.path.splitext(output)[0] + '-已生成'
        output = base + '.xlsx'
        index = 2
        while os.path.lexists(output):
            output = f'{base}-{index}.xlsx'
            index += 1
    return output


def _report_period_text(data):
    metadata = (data or {}).get('metadata') or {}
    start, end = metadata.get('start'), metadata.get('end')
    if start is None or end is None:
        return None
    try:
        start_date = report_datetime(float(start)).date()
        end_date = report_datetime(float(end)).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return (f'{start_date.year} 年 {start_date.month} 月 {start_date.day} 日 - '
            f'{end_date.year} 年 {end_date.month} 月 {end_date.day} 日')


def _update_overview_period(wb, data):
    if '周报总览' not in wb.sheetnames:
        return
    period = _report_period_text(data)
    if period is None:
        log('[警告] 采集结果没有有效统计日期，未更新周报总览报告周期。')
        return
    ws = wb['周报总览']
    for row in range(1, ws.max_row + 1):
        label = ws.cell(row, 1).value
        if isinstance(label, str) and label.strip() == '报告周期':
            ws.cell(row, 2).value = period
            return
    log('[警告] 周报总览中未找到“报告周期”标签，未更新报告周期。')


def fill(src, out, data, dry=False, apply_thr=None, conc=None, expected_signature=None):
    if not dry:
        validate_report_output(src, out)
    wb, _ = _open_report_template(src, expected_signature)
    try:
        ws = wb[SHEET]
        if apply_thr:
            apply_thresholds(ws, apply_thr)
        plan = _report_plan(ws, data, conc=conc)
        _update_overview_period(wb, data)
        for row, col, value, style in plan['_writes']:
            cell = ws.cell(row, col)
            cell.value = value
            if style == 'pressure':
                cell.number_format = '0%'
            elif style == 'status':
                if value == '是':
                    cell.fill = PatternFill(fill_type='solid', fgColor=YELLOW_HEX)
                elif cell.fill.fill_type == 'solid' and cell.fill.fgColor.type == 'rgb' and cell.fill.fgColor.rgb == YELLOW_HEX:
                    cell.fill = PatternFill(fill_type=None)
        for warning in plan['warnings']:
            log('[警告] ' + warning)
        log('服务器小结：' + plan['server_summary'])
        log('应用小结：' + plan['app_summary'])
        if dry:
            log('[DRY-RUN] 仅预览，未写文件。')
            return None, plan['thresholds']
        return _save(wb, src, out), plan['thresholds']
    finally:
        wb.close()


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
    cmd, arg = _autostart_command()
    if getattr(sys, "frozen", False):
        arg = "--schedule-daemon"
    else:
        arg = f'"{os.path.abspath(__file__)}" --schedule-daemon'
    # Task Scheduler does not inherit a launcher shell's working/data directory.
    import subprocess as sp
    arg += " " + sp.list2cmdline(["--data-dir", data_dir()])
    plan = peak_schedule.settings(cfg)
    xml = peak_schedule.task_xml(cmd, arg, _current_user() or "", app_dir(),
                                 delay_min=plan.get("delay_min", 1),
                                 catch_up=plan["catch_up"])
    fd, path = tempfile.mkstemp(prefix="fineops-task-", suffix=".xml")
    with os.fdopen(fd, "w", encoding="utf-16") as stream:
        stream.write(xml)
    return path


def _schtasks_create(tmp):
    """方式一：schtasks 命令行"""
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


def _launch_schedule_daemon():
    """Start the quiet per-user APScheduler process; Windows task relaunches it at logon."""
    if os.name != "nt":
        raise RuntimeError("后台调度进程仅支持 Windows")
    command, _ = _autostart_command()
    args = [command]
    if not getattr(sys, "frozen", False):
        args.append(os.path.abspath(__file__))
    args.extend(("--schedule-daemon", "--data-dir", data_dir()))
    subprocess.Popen(args, cwd=app_dir(), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, creationflags=0x00000008 | 0x08000000)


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
    """Register periodic statistics, preserving the previous task on registration error."""
    if _schtasks_disabled():
        return False, "当前环境禁用了任务计划程序", None
    tmp = _write_task_xml(cfg)
    try:
        ok, msg = _schtasks_create(tmp)
        if not ok:
            ok, other = _ps_register(tmp)
            if not ok: return False, msg + "\n" + other, None
        # Query verifies the registered definition; never label a Run key as periodic.
        import xml.etree.ElementTree as ET
        result = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME, "/XML"],
                                capture_output=True, timeout=30)
        actual = ET.fromstring(result.stdout)
        ns = {"t": peak_schedule.NS}
        triggers = actual.find(".//t:Triggers", namespaces=ns)
        command = actual.findtext(".//t:Exec/t:Command", namespaces=ns)
        arguments = actual.findtext(".//t:Exec/t:Arguments", default="", namespaces=ns)
        if result.returncode or triggers is None or triggers.find("t:LogonTrigger", ns) is None or command != _autostart_command()[0] or "--schedule-daemon" not in arguments or "--data-dir" not in arguments:
            return False, "计划任务注册后校验未通过，请检查系统任务定义", None
        _runkey_remove()
        return True, "已注册登录启动任务并启用持久化调度；仅统计峰值，不自动写 Excel 或飞书", "task"
    except Exception as ex:
        return False, "计划任务注册/核对失败：" + str(ex), None
    finally:
        try: os.unlink(tmp)
        except OSError: pass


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


def peak_task_status():
    if _schtasks_disabled(): return "当前环境禁用 Windows 任务查询"
    import xml.etree.ElementTree as ET
    result = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME, "/XML"], capture_output=True, timeout=30)
    if result.returncode:
        return "系统任务不存在或无权查询 · 请保存并应用设置后重试"
    root = ET.fromstring(result.stdout)
    ns = {"t": peak_schedule.NS}
    logon = root.find(".//t:LogonTrigger", namespaces=ns)
    arguments = root.findtext(".//t:Exec/t:Arguments", namespaces=ns) or ""
    if logon is None or "--schedule-daemon" not in arguments:
        return "检测到旧版峰值任务 · 请保存并应用以升级为精准调度"
    enabled = root.findtext(".//t:Settings/t:Enabled", default="true", namespaces=ns)
    plan = peak_schedule.settings(load_config())
    text = f"系统登录启动任务{'已启用' if enabled == 'true' else '已禁用'} · 北京时间 {plan['mode']}：{plan['spec']}"
    text += "\n调度方式：APScheduler 持久化任务库"
    path = os.path.join(data_dir(), "peak-task-result.json")
    try:
        with open(path, encoding="utf-8") as stream: last = json.load(stream)
        text += f"\n最近运行：{last['finished_at']} · {last['status']}"
        if last.get("error"): text += " · " + last['error']
    except FileNotFoundError: text += "\n暂无本机定时运行结果"
    return text


# ============================== 周期解析 ==============================
def parse_week(src, start, end):
    """Calendar dates are always interpreted in Beijing time, including cross-year filenames."""
    tz = dt.timezone(dt.timedelta(hours=8))
    if bool(start) != bool(end):
        raise ValueError('开始与结束日期必须同时填写')
    if start and end:
        s = dt.datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=tz)
        e = dt.datetime.strptime(end, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=tz)
        if s > e:
            raise ValueError('统计开始日期不能晚于结束日期')
        return s, e
    m = re.search(r'(\d{4})-W(\d+)', os.path.basename(src or ""))
    m2 = re.search(r'[（(]\s*(\d+)\.(\d+)\s*-\s*(\d+)\.(\d+)\s*[)）]', os.path.basename(src or ""))
    if m and m2:
        y, week = int(m.group(1)), int(m.group(2))
        anchor = dt.date.fromisocalendar(y, week, 7)
        sm, sd, em, ed = (int(x) for x in m2.groups())
        # ISO week 1 can end in December of the preceding calendar year.
        candidates = []
        for ey in range(y - 1, y + 2):
            try:
                e = dt.datetime(ey, em, ed, 23, 59, 59, tzinfo=tz)
                sy = ey - 1 if (sm, sd) > (em, ed) else ey
                s = dt.datetime(sy, sm, sd, tzinfo=tz)
            except ValueError:
                continue
            if e.isocalendar()[:2] == (y, week):
                candidates.append((abs((e.date() - anchor).days), s, e))
        if candidates:
            _, s, e = min(candidates)
            return s, e
        raise ValueError('文件名的 ISO 周号与日期区间不一致，请手工指定开始/结束日期')
    raise ValueError("无法从文件名解析统计周期，请手工指定开始/结束日期")


# ============================== 核心动作 ==============================
def do_fill(cfg, src, out, start, end, use_saved_thr, dry=False, confirm=None):
    if not dry:
        validate_report_output(src, out)
    validate_template(src)
    if start > end:
        raise ValueError('统计开始日期不能晚于结束日期')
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
            f = lambda v: f"{v:.2f}s" if v is not None else "-"
            log(f"  {label:<26} BI={f(bi):>9}  FR={f(fr):>9}")
        else:
            f = lambda v: f"{v:.4f}" if v is not None else "-"
            log(f"  {label:<26} BI={f(bi):>10}  FR={f(fr):>10}")

    conc = {'BI': cfg.get('conc_limit_bi'), 'FR': cfg.get('conc_limit_fr')}
    preview = preview_report(src, data, apply_thr=apply_thr, conc=conc)
    for warning in preview['warnings']:
        log('[预览] ' + warning)
    approved = confirm(preview) if callable(confirm) else False
    if not dry and not approved:
        log('[取消] 未确认写入，未生成 Excel。')
        return None
    real, eff = fill(src, out, data, dry=dry, apply_thr=apply_thr, conc=conc,
                     expected_signature=preview['template_signature'])
    if not dry:
        save_thresholds(eff)
    return real


def do_autostart_run():
    """静默入口仅做每日采集；日志统一由 log() 原子追加、脱敏和轮转。"""
    _do_autostart(load_config())


def do_scheduled_run(cfg=None):
    cfg = copy.deepcopy(cfg or load_config())
    if not cfg.get("autostart_enabled"):
        log("[定时统计] 未启用，退出")
        return
    validate_config(cfg)
    plan = peak_schedule.settings(cfg)
    cfg["_scheduled_run"] = True
    # Nonzero failures activate the persistent scheduler's bounded retry policy.
    outcome = {"started_at": peaks.iso(int(time.time() * 1000)), "status": "成功"}
    try:
        with FileLock("task"):
            check_cancelled()
            result = env_check(cfg, allow_atrust=True, popup_if_logged_out=False, need_feishu=False)
            if not result.get("network", {}).get("ok"):
                raise RuntimeError("定时统计内网不可达，等待后台调度有限重试")
            collect_daily(FineOps(cfg).login(), cfg)
            log("[定时统计] 完成；已保存实际时间点及覆盖诊断")
    except Exception as ex:
        outcome.update(status="失败/部分完成", error=redact(ex))
        raise
    finally:
        outcome["finished_at"] = peaks.iso(int(time.time() * 1000))
        atomic_json(os.path.join(data_dir(), "peak-task-result.json"), outcome)


def _scheduled_peak_job(expected_signature=None):
    """Stable, serializable callable; ignore jobs from superseded configurations."""
    cfg = load_config(require_existing=True)
    if cfg.get("_config_error"):
        raise RuntimeError("无法读取定时统计配置，未执行本次采集")
    if expected_signature is not None and peak_schedule.plan_signature(cfg) != expected_signature:
        return
    do_scheduled_run(cfg)


def _run_schedule_daemon():
    """Run an independent persistent scheduler process, surviving GUI shutdown."""
    from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MISSED, EVENT_JOB_EXECUTED
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
    from sqlalchemy.pool import NullPool

    state_path = os.path.join(data_dir(), "scheduler-state.json")
    with FileLock("scheduler"):
        try:
            with open(state_path, encoding="utf-8") as stream:
                state = json.load(stream)
        except (OSError, ValueError):
            state = {}
        scheduler = BackgroundScheduler(
            jobstores={"default": SQLAlchemyJobStore(url=peak_schedule.job_store_url(data_dir()),
                                                     engine_options={"poolclass": NullPool})},
            timezone=peak_schedule.TZ, job_defaults={"coalesce": True, "max_instances": 1},
        )
        controller = peak_schedule.PersistentSchedule(
            scheduler, _scheduled_peak_job, lambda: load_config(require_existing=True),
            lambda value: atomic_json(state_path, value), log, state,
        )
        scheduler.add_listener(controller.on_event, EVENT_JOB_ERROR | EVENT_JOB_MISSED | EVENT_JOB_EXECUTED)
        scheduler.start(paused=True)
        active = False
        try:
            while scheduler.running:
                try:
                    enabled = controller.sync()
                except Exception as ex:
                    log("[定时统计] 刷新任务失败，5 秒后重试：" + redact(ex))
                    enabled = None
                if enabled is False:
                    log("[定时统计] 未启用，后台进程退出")
                    return
                if enabled is None:
                    if active:
                        scheduler.pause()
                        active = False
                    time.sleep(5)
                    continue
                if not active:
                    scheduler.resume()
                    active = True
                    log("[定时统计] 后台调度进程已启动；关闭主界面不会中断")
                time.sleep(1)
        finally:
            if scheduler.running:
                # Keep the scheduler lock until an already running collection finishes.
                scheduler.shutdown(wait=True)


def _do_autostart(cfg):
    if not cfg.get("autostart_enabled"):
        log("[自启动] 未启用，退出")
        return
    validate_config(cfg)
    # 验证失败立即终止，不能把坏配置降级成不限时间窗。
    delay = int(cfg.get("boot_delay_min") or 0)
    if delay > 0:
        log(f"[自启动] 开机/唤醒后等待 {delay} 分钟 ...")
        interruptible_wait(delay * 60)
    check_cancelled()
    h0, m0 = (int(x) for x in cfg["morning_start"].split(":"))
    h1, m1 = (int(x) for x in cfg["morning_end"].split(":"))
    now = report_datetime(time.time())
    lo = now.replace(hour=h0, minute=m0, second=0, microsecond=0)
    hi = now.replace(hour=h1, minute=m1, second=59, microsecond=999999)
    if not (lo <= now <= hi):
        log(f"[自启动] 当前北京时间 {now:%H:%M} 不在窗口 {cfg['morning_start']}~{cfg['morning_end']} 内，退出")
        return
    # 等待期间不占锁，避免开机延迟期间阻挡用户手动运行。
    with FileLock("task"):
        log("[自启动] 检查 FineOps 网络 …")
        check_cancelled()
        res = env_check(cfg, allow_atrust=True, popup_if_logged_out=False, need_feishu=False)
        if not res.get("network", {}).get("ok"):
            log("[自启动] 内网仍不可达，本次采集跳过（下次触发会重试）")
            return
        check_cancelled()
        fo = FineOps(cfg).login()
        result = collect_daily(fo, cfg)
        if result.failures:
            log(f"[自启动] 部分完成，{len(result.failures)} 个来源需核对，已保存可用数据")
        else:
            log("[自启动] 每日采集完成（报表和飞书请在界面预览确认）")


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
    ap.add_argument("--yes", action="store_true", help="已确认预览目标后允许生成 Excel（不影响飞书）")
    args = ap.parse_args(argv)

    cfg = load_config()
    validate_config(cfg)
    src = args.src
    if not src:
        src = pick_xlsx(use_gui=not args.no_gui)
    if not src or not os.path.isfile(src):
        raise SystemExit("未选择有效的周报文件")
    src = os.path.abspath(src)
    print("源文件:", src)

    s, e = parse_week(src, args.start, args.end)
    out = args.out or suggest_output(src, s, e)
    if not args.dry_run:
        try:
            validate_report_output(src, out)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
    print(f"统计区间: {s:%Y-%m-%d %H:%M} ~ {e:%Y-%m-%d %H:%M}")
    print("输出文件:", out)

    use_saved = False
    if args.thresholds == "saved":
        use_saved = True
    elif args.thresholds == "ask":
        cur = validate_template(src)["thresholds"]
        sv = load_saved_thresholds()
        if sv and sv != cur:
            print("文件里  :", _brief(cur))
            print("上次保存:", _brief(sv))
            use_saved = input("沿用上次保存的阈值？(Y/n) ").strip().lower() in ("", "y", "yes", "是")

    def confirm(preview):
        print(f"\n模板：{src}\n输出：{out}\n统计期：{s.isoformat()} ~ {e.isoformat()}")
        for row in preview["rows"]:
            print(f"{row['target']} | {row['metric']} | {row['value']} {row['unit']} | {row['status']} | 预警 {row['warn']} | 扩容 {row['scale']}")
            print(f"  来源：{row['source']}；依据：{row['basis']}；{row.get('reason', '')}")
        if args.dry_run:
            return False
        if args.yes:
            return True
        if not sys.stdin or not sys.stdin.isatty():
            raise ValueError("非交互模式未确认写入。先用 --dry-run 核对，再加 --yes 允许生成 Excel")
        return input("确认按以上目标与预览生成 Excel？输入 YES：").strip() == "YES"
    try:
        real = do_fill(cfg, src, out, s, e, use_saved, dry=args.dry_run, confirm=confirm)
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
        handle, probe = tempfile.mkstemp(prefix=".fineops-probe-", dir=path)
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def _profile_dir():
    """登录态保存在当前用户数据目录；分发源码与 exe 均不携带浏览器身份。"""
    # 安装目录与源码目录中的登录态不自动复用，避免把分发副本当作当前用户身份。
    return os.path.join(data_dir(), "feishu_profile")


FEISHU_WEB_PROFILE = _profile_dir()
FEISHU_WEB_LEDGER = os.path.join(data_dir(), "feishu_ledger.json")
FEISHU_EDGE_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)
# 已移除历史认证与操作载荷的 protobuf 协议外壳；第 8 字段仅在内存中填入当前会话。
_TEMPLATE_FRAME_B64 = 'CAEQARgCIAEqDAoGcmVxX2lkEgIxNCqJAQoHY29udGV4dBJ+b3M9d2luZG93czthcHBfdmVyc2lvbj0xLjAuMjAuMTQ1MTtvc192ZXJzaW9uPTEwO3BsYXRmb3JtPXdlYjtyZXF1ZXN0X2lkPURZMkF6cmlINTVTbC0yYzg1OWI3YWUxNzUzYmZlNWQzODkzZDA5OTExMGFiNGE4YmY3NDQzKosBCgp1c2VyX2FnZW50En1Nb3ppbGxhLzUuMCAoV2luZG93cyBOVCAxMC4wOyBXaW42NDsgeDY0KSBBcHBsZVdlYktpdC81MzcuMzYgKEtIVE1MLCBsaWtlIEdlY2tvKSBDaHJvbWUvMTUxLjAuMC4wIFNhZmFyaS81MzcuMzYgRWRnLzE1MS4wLjAuMCokCgl4LWNvbW1hbmQSF2FwaS5iaXRhYmxlLnJjZS5tZXNzYWdlKg8KB2RvYy1iaXoSBExhcmsqEQoGZG9jLW9zEgd3aW5kb3dzKhMKDGRvYy1wbGF0Zm9ybRIDd2ViKkMKClgtVFQtTE9HSUQSNTAyMTc4OTMxMzM2MTU4OTAwMDAwMDAwMDAwMDAwMDAwMDAwZmZmZmIyZjNhYjIyNmE2YzA4OgRqc29uQgJ7fUoA'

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
        check_cancelled()
        self.sock = socket.create_connection((host, port), timeout=30)
        self.sock.settimeout(30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        deadline = time.monotonic() + 30
        while b"\r\n\r\n" not in buf:
            check_cancelled()
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket 握手时连接关闭")
            buf += chunk
            if len(buf) > 65536 or time.monotonic() > deadline:
                raise RuntimeError("WebSocket 握手超时或响应头过大")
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
        except Cancelled:
            raise
        except Exception:
            pass
        try:
            self.sock.close()
        except Cancelled:
            raise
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
        check_cancelled()
        self._id += 1
        mid = self._id
        self.ws.send_json({"id": mid, "method": method, "params": params or {}})
        deadline = time.time() + timeout
        while time.time() < deadline:
            check_cancelled()
            try:
                msg = self.ws.recv_msg(timeout=min(1, max(0.1, deadline - time.time())))
            except socket.timeout:
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method}: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError(f"CDP {method} 超时")

    def js(self, expression, timeout=30):
        res = self.call("Runtime.evaluate",
                        {"expression": expression, "returnByValue": True}, timeout=timeout)
        if res.get("exceptionDetails"):
            raise RuntimeError("飞书页面脚本执行失败，请刷新页面并重新预览")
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
        if wt == 0:
            out += _pb_write_varint(v)
        elif wt == 2:
            out += _pb_write_varint(len(v)) + v
        elif wt in (1, 5):
            out += v
        else:
            raise ValueError("不支持的 protobuf wire type")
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
            ledger = json.load(fh)
        if not isinstance(ledger, dict):
            raise ValueError("台账根节点必须是对象")
        return ledger
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as ex:
        raise RuntimeError("飞书台账无法读取，为避免重复登记已停止。请备份并检查台账文件。") from ex


def save_feishu_ledger(store):
    # 写入失败必须传给调用者：台账丢失后继续发送会造成重复登记。
    atomic_json(FEISHU_WEB_LEDGER, store)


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
        except Cancelled:
            raise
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
            interruptible_wait(0.5)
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
            interruptible_wait(0.4)
            try:
                with _no_proxy_opener().open(f"http://127.0.0.1:{self.port}/json",
                                             timeout=4) as r:
                    tabs = json.loads(r.read().decode())
            except Cancelled:
                raise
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
        except Cancelled:
            raise
        except Exception:
            hv = 0
        if not self.page.js("window.__fsHooked") or hv < _WS_HOOK_V:
            self.page.call("Page.reload", {"ignoreCache": False})
            # ⚠ reload 后短时间内 CDP 仍在**旧文档**上下文里求值（会读到旧钩子版本而误判就绪），
            #   所以先等新文档开始创建，之后必须同时满足「钩子版本就绪」+「文档不再 loading」
            interruptible_wait(2.0)
            t0 = time.time()
            while time.time() - t0 < 20:
                interruptible_wait(0.5)
                try:
                    ok = self.page.js(
                        "(function(){try{return (window.__fsHookV||0)>=%d"
                        "&&document.readyState!=='loading';}catch(e){return false}})()"
                        % _WS_HOOK_V)
                except Cancelled:
                    raise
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
            interruptible_wait(2)
            try:
                blob = self.page.js(
                    "JSON.stringify((window.__wsLog||[]).map(f=>f.s||('B'+f.b)))")
                items = json.loads(blob) if isinstance(blob, str) else []
            except Cancelled:
                raise
            except Exception:
                continue
            for it in items:
                try:
                    raw = base64.b64decode(it[1:]) if it.startswith("B") else it.encode()
                except Cancelled:
                    raise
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
                except Cancelled:
                    raise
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
            except Cancelled:
                raise
            except Exception:
                got = []
            items = [x for x in got if isinstance(x, dict) and x.get("id")]
            if (items and (not table_id or any(x.get("tid") == table_id for x in items))) \
                    or not wait or time.time() >= deadline:
                break
            interruptible_wait(2)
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
            # 归属不明时不能把同一文档的其它表字段拿来写入。
            named = [x for x in named if x.get("tid") == table_id]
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
        if not table_id and len(empty_sel) == 1 and len(pool) == 1:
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
            except Cancelled:
                raise
            except Exception:
                pass
            interruptible_wait(0.3)
        return False

    def _latest_server_rev(self, table_id):
        """从最近收到的帧里找该表最新的 APPLY_FINISH 版本 = 服务端当前版本。
        用于「漏收回执导致本地 localRev 落后」时同步（重试前纠正）"""
        try:
            blob = self.page.js(
                "JSON.stringify((window.__wsRecv||[]).map(f=>f.s||('B'+f.b)))")
            items = json.loads(blob) if isinstance(blob, str) else []
        except Cancelled:
            raise
        except Exception:
            return None
        best = None
        for it in (items or [])[-60:]:
            try:
                raw = it.encode() if not it.startswith("B") else base64.b64decode(it[1:])
                txt = raw.decode("utf-8", errors="ignore")
            except Cancelled:
                raise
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
        check_cancelled()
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
        except Cancelled:
            raise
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
        applied_version = None
        while time.time() < deadline:
            interruptible_wait(0.15)          # 回执通常 <0.5s 到，细粒度轮询（原来固定 1s 白等）
            try:
                blob = self.page.js(
                    f"JSON.stringify((window.__wsRecv||[]).filter(f=>(f.n||0)>{n0})"
                    ".map(f=>f.s||('B'+f.b)))")
                items = json.loads(blob) if isinstance(blob, str) else []
            except Cancelled:
                raise
            except Exception:
                continue
            for it in items:
                try:
                    raw = it.encode() if not it.startswith("B") else base64.b64decode(it[1:])
                    txt = raw.decode("utf-8", errors="ignore")
                except Cancelled:
                    raise
                except Exception:
                    continue
                if sig in txt and "ACCEPT_COMMIT" in txt:
                    accepted = True
                if "APPLY_FINISH" not in txt:
                    continue
                m2 = re.search(r'"token"\s*:\s*"' + re.escape(table_id) + r'"[^}]*', txt)
                if not m2:
                    continue
                vs = re.findall(r'"version"\s*:\s*(\d+)', m2.group(0))
                if vs and int(vs[-1]) > rev:
                    applied_version = int(vs[-1])
            if accepted and applied_version is not None:
                self.revs[table_id] = applied_version
                return True
        if accepted:
            raise RuntimeError("服务端已受理，但未收到本表生效回执。结果待核对，请勿重试或手工清除台账。")
        raise RuntimeError("未收到完整操作回执，结果待核对；本次不会自动重发或删除记录。")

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
        except Cancelled:
            raise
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
        except Cancelled:
            raise
        except Exception:
            pass
        want = urllib.parse.urlsplit(t.get("base_url") or "")
        have = urllib.parse.urlsplit(cur)
        if ((have.hostname or "").lower() != (want.hostname or "").lower()
                or _task_table_meta(cur)[:2] != _task_table_meta(t.get("base_url"))[:2]):
            self.revs.pop(tid, None)          # 丢掉旧版本号 → 强制等本表的新心跳
            log(f"  [飞书] 页面不在 {t.get('table_name') or tid}，切换中 …")
            try:
                self.page.js("location.href=" + json.dumps(t["base_url"]))
                interruptible_wait(8)
            except Cancelled:
                raise
            except Exception as ex:
                log(f"  [飞书] 切换页面失败（{ex}）")
        try:
            if not self.revs.get(tid):
                self.wait_params(timeout=wait, need={tid})
        except Cancelled:
            raise
        except Exception as ex:
            log(f"  [飞书] 等待 {tid} 的版本号失败（{ex}）")
        final = str(self.page.js("location.href") or "")
        return (bool(self.revs.get(tid))
                and (urllib.parse.urlsplit(final).hostname or "").lower() == (want.hostname or "").lower()
                and _task_table_meta(final)[:2] == _task_table_meta(t.get("base_url"))[:2])

    def write_task_records(self, task, day, records, dry=False, journal=None):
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
            check_cancelled()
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
                        except Cancelled:
                            raise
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
                        import math
                        fv = float(val)
                        if not math.isfinite(fv):
                            raise ValueError("非有限数字")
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
                raise RuntimeError(f"记录「{name}」存在无效或不可写字段，已阻止整条写入：{'、'.join(missing)}")
            if not date_cells and not other_cells:
                raise RuntimeError(f"记录「{name}」没有可写字段，已阻止空行写入")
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
            if journal:
                journal("pending", name, rec_id)
            try:
                self.send_ops(task["table_id"], ops_frame, app=task.get("app"))
            except BaseException:
                if journal:
                    journal("unknown", name, rec_id)
                raise
            if journal:
                journal("confirmed", name, rec_id)
            log(f"  [飞书] 已写入 {day} {name}")
            out.append((name, rec_id, True))
            interruptible_wait(0.2)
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


def resolve_source(cfg, label, day, fo_box=None, override=None, local_only=False):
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
        if local_only:
            return None
        result = _fo_of(cfg, fo_box).schedule_pressure(ENVS[env]["group"])
        mx, n, _t0, _t1 = result
        raw = getattr(result, "samples", [])
        selected = [p for p in raw if report_timestamp(d0)*1000 <= p[0] <= report_timestamp(d1)*1000]
        if raw: mx = max((v for _, v in selected), default=None)
        log(f"  [取值] {label} 实时按目标日期裁剪，峰值 = {mx}%")
        v = _as_int(mx)
        if v is not None:                     # 顺手记入日累计：同一天再执行就不用再查一次
            try:
                ps = load_pressure_store()
                if selected: peaks.merge_samples(ps, env, selected, peaks.iso(int(time.time()*1000)), 300)
                else: store_daily_max(ps, day.isoformat(), {env: v})
                save_pressure_store(ps)
            except Exception:
                pass
        return v
    v = store_coverage(load_usercnt_store(), d0, d1)[env]["max"]
    if v is not None:
        return _as_int(v)
    if local_only:
        return None
    st = int(report_timestamp(d0))
    info = _fo_of(cfg, fo_box).user_count_peak(ENVS[env]["group"], st * 1000,
                                              (st + 86399) * 1000)
    log(f"  [取值] {label} 当天无累计，实时取峰值 = {info.get('max')}")
    v = _as_int(info.get("max"))
    if v is not None:
        try:
            us = load_usercnt_store()
            if info.get("samples"):
                peaks.merge_samples(us, env, info["samples"], peaks.iso(int(time.time()*1000)), peaks.USER_GAP_SECONDS)
            else: store_daily_max(us, day.isoformat(), {env: v})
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
    if "feishu_tasks" in cfg:
        if not isinstance(tasks, list):
            raise ValueError("飞书任务配置须为列表")
        changed = normalize_source_labels(cfg)
        for task in tasks:
            changed = _ensure_record_ids(task) or changed
        if changed:
            if save_config(cfg):
                log("[飞书] 已规整任务取值来源及稳定记录 ID")
            else:
                log("[警告] 飞书任务规整结果仅本次有效，请检查配置保存状态")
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
        if not t.get("base_url") or "YOUR_" in t.get("base_url", ""):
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
    return "t" + uuid.uuid4().hex


def _ensure_record_ids(task):
    """Give old rows their original index as a persistent ID; preserve existing journal keys."""
    seen = set()
    changed = False
    for index, record in enumerate(task.get("records") or []):
        identity = str(record.get("id") or index)
        if identity in seen:
            raise ValueError("任务中的记录 ID 重复，请核对任务配置")
        seen.add(identity)
        if record.get("id") != identity:
            record["id"] = identity
            changed = True
    return changed


def resolve_record(cfg, rec, day, fo_box=None, override=None, local_only=False):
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
                v = int(dt.datetime.combine(day, dt.time(), tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp() * 1000)
            elif mode == "fixed":
                try:
                    d = dt.datetime.strptime(str(rule.get("value"))[:10], "%Y-%m-%d").date()
                except Exception:
                    log(f"  [飞书] ⚠ 字段「{fname}」的固定日期无效，跳过")
                    continue
                v = int(dt.datetime.combine(d, dt.time(), tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp() * 1000)
            else:
                continue
        elif mode == "source":
            v = resolve_source(cfg, str(rule.get("value")), day, fo_box, override, local_only=local_only)
            if v is None:
                log(f"  [飞书] ⚠ 字段「{fname}」来源「{rule.get('value')}」当前无数据，跳过")
                continue
        else:                                  # option / manual
            v = rule.get("value")
            if v is None or v == "":
                continue
        cells[fname] = {"kind": kind, "value": v}
    return {"name": rec.get("name") or "", "cells": cells}


def _feishu_tasks_readonly(cfg):
    import copy
    snapshot = copy.deepcopy(cfg)
    if "feishu_tasks" in snapshot:
        tasks = snapshot["feishu_tasks"]
        if not isinstance(tasks, list):
            raise ValueError("飞书任务配置须为列表")
    else:
        tasks = migrate_feishu_tasks(snapshot)
        snapshot["feishu_tasks"] = tasks
    for task in tasks:
        if not isinstance(task, dict) or not isinstance(task.get("records", []), list):
            raise ValueError("飞书任务须为对象，records 须为列表")
        if any(not isinstance(record, dict) for record in task.get("records", [])):
            raise ValueError("飞书任务记录须为对象")
        _ensure_record_ids(task)
    normalize_source_labels(snapshot)
    return tasks


def _feishu_target(task):
    url = str(task.get("base_url") or "").strip()
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    app, tid, vid = _task_table_meta(url)
    vid = task.get("view_id") or vid
    if u.scheme != "https" or not host.endswith(".feishu.cn") or u.username or u.password:
        raise ValueError("飞书目标须为 https://租户.feishu.cn/base/... 的完整表格链接")
    if not app or not tid or not vid or "YOUR_" in url:
        raise ValueError("飞书目标链接缺少有效的 base、table 或 view 参数，请重新解析表格")
    return {"url": url, "host": host, "app": app, "table_id": tid, "view_id": vid}


def _feishu_record_key(task, index, target):
    # 记录名称可修改；索引用于兼容旧任务，无名称时也不会混淆多行。
    stable_id = (task.get("records") or [])[index].get("id") or str(index)
    raw = [target["host"], target["app"], target["table_id"], str(task.get("id")), stable_id]
    return hashlib.sha256(json.dumps(raw, ensure_ascii=False).encode()).hexdigest()


def preview_inspection_web(cfg, day, pressures=None, only_ids=None):
    """仅查看本地配置/累计/台账；不启动浏览器、不采集、不写任何文件。"""
    tasks = [t for t in _feishu_tasks_readonly(cfg) if t.get("records") and
             (t.get("enabled") if only_ids is None else t.get("id") in only_ids)]
    if not tasks:
        raise RuntimeError("没有可执行的飞书填报任务，请先添加并启用任务")
    ledger = load_feishu_ledger()
    done, _ids = ledger_read_day(ledger, day.isoformat())
    operations = (ledger.get(day.isoformat()) or {}).get("operations") or {}
    # New confirmations also populate content. Only unmatched names are legacy entries.
    modern_names = {(op.get("task_id"), op.get("record_name")) for op in operations.values()
                    if op.get("state") == "confirmed"}
    rows, warnings, task_ids = [], [], set()
    for task in tasks:
        tid_key = task.get("id")
        if not tid_key or tid_key in task_ids:
            raise ValueError("任务 ID 缺失或重复，请重新保存任务")
        task_ids.add(tid_key)
        target = _feishu_target(task)
        for index, rec in enumerate(task["records"]):
            check_cancelled()
            planned = resolve_record(cfg, rec, day, override=pressures, local_only=True)
            fields = planned["cells"]
            missing = [fname for fname, rule in (rec.get("values") or {}).items()
                       if (rule or {}).get("mode", "skip") != "skip" and fname not in fields]
            if not fields:
                missing.append("无可填报字段")
            key = _feishu_record_key(task, index, target)
            old = operations.get(key) or {}
            status = "待填报"
            if key in operations and old.get("state") not in ("confirmed", "deleted"):
                status = "待核对"
                warnings.append("%s / %s 上次操作结果待核对，已阻止重复执行" %
                                (task.get("name"), planned["name"]))
            elif old.get("state") == "confirmed" or (
                    not old and planned["name"] in done.get(tid_key, ())
                    and (tid_key, planned["name"]) not in modern_names):
                status = "今日已登记"
            if missing:
                warnings.append("%s / %s 缺少：%s；请先采集或修正配置，再重新预览" %
                                (task.get("name"), planned["name"], "、".join(missing)))
            rows.append({"task_id": tid_key, "task_name": task.get("name") or tid_key,
                         "record_name": planned["name"], "target": target["url"],
                         "table_id": target["table_id"], "view_id": target["view_id"],
                         "fields": fields, "status": status, "missing": missing,
                         "ledger_version": [old.get(k) for k in ("state", "record_id", "updated")],
                         "record_key": key, "index": index})
    return {"date": day.isoformat(), "rows": rows, "warnings": warnings}


def push_inspection_web(cfg, day, pressures=None, dry=False, only_ids=None, expected_preview=None):
    """提交已确认的本地预览；逐行先记台账，回执不明确时停止并阻止重放。"""
    if dry:
        preview = preview_inspection_web(cfg, day, pressures, only_ids)
        for row in preview["rows"]:
            log("[飞书预览] %s / %s → %s；%s；字段=%s" %
                (row["task_name"], row["record_name"], row["target"], row["status"], row["fields"]))
        for warning in preview["warnings"]:
            log("[飞书预览] " + warning)
        return 0
    if not expected_preview:
        raise RuntimeError("请先预览飞书目标与全部字段，明确确认后再执行填报")
    with FileLock("feishu-write"):
        preview = preview_inspection_web(cfg, day, pressures, only_ids)
        if expected_preview.get("date") != day.isoformat():
            raise RuntimeError("填报日期已变化，请重新预览并确认")
        expected = {r["record_key"]: r for r in expected_preview.get("rows", [])}
        if set(expected) != {r["record_key"] for r in preview["rows"]}:
            raise RuntimeError("填报任务已变化，请重新预览并确认")
        for row in preview["rows"]:
            old = expected[row["record_key"]]
            if any(old.get(k) != row.get(k) for k in ("target", "view_id", "fields", "record_name")):
                raise RuntimeError("填报内容已变化，请重新预览并确认")
            if row["status"] == "待核对":
                raise RuntimeError("上次填报结果待核对，请核对台账中的原目标和 recordId；禁止自动重试")
            if row["missing"]:
                raise RuntimeError("预览中有缺失数据或无效字段，请先修正再填报")
        if all(row["status"] == "今日已登记" for row in preview["rows"]):
            return 0
        if any(expected[row["record_key"]].get(k) != row[k]
               for row in preview["rows"] for k in ("status", "ledger_version")):
            raise RuntimeError("填报台账已变化，请重新预览并确认")
        ledger = load_feishu_ledger()
        date_key = day.isoformat()
        done, ids = ledger_read_day(ledger, date_key)
        day_record = ledger.setdefault(date_key, {})
        if "content" not in day_record and "ids" not in day_record:
            ledger_write_day(ledger, date_key, done, ids)
            day_record = ledger[date_key]
        operations = day_record.setdefault("operations", {})
        tasks = {t["id"]: t for t in _feishu_tasks_readonly(cfg)}
        fe = None
        total = 0
        try:
            for row in preview["rows"]:
                check_cancelled()
                if row["status"] == "今日已登记":
                    log("[飞书] %s / %s 今日已登记，跳过" % (row["task_name"], row["record_name"]))
                    continue
                task = tasks[row["task_id"]]
                target = _feishu_target(task)
                t = dict(task, app=target["app"], table_id=target["table_id"], view_id=target["view_id"])
                if fe is None:
                    fe = FeishuWeb(cfg.get("feishu_web") or {})
                    fe.ensure_browser(target["url"])
                    fe.connect(target["url"])
                    error = fe.page_error()
                    if error:
                        raise RuntimeError(error)
                    fe.wait_params()
                if not fe.goto_table(t):
                    raise RuntimeError(fe.page_error() or "飞书页面未就绪，尚未发送本条记录")
                def journal(state, name, record_id):
                    operations[row["record_key"]] = {
                        "task_id": row["task_id"], "record_name": name, "record_id": record_id,
                        "target": target, "state": state, "fields": row["fields"],
                        "updated": dt.datetime.now(dt.timezone.utc).isoformat()}
                    if state == "confirmed":
                        done.setdefault(row["task_id"], set()).add(name)
                        ids.setdefault(row["task_id"], []).append(record_id)
                        ledger_write_day(ledger, date_key, done, ids)
                    save_feishu_ledger(ledger)
                result = fe.write_task_records(t, day, [{"name": row["record_name"],
                                                         "cells": row["fields"]}], journal=journal)
                if len(result) != 1 or result[0][2] is not True:
                    raise RuntimeError("本条未拿到完整成功回执，请核对台账")
                total += 1
        finally:
            if fe and fe.page:
                fe.page.close()
        return total


def preview_undo_inspection_web(day, only_ids=None):
    ledger = load_feishu_ledger()
    rec = ledger.get(day.isoformat()) or {}
    rows = []
    for key, op in (rec.get("operations") or {}).items():
        if op.get("state") == "deleted" or (only_ids is not None and op.get("task_id") not in only_ids):
            continue
        rows.append(dict(op, record_key=key))
    if not rows:
        raise RuntimeError("没有带原始目标的可撤销台账；旧台账须在飞书里核对后手工处理")
    return {"date": day.isoformat(), "rows": rows}


def validate_undo_rows(rows):
    for row in rows:
        target = row.get("target")
        if (row.get("state") != "confirmed" or not row.get("task_id") or
                "record_name" not in row or not str(row.get("record_id") or "").strip() or
                not isinstance(target, dict) or
                not all(target.get(k) for k in ("url", "app", "table_id", "view_id"))):
            raise RuntimeError("存在待核对或缺少原始目标、记录 ID 的记录，整批撤销已阻止")
        try:
            original = _feishu_target({"base_url": target["url"], "view_id": target["view_id"]})
        except ValueError as ex:
            raise RuntimeError("请核对原始目标，整批撤销已阻止") from ex
        if any(target[k] != original[k] for k in ("app", "table_id")):
            raise RuntimeError("原始表格与台账不一致，请核对后再撤销")


def undo_inspection_web(cfg, day, dry=False, only_ids=None, expected_preview=None):
    """仅按台账原目标撤销；任务后来换表不会将旧 recordId 发送到新表。"""
    preview = preview_undo_inspection_web(day, only_ids)
    if dry:
        for row in preview["rows"]:
            log("[撤销预览] %s → %s；recordId=%s；状态=%s" %
                (row.get("record_name"), (row.get("target") or {}).get("url"),
                 row.get("record_id"), row.get("state")))
        return 0
    if expected_preview != preview:
        raise RuntimeError("请先预览撤销目标和 recordId，明确确认后再执行")
    with FileLock("feishu-write"):
        if preview_undo_inspection_web(day, only_ids) != preview:
            raise RuntimeError("台账已变化，请重新预览并确认")
        # Validate the complete selection before opening a browser or deleting any row.
        validate_undo_rows(preview["rows"])
        ledger = load_feishu_ledger()
        date_key = day.isoformat()
        done, ids = ledger_read_day(ledger, date_key)
        operations = ledger[date_key]["operations"]
        fe = None
        removed = 0
        uncertain = 0
        try:
            for row in preview["rows"]:
                check_cancelled()
                target = row["target"]
                task = dict(base_url=target["url"], app=target["app"], table_id=target["table_id"],
                            view_id=target["view_id"])
                if fe is None:
                    fe = FeishuWeb(cfg.get("feishu_web") or {})
                    fe.ensure_browser(target["url"])
                    fe.connect(target["url"])
                    fe.wait_params()
                if not fe.goto_table(task):
                    raise RuntimeError(fe.page_error() or "原始目标未就绪，尚未撤销")
                operations[row["record_key"]]["state"] = "deleting"
                save_feishu_ledger(ledger)
                uncertain = 1
                count = fe.del_records(target["table_id"], [row["record_id"]],
                                       view_id=target["view_id"], app=target["app"])
                if count != 1:
                    raise RuntimeError("未收到单条删除回执")
                operations[row["record_key"]]["state"] = "deleted"
                done.get(row["task_id"], set()).discard(row["record_name"])
                ids[row["task_id"]] = [i for i in ids.get(row["task_id"], []) if i != row["record_id"]]
                ledger_write_day(ledger, date_key, done, ids)
                save_feishu_ledger(ledger)
                removed += 1
                uncertain = 0
        except Exception as ex:
            msg = (f"撤销中止，已确认删除 {removed} 条，待核对 {uncertain} 条，"
                   f"未尝试 {len(preview['rows']) - removed - uncertain} 条。{redact(ex)}")
            if isinstance(ex, TaskCancelled):
                raise TaskCancelled(msg) from ex
            raise RuntimeError(msg) from ex
        finally:
            if fe and fe.page:
                fe.page.close()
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
    operations = (ledger.get(key) or {}).get("operations")
    ledger[key] = {"content": {e: sorted(v) for e, v in content.items() if v},
                   "ids": {e: list(v) for e, v in ids.items() if v}}
    if operations is not None:
        ledger[key]["operations"] = operations


def clear_ledger_day(day):
    """作废某天的台账记录（表格里的行已被手工删除时用，之后可重新登记）"""
    led = load_feishu_ledger()
    if any(op.get("state") != "deleted" for op in
           ((led.get(day.isoformat()) or {}).get("operations") or {}).values()):
        raise RuntimeError("台账含已确认或待核对的写入，禁止清除后重放。请先核对原目标与 recordId。")
    led.pop(day.isoformat(), None)
    save_feishu_ledger(led)
    return day.isoformat()


if _TK_OK:
    class TaskEditor(ModalWindow):
        """添加/编辑一个飞书填报任务：解析表格 → 添加一行 → 就地逐字段配取值 → 保存"""

        def __init__(self, master, task=None):
            self._destroyed = False
            super().__init__(master, "飞书填报任务", 1020, 720, (700, 480))
            self.result = None
            from fineops_runtime import TaskController
            self._parse_controller = TaskController()
            self._parse_poll_id = None
            self._close_after_parse = False
            self._destroyed = False
            self.protocol("WM_DELETE_WINDOW", self._request_close)
            src = task or {}
            self.schema = src.get("schema") or {"fields": {}, "options": {}}
            if not isinstance(self.schema.get("fields"), dict):
                self.schema = {"fields": {}, "options": {}}
            self.records = [{"id": str(r.get("id") or i), "name": r.get("name") or "",
                             "values": copy.deepcopy(r.get("values") or {})}
                            for i, r in enumerate(src.get("records") or [])]
            self.cur = 0
            self.base_url = src.get("base_url", "")
            self.table_name = src.get("table_name") or ""
            self._orig_id = src.get("id") or ""
            self._rows = {}            # fname -> {"kind", "widgets", "vars"}

            self.bind("<Escape>", lambda _: self._request_close())
            self.grid_columnconfigure(0, weight=1)
            self.grid_rowconfigure(1, weight=1)
            header = ctk.CTkFrame(self, fg_color="transparent")
            header.grid(row=0, column=0, sticky="ew", padx=22, pady=(20, 12))
            label(header, "飞书填报任务", 22, bold=True).pack(anchor="w")
            label(header, "解析目标表格，再为每条记录配置字段取值。保存任务后仍需预览确认填报。", 12, SUB).pack(anchor="w", pady=(4, 0))
            content = ctk.CTkScrollableFrame(self, fg_color=BG, corner_radius=0)
            content.grid(row=1, column=0, sticky="nsew", padx=22)
            content.grid_columnconfigure(0, weight=1)
            self.f_canvas = content._parent_canvas
            self.summary = Button(content, "", self._toggle_target, height=38)
            self.summary.grid(row=0, column=0, sticky="ew", pady=(0, 10))
            frame, top = card(content)
            self.target_panel = frame
            frame.grid(row=1, column=0, sticky="ew", pady=(0, 12))
            top.grid_columnconfigure(1, weight=1)
            label(top, "任务名称", 12, SUB).grid(row=0, column=0, sticky="w", padx=(0, 12), pady=5)
            self.e_name = Entry(top, width=300)
            self.e_name.grid(row=0, column=1, sticky="ew", pady=5)
            self.e_name.insert(0, src.get("name") or "新任务")
            self.v_on = tk.BooleanVar(self, value=bool(src.get("enabled", True)))
            CheckBox(top, text="启用任务", variable=self.v_on).grid(row=0, column=2, padx=(16, 0))
            label(top, "表格链接", 12, SUB).grid(row=1, column=0, sticky="w", padx=(0, 12), pady=5)
            self.e_url = Entry(top)
            self.e_url.grid(row=1, column=1, sticky="ew", pady=5)
            self.e_url.insert(0, self.base_url)
            self.parse_button = Button(top, "解析表格", self.parse_table, width=108)
            self.parse_button.grid(row=1, column=2, padx=(16, 0))
            self.lbl = label(top, "填好链接后点击“解析表格”；已有字段缓存时可直接编辑。", 12, SUB, wraplength=740, justify="left")
            self.lbl.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
            top.bind("<Configure>", lambda e: self.lbl.configure(wraplength=max(200, e.width-12)), add="+")
            body = ctk.CTkFrame(content, fg_color="transparent")
            body.grid(row=2, column=0, sticky="nsew")
            body.grid_columnconfigure(1, weight=1)
            body.grid_rowconfigure(0, weight=1)
            left, lf = card(body, "填报记录", "一行对应一条记录")
            left.grid(row=0, column=0, sticky="new", padx=(0, 12))
            lf.grid_rowconfigure(0, weight=1)
            self.lb = tk.Listbox(lf, width=17, height=5, exportselection=False,
                                 bg=CARD, fg=TEXT, font=(FONT, 11), relief="flat", borderwidth=0,
                                 highlightthickness=0, selectbackground=SOFT, selectforeground=PRIMARY)
            self.lb.grid(row=0, column=0, sticky="nsew")
            self.lb.bind("<<ListboxSelect>>", lambda e: self.on_pick())
            bf = ctk.CTkFrame(lf, fg_color="transparent")
            bf.grid(row=1, column=0, sticky="ew", pady=(10, 0))
            for i, (txt, cmd) in enumerate((("添加行", self.add_record), ("复制", self.copy_record),
                                           ("改名", self.rename_record), ("删除", self.del_record))):
                Button(bf, txt, cmd, width=76, height=32, kind="quiet").grid(row=i//2, column=i%2, padx=2, pady=2)
            self._deleted = []
            self.undo_button = Button(bf, "撤销删行", self.undo_delete, height=32, state="disabled")
            self.undo_button.grid(row=2, column=0, columnspan=2, sticky="ew", pady=3)
            right, rf = card(body, "字段取值")
            right.grid(row=0, column=1, sticky="nsew")
            rf.grid_rowconfigure(1, weight=1)
            self.row_lbl = label(rf, "先解析目标表格", 12, SUB)
            self.row_lbl.grid(row=0, column=0, sticky="w", pady=(0, 8))
            self.f_inner = ctk.CTkFrame(rf, fg_color=CARD, corner_radius=0)
            self.f_inner.grid(row=1, column=0, sticky="nsew")
            self.f_inner.grid_columnconfigure(0, weight=1)
            self.bind("<FocusIn>", self._reveal_focus, add="+")
            bbar = ctk.CTkFrame(self, fg_color="transparent")
            bbar.grid(row=2, column=0, sticky="ew", padx=22, pady=18)
            self.save_button = Button(bbar, "保存任务", self.save, kind="primary", width=116)
            self.save_button.pack(side="right")
            self.close_button = Button(bbar, "取消", self._request_close, width=92)
            self.close_button.pack(side="right", padx=10)
            self.cancel_parse_button = Button(bbar, "取消解析", self._cancel_parse, kind="quiet", state="disabled")
            self.cancel_parse_button.pack(side="left")

            self.refresh_records()
            dup = miss = []
            cached_tid = (self.schema or {}).get("table_id") or ""
            now_tid = _task_table_meta(self.base_url or "")[1] if self.base_url else ""
            if self.schema.get("fields") and cached_tid and now_tid and cached_tid != now_tid:
                # 缓存是另一张表的字段（换过链接）→ 不能拿来配，要求重新解析
                self.schema = {"fields": {}, "options": {}}
                self.lbl.configure(text="⚠ 缓存里的字段属于另一张表（链接换过了），请点「解析表格」重新解析")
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
                    self.lbl.configure(
                        text="⚠ 缓存里的字段有重名（%s…），可能混进了同一文档里其它表的字段，"
                             "请点「解析表格」刷新一次" % "、".join(dup[:3]))
                else:
                    self.lbl.configure(
                        text="✅ 已用缓存的 %d 个字段，可直接配置%s；字段有变动时点「解析表格」刷新"
                             % (len(self.schema["fields"]),
                                ("（⚠ 缓存里没有：%s）" % "、".join(miss)) if miss else ""))
            self._toggle_target(bool(self.schema.get("fields") and not (dup or miss)))
            self._initial = self._draft()

        def _reveal_focus(self, event):
            canvas = self.f_canvas
            if not str(event.widget).startswith(str(canvas) + "."):
                return
            y = event.widget.winfo_rooty() - canvas.winfo_rooty()
            if y < 0 or y + event.widget.winfo_height() > canvas.winfo_height():
                canvas.yview_moveto((canvas.canvasy(0) + y - 40) / max(1, canvas.bbox("all")[3]))

        def _toggle_target(self, collapse=None):
            count = len(self.schema.get("fields", {}))
            if collapse is None:
                collapse = bool(self.target_panel.winfo_manager()) and count > 0
            if self._parse_controller.busy:
                collapse = False
            name = self.e_name.get().strip() or "未命名任务"
            if collapse:
                self.target_panel.grid_remove()
                text = f"{name[:16]} · {self.table_name[:12] or '目标表'} · {count} 个字段　展开编辑 ▾"
            else:
                self.target_panel.grid()
                text = "任务与目标　收起 ▴" if count else "任务与目标 · 请先解析表格"
            self.summary.configure(text=text, state="normal" if count else "disabled")

        def _draft(self):
            # Compare effective rules, so merely visiting an unconfigured row is not an edit.
            records = copy.deepcopy(self.records)
            if self._rows and 0 <= self.cur < len(records):
                records[self.cur]["values"] = self._current_values()
            for record in records:
                for key, field in self.schema.get("fields", {}).items():
                    kind = field_kind(field.get("type"))
                    if kind not in ("readonly", "unsupported"):
                        record["values"].setdefault(key, {"kind": kind, "mode": "today" if kind == "date" else "skip"})
            return self.e_name.get(), self.e_url.get(), self.v_on.get(), self.schema, records

        # ---------- 解析 ----------
        def _set_parsing(self, busy):
            state = "disabled" if busy else "normal"
            self.parse_button.configure(state=state)
            self.save_button.configure(state=state)
            self.e_url.configure(state=state)
            self.cancel_parse_button.configure(state="normal" if busy else "disabled")

        def _cancel_parse(self):
            if self._parse_controller.busy:
                self._parse_controller.cancel()
                self.cancel_parse_button.configure(state="disabled")
                self.lbl.configure(text="正在取消解析，请等待当前请求结束 …")

        def _request_close(self):
            if self._parse_controller.busy:
                if not self._close_after_parse and messagebox.askyesno(
                        "取消解析", "表格解析仍在进行。取消解析并放弃未保存的修改？", parent=self):
                    self._close_after_parse = True
                    self.close_button.configure(state="disabled")
                    self._cancel_parse()
                return
            if self._draft() != self._initial and not messagebox.askyesno(
                    "放弃修改？", "任务草稿尚未保存，关闭后将丢失本次修改。", parent=self,
                    confirm_text="放弃修改", cancel_text="继续编辑", danger=True):
                return
            self.destroy()

        def destroy(self):
            if self._destroyed:
                return
            if self._parse_controller.busy:
                self._request_close()
                return
            self._destroyed = True
            if self._parse_poll_id is not None:
                self.after_cancel(self._parse_poll_id)
                self._parse_poll_id = None
            super().destroy()

        def _poll_parse(self):
            self._parse_poll_id = None
            if self._destroyed:
                return
            controller = self._parse_controller
            terminal = False
            while True:
                try:
                    kind, _name, value = controller.events.get_nowait()
                except queue.Empty:
                    break
                if kind == "progress":
                    if not controller.cancel_event.is_set():
                        self.lbl.configure(text=value)
                    continue
                terminal = True
                controller.finish()
                self._set_parsing(False)
                if kind == "done":
                    schema, url, tid = value
                    if not self._close_after_parse:
                        self.on_parsed(schema, url, tid)
                elif kind == "cancelled":
                    self.lbl.configure(text="解析已取消，可修改链接后重试")
                elif kind == "error":
                    self.lbl.configure(text="解析失败：" + value[0])
                    log("[飞书] 解析表格失败：" + value[0])
            if terminal and self._close_after_parse:
                self.destroy()
                return
            if controller.busy:
                self._parse_poll_id = self.after(75, self._poll_parse)

        def parse_table(self):
            if self._parse_controller.busy or self._destroyed:
                return False
            url = self.e_url.get().strip()
            try:
                target = _feishu_target({"base_url": url})
                cfg = copy.deepcopy(load_config())
            except Exception as ex:
                messagebox.showinfo("飞书", str(ex), parent=self)
                return False
            self.lbl.configure(text="正在打开浏览器并解析表格 …")
            controller = self._parse_controller
            events = controller.events

            def go():
                last = ""
                for attempt in range(1, 4):        # 未成功自动重试，最多 3 次
                    check_cancelled()
                    fe = FeishuWeb(cfg.get("feishu_web") or {})
                    try:
                        fe.ensure_browser(url)
                        fe.connect(url)
                        err = fe.page_error()      # 链接打不开/无权限 → 重试无意义，直接报错
                        if err:
                            raise ValueError(err)
                        fe.wait_params(timeout=30)
                        tid, vid = target["table_id"], target["view_id"]
                        t = {"base_url": url, "table_id": tid, "view_id": vid, "table_name": ""}
                        if not fe.goto_table(t, wait=30):
                            raise RuntimeError("没等到该表的版本号（页面还在加载/未登录）")
                        err = fe.page_error()
                        if err:
                            raise ValueError(err)
                        schema = fe.discover_schema(timeout=40, table_id=tid)
                        if not (schema.get("fields") or {}):
                            raise RuntimeError("没解析到字段（页面可能未加载完）")
                        check_cancelled()
                        close_feishu_browser(fe)   # 成功 → 关掉解析用的浏览器窗口
                        return schema, url, tid
                    except Cancelled:
                        raise
                    except ValueError:
                        raise
                    except Exception as ex:
                        last = str(ex)
                        log("[飞书] 第 %d 次解析未成功：%s" % (attempt, last))
                        if attempt < 3:
                            events.put(("progress", "解析表格", "第 %d 次解析未成功，自动重试 …" % attempt))
                            interruptible_wait(2)
                    finally:
                        if fe.page:
                            try:
                                fe.page.close()
                            except Exception:
                                pass
                raise RuntimeError("解析表格已重试 3 次：" + last)
            if not controller.start("解析表格", go):
                return False
            self._set_parsing(True)
            self._parse_poll_id = self.after(75, self._poll_parse)
            return True

        def on_parsed(self, schema, url, tid):
            self._collect_current()
            self._deleted.clear()
            self.undo_button.state(["disabled"])
            self.schema = schema
            self.base_url = url
            if not self.e_url.get().strip():
                self.e_url.delete(0, "end")
                self.e_url.insert(0, url)
            fl = schema.get("fields") or {}
            self.table_name = tid
            self.lbl.configure(text="✅ 已解析 %d 个字段（解析浏览器已关闭）。左侧「添加行」= 新增一条记录，右侧逐字段配取值。"
                            % len(fl))
            if not self.records:
                self.records = [{"id": "r" + uuid.uuid4().hex, "name": "记录1", "values": {}}]
            self._build_field_rows()
            self.refresh_records()
            self._load_current()

            self._toggle_target(True)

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
                self.lb.see(self.cur)
            self.row_lbl.configure(text=self._row_title())

        def on_pick(self):
            sel = self.lb.curselection()
            if sel and int(sel[0]) != self.cur:
                self._collect_current()
                self.cur = int(sel[0])
                self._load_current()

        def add_record(self):
            self._collect_current()
            n = len(self.records) + 1
            rec = {"id": "r" + uuid.uuid4().hex, "name": "记录%d" % n, "values": {}}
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
            r["id"] = "r" + uuid.uuid4().hex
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
                messagebox.showinfo("飞书", "至少保留一条记录", parent=self)
                return
            self._deleted.append((self.cur, self.records.pop(self.cur)))
            self.undo_button.configure(state="normal")
            self.cur = max(0, self.cur - 1)
            self.refresh_records(); self._load_current()

        def undo_delete(self):
            if not self._deleted:
                return
            self._collect_current()
            self.cur, record = self._deleted.pop()
            self.records.insert(self.cur, record)
            self.refresh_records(); self._load_current()
            if not self._deleted:
                self.undo_button.configure(state="disabled")

        # ---------- 字段行（就地编辑；每个字段两行：①取值方式 ②值输入） ----------
        def _build_field_rows(self):
            for w in self.f_inner.winfo_children():
                w.destroy()
            self._rows = {}
            fl = self.schema.get("fields") or {}
            for row, (fname, f) in enumerate(fl.items()):
                kind = field_kind(f.get("type"))
                if kind != "unsupported" and f.get("readonly"):
                    kind = "readonly"
                e = {"kind": kind, "widgets": {}, "vars": {}}
                field = ctk.CTkFrame(self.f_inner, fg_color="#F8FAFB", corner_radius=10)
                field.grid(row=row, column=0, sticky="ew", pady=(0, 10), padx=(0, 6))
                field.grid_columnconfigure(0, weight=1)
                field_title = label(field, fname, 14, bold=True, wraplength=320, justify="left")
                field_title.grid(row=0, column=0, sticky="w", padx=14, pady=(12, 0))
                field.bind("<Configure>", lambda event, title=field_title: title.configure(wraplength=max(100, event.width-130)), add="+")
                label(field, field_type_name(f.get("type")), 11, SUB).grid(row=0, column=1, padx=14, pady=(12, 0))
                box = ctk.CTkFrame(field, fg_color="transparent")
                box.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(8, 6))
                vbox = ctk.CTkFrame(field, fg_color="transparent")
                vbox.grid(row=2, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 12))
                vbox.grid_columnconfigure(0, weight=1)
                e["box"] = box
                if kind in ("readonly", "unsupported"):
                    label(box, "无编辑权限，将留空" if kind == "readonly" else field_skip_reason(f.get("type")), 12, SUB, wraplength=350).pack(anchor="w")
                elif kind == "date":
                    vm = tk.StringVar(self, value="today"); e["vars"]["mode"] = vm
                    vv = tk.StringVar(self, value=dt.date.today().isoformat()); e["vars"]["val"] = vv
                    for text, value in (("今天", "today"), ("固定日期", "fixed"), ("不填", "skip")):
                        RadioButton(box, text=text, value=value, variable=vm, width=82).pack(side="left", padx=(0, 4))
                    ent = Entry(vbox, textvariable=vv)
                    ent.grid(row=0, column=0, sticky="ew")
                    label(vbox, "YYYY-MM-DD", 11, SUB).grid(row=1, column=0, sticky="w", pady=(3, 0))
                    e["widgets"]["entry"] = ent
                    def sync_date(mv=vm, en=ent):
                        en.configure(state="normal" if mv.get() == "fixed" else "disabled")
                    vm.trace_add("write", lambda *_, fn=sync_date: fn())
                    e["sync"] = sync_date; sync_date()
                elif kind == "option":
                    opts = [o.get("name") for o in (f.get("options") or [])]
                    vv = tk.StringVar(self, value=""); e["vars"]["val"] = vv
                    cb = ComboBox(vbox, textvariable=vv, values=["(不填)"] + opts, state="readonly")
                    cb.grid(row=0, column=0, sticky="ew")
                    if not opts:
                        label(box, "未解析到选项，请刷新表格字段", 12, SUB).pack(anchor="w")
                elif kind == "multi":
                    opts = [o.get("name") for o in (f.get("options") or [])]
                    lst = tk.Listbox(vbox, selectmode="extended", height=min(4, max(1, len(opts))),
                                     exportselection=False, font=(FONT, 11), bg=CARD, fg=TEXT,
                                     relief="flat", borderwidth=0, highlightthickness=0,
                                     selectbackground=SOFT, selectforeground=PRIMARY)
                    for option in opts: lst.insert("end", option)
                    lst.grid(row=0, column=0, sticky="ew")
                    e["widgets"]["val"] = lst
                    label(box, "按 Ctrl 多选；不选表示不填", 12, SUB).pack(anchor="w")
                elif kind in ("text", "number"):
                    vm = tk.StringVar(self, value="manual"); e["vars"]["mode"] = vm
                    vv = tk.StringVar(self, value=""); e["vars"]["val"] = vv
                    vs = tk.StringVar(self, value=TASK_SOURCE_LABELS[0]); e["vars"]["src"] = vs
                    for text, value in (("固定值", "manual"), ("指标", "source"), ("不填", "skip")):
                        RadioButton(box, text=text, value=value, variable=vm, width=80).pack(side="left", padx=(0, 4))
                    ent = Entry(vbox, textvariable=vv)
                    ent.grid(row=0, column=0, sticky="ew", pady=(0, 6))
                    cb = ComboBox(vbox, textvariable=vs, values=TASK_SOURCE_LABELS, state="readonly")
                    cb.grid(row=1, column=0, sticky="ew")
                    e["widgets"].update(entry=ent, cb=cb)
                    def sync_value(mv=vm, en=ent, bx=cb):
                        en.configure(state="normal" if mv.get() == "manual" else "disabled")
                        bx.configure(state="readonly" if mv.get() == "source" else "disabled")
                    vm.trace_add("write", lambda *_, fn=sync_value: fn())
                    e["sync"] = sync_value; sync_value()
                self._rows[fname] = e
            if not fl:
                label(self.f_inner, "解析表格后，这里将按字段展示取值方式。", 13, SUB, wraplength=330).grid(row=0, column=0, sticky="w", pady=16)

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
            if not self._rows:
                return
            self.records[self.cur]["values"] = self._current_values()

        def _current_values(self):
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
            return values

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
                        value = rule.get("value")
                        e["vars"]["val"].set("" if value is None else str(value))
                sy = e.get("sync")
                if sy:                             # 按取值方式灰化/启用值控件
                    sy()
            self.row_lbl.configure(text=self._row_title())

        # ---------- 保存 ----------
        def save(self):
            if self._parse_controller.busy:
                self.lbl.configure(text="请等待解析完成，或先取消解析后再保存")
                return
            self._collect_current()
            name = self.e_name.get().strip() or "未命名任务"
            url = self.e_url.get().strip()
            if not url:
                messagebox.showinfo("飞书", "请填表格链接", parent=self)
                return
            if not self.schema.get("fields"):
                if not messagebox.askyesno("飞书", "还没解析表格（字段未识别），仍要保存吗？", parent=self):
                    return
            app, tid, vid = _task_table_meta(url)
            if not tid:
                messagebox.showinfo("飞书", "链接里没有 table= 参数，请用表格页的完整链接", parent=self)
                return
            records = [r for r in self.records
                       if any((c or {}).get("mode") != "skip"
                              for c in (r.get("values") or {}).values())]
            if not records:
                messagebox.showinfo("飞书", "至少给一行配置一个要写入的字段（当前每行都是「不填」）", parent=self)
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
                                + "\n\n可点「解析表格」刷新选项后再配。仍要保存吗？", parent=self):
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
                    "fields": {n: {"id": f.get("id"), "type": f.get("type"), "readonly": bool(f.get("readonly")),
                                   "options": [{"name": o.get("name"), "id": o.get("id")}
                                               for o in (f.get("options") or [])]}
                               for n, f in (self.schema.get("fields") or {}).items()},
                    "options": dict(self.schema.get("options") or {}),
                    "table_id": self.schema.get("table_id") or tid,
                }
            self.destroy()
    class SimplePrompt(ModalWindow):
        """记录名称编辑，与其它应用弹窗共用样式和模态生命周期。"""
        def __init__(self, master, title, initial=""):
            super().__init__(master, title, 500, 290, (380, 250))
            self.result = None
            label(self, title, 20, bold=True).pack(anchor="w", padx=24, pady=(24, 6))
            label(self, "用于区分预览中的不同记录。", 12, SUB).pack(anchor="w", padx=24, pady=(0, 16))
            self.e = Entry(self)
            self.e.pack(fill="x", padx=24)
            self.e.insert(0, initial)
            footer = ctk.CTkFrame(self, fg_color="transparent")
            footer.pack(side="bottom", fill="x", padx=24, pady=22)
            Button(footer, "保存名称", self.ok, kind="primary").pack(side="right")
            Button(footer, "取消", self.destroy, width=90).pack(side="right", padx=10)
            self.bind("<Return>", lambda _: self.ok())
            self.after_idle(self.e.focus_set)

        def ok(self):
            self.result = self.e.get().strip()
            self.destroy()

    class RuleEditor(ModalWindow):
        """配置单个字段的取值规则"""

        def __init__(self, master, fname, field, kind, rule=None):
            super().__init__(master, f"字段取值 · {fname}", 740, 520, (540, 380))
            label(self, "字段取值规则", 22, bold=True).pack(anchor="w", padx=24, pady=(22, 12))
            footer = ctk.CTkFrame(self, fg_color="transparent")
            footer.pack(side="bottom", fill="x", padx=24, pady=20)
            Button(footer, "保存规则", self.ok, kind="primary").pack(side="right")
            Button(footer, "取消", self.destroy, width=90).pack(side="right", padx=10)
            body = ctk.CTkScrollableFrame(self, fg_color=CARD, corner_radius=12)
            body.pack(fill="both", expand=True, padx=24)
            body.grid_columnconfigure(1, weight=1)
            self.result = None
            self.kind = kind
            rule = rule or {}
            pad = dict(padx=8, pady=5)
            label(body, text=f"字段「{fname}」（{field_type_name(field.get('type'))}）").grid(
                row=0, column=0, columnspan=3, sticky="w", **pad)
            self.v_mode = tk.StringVar(value=rule.get("mode") or "skip")
            self.e_val = None
            self.cb = None
            self.lb = None

            if kind == "date":
                RadioButton(body, text="取今天", value="today", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                RadioButton(body, text="固定日期", value="fixed", variable=self.v_mode).grid(
                    row=2, column=0, sticky="w", **pad)
                RadioButton(body, text="不填", value="skip", variable=self.v_mode).grid(
                    row=3, column=0, sticky="w", **pad)
                self.e_val = Entry(body, width=180)
                self.e_val.grid(row=2, column=1, sticky="w", **pad)
                self.e_val.insert(0, str(rule.get("value") or dt.date.today().isoformat()))
                label(body, text="（YYYY-MM-DD，按当天 00:00 写入）").grid(
                    row=2, column=2, sticky="w", **pad)
            elif kind == "option":
                opts = [o.get("name") for o in (field.get("options") or [])]
                RadioButton(body, text="选择选项", value="manual", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                RadioButton(body, text="不填", value="skip", variable=self.v_mode).grid(
                    row=2, column=0, sticky="w", **pad)
                self.cb = ComboBox(body, values=opts, width=280, state="readonly")
                self.cb.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
                self.cb.set(rule.get("value") if rule.get("value") in opts
                            else (opts[0] if opts else ""))
                if not opts:
                    label(body, text="⚠ 该字段没解析到选项（可在表格里给字段加几个选项后重新解析）").grid(
                        row=3, column=0, columnspan=3, sticky="w", **pad)
            elif kind == "multi":
                opts = [o.get("name") for o in (field.get("options") or [])]
                RadioButton(body, text="选择多个", value="manual", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                RadioButton(body, text="不填", value="skip", variable=self.v_mode).grid(
                    row=2, column=0, sticky="w", **pad)
                self.lb = tk.Listbox(body, selectmode="extended", height=5, width=30, bg=CARD, fg=TEXT, font=(FONT, 11), relief="flat", highlightthickness=0, selectbackground=SOFT, selectforeground=PRIMARY)
                for o in opts:
                    self.lb.insert("end", o)
                self.lb.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
                for i, o in enumerate(opts):
                    if o in (rule.get("value") or []):
                        self.lb.selection_set(i)
            else:                                   # text / number
                RadioButton(body, text="自定义值", value="manual", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                RadioButton(body, text="取自 FineOps 指标", value="source",
                                variable=self.v_mode).grid(row=2, column=0, sticky="w", **pad)
                RadioButton(body, text="不填", value="skip", variable=self.v_mode).grid(
                    row=3, column=0, sticky="w", **pad)
                self.e_val = Entry(body, width=280)
                self.e_val.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
                self.cb = ComboBox(body, values=TASK_SOURCE_LABELS, width=280, state="readonly")
                self.cb.grid(row=2, column=1, columnspan=2, sticky="w", **pad)
                self.cb.set(str(rule.get("value")) if rule.get("mode") == "source"
                            else TASK_SOURCE_LABELS[0])
                if rule.get("mode") != "source":
                    value = rule.get("value")
                    self.e_val.insert(0, "" if value is None else str(value))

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
                        messagebox.showinfo("飞书", "日期格式应为 YYYY-MM-DD", parent=self)
                        return
                    self.result = {"mode": "fixed", "kind": "date", "value": v[:10]}
            elif k == "option":
                v = (self.cb.get() or "").strip()
                if not v:
                    messagebox.showinfo("飞书", "请选择选项", parent=self)
                    return
                self.result = {"mode": "manual", "kind": "option", "value": v}
            elif k == "multi":
                vals = [self.lb.get(i) for i in self.lb.curselection()]
                if not vals:
                    messagebox.showinfo("飞书", "请至少选一个选项", parent=self)
                    return
                self.result = {"mode": "manual", "kind": "multi", "value": vals}
            else:
                if m == "source":
                    self.result = {"mode": "source", "kind": k, "value": self.cb.get()}
                else:
                    v = (self.e_val.get() or "").strip()
                    if not v:
                        messagebox.showinfo("飞书", "请填值", parent=self)
                        return
                    if k == "number":
                        try:
                            float(v)
                        except Exception:
                            messagebox.showinfo("飞书", "数字字段请填数字", parent=self)
                            return
                    self.result = {"mode": "manual", "kind": k, "value": v}
            self.destroy()


# ============================== 图形界面 ==============================
def gui_main(demo=False):
    from fineops_gui import launch
    launch(sys.modules[__name__], demo=demo)


# ============================== 入口 ==============================
def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:]
    if "--version" in argv:
        print("FineOps " + VERSION)
        return
    if not argv or "--gui" in argv or "--demo" in argv:
        if load_workbook is None:
            raise RuntimeError("缺少 openpyxl")
        gui_main(demo="--demo" in argv)
        return
    if "--schedule-daemon" in argv:
        _run_schedule_daemon()
        return
    if "--scheduled" in argv:
        do_scheduled_run()
        return
    if "--autostart" in argv:
        do_autostart_run()
        return
    with FileLock("task"):
        cli_main(argv)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("任务被中断")
        sys.exit(130)
    except SystemExit:
        raise
    except Exception as ex:
        log("[发生异常] " + traceback.format_exc())
        if getattr(sys, "frozen", False) and not any(a in sys.argv for a in ("--autostart", "--scheduled", "--no-gui")):
            try:
                messagebox.showerror("FineOps 启动/运行失败", redact(ex) + "\n日志：" + LOG_FILE)
            except Exception:
                pass
        sys.exit(1)
