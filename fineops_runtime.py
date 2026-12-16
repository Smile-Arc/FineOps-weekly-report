"""Small shared runtime: cancellation, durable state, locks and secret handling."""
from __future__ import annotations

import contextlib
import ctypes
import json
import os
import queue
from pathlib import Path
import re
import tempfile
import threading
import time

VERSION = "2.1.0"
_local = threading.local()


class TaskCancelled(Exception):
    """A cooperative task cancellation, never a successful empty result."""


Cancelled = TaskCancelled


def check_cancelled():
    event = getattr(_local, "cancel", None)
    if event is not None and event.is_set():
        raise TaskCancelled("任务已取消")


def interruptible_wait(seconds):
    check_cancelled()
    event = getattr(_local, "cancel", None)
    if event is not None:
        if event.wait(max(0, seconds)):
            raise TaskCancelled("任务已取消")
    else:
        time.sleep(max(0, seconds))


@contextlib.contextmanager
def cancellation(event):
    old = getattr(_local, "cancel", None)
    _local.cancel = event
    try:
        check_cancelled()
        yield
    finally:
        _local.cancel = old


def data_dir():
    path = os.environ.get("FINEOPS_DATA_DIR") or str(
        Path(os.environ.get("LOCALAPPDATA", Path.home())) / "FineOpsWeeklyReport")
    Path(path).mkdir(parents=True, exist_ok=True)
    return str(Path(path).resolve())


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class FileLock:
    """Nonblocking OS lock. A crash releases the lock; a stale file is harmless."""
    def __init__(self, name="task"):
        self.path = Path(data_dir()) / (name + ".lock")
        self.stream = None

    def __enter__(self):
        self.stream = open(self.path, "a+b")
        self.stream.seek(0)
        self.stream.write(b"0")
        self.stream.flush()
        self.stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.stream.close()
            self.stream = None
            raise RuntimeError("另一个 FineOps 进程正在执行任务，请完成后重试") from exc
        return self

    def __exit__(self, *_):
        if self.stream:
            self.stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_UN)
            self.stream.close()


_secrets = set()


def register_secret(value):
    if value and len(str(value)) >= 3:
        _secrets.add(str(value))


def redact(message):
    text = str(message)
    for value in sorted(_secrets, key=len, reverse=True):
        text = text.replace(value, "[已脱敏]")
    text = re.sub(r"(?i)(Bearer\s+)[^\s\"',;]+", r"\1[已脱敏]", text)
    text = re.sub(r'''(?ix)(["']?(?:password|passwd|accessToken|refreshToken|token|cookie|authorization|username|account|member_id)["']?\s*[:=]\s*)(?:"[^"\n]*"|'[^'\n]*'|[^\s,;}\n]+)''', r"\1[已脱敏]", text)
    text = re.sub(r"(?i)(/base/)[A-Za-z0-9_-]+", r"\1[已脱敏]", text)
    text = re.sub(r"(?i)([?&](?:token|key|secret|auth|code)=)[^&\s]+", r"\1[已脱敏]", text)
    return text


def protect_secret(value):
    """DPAPI, current Windows user. No portable plaintext credential file."""
    if not value:
        return ""
    if os.name != "nt":
        raise RuntimeError("当前系统不支持 Windows 加密保存，请使用环境变量")
    import base64
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_ubyte))]
    raw = value.encode("utf-8")
    buf = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    target = Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise OSError("Windows 凭据加密失败")
    try:
        return base64.b64encode(ctypes.string_at(target.data, target.size)).decode("ascii")
    finally:
        ctypes.windll.kernel32.LocalFree(target.data)


def unprotect_secret(value):
    if not value:
        return ""
    import base64
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_ubyte))]
    raw = base64.b64decode(value, validate=True)
    buf = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    target = Blob()
    if os.name != "nt" or not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise RuntimeError("无法解密密码，请在本机重新输入，或使用 FINOPS_PASSWORD")
    try:
        return ctypes.string_at(target.data, target.size).decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(target.data)


def validate_config(cfg, credentials=True):
    from urllib.parse import urlsplit
    url = urlsplit(str(cfg.get("host") or ""))
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("FineOps 地址须为 http(s)://主机[:端口]，不能含账号、查询参数或片段")
    try:
        port = url.port
    except ValueError as exc:
        raise ValueError("FineOps 地址中的端口无效，应为 1–65535") from exc
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("FineOps 地址中的端口无效，应为 1–65535")
    if credentials and (not cfg.get("username") or not cfg.get("password") or str(cfg.get("password", "")).startswith("CHANGE_ME")):
        raise ValueError("请填写 FineOps 账号和密码，或设置 FINOPS_USERNAME / FINOPS_PASSWORD")
    for key in ("conc_limit_bi", "conc_limit_fr"):
        raw = cfg.get(key, 0)
        if isinstance(raw, bool) or not re.fullmatch(r"\d+", str(raw)) or not 1 <= int(raw) <= 10000000:
            raise ValueError("并发承载上限须为大于 0 的整数")
    if not re.fullmatch(r"[1-9]\d*(?:s|m|h)", str(cfg.get("cpu_window", "5m"))):
        raise ValueError("CPU 窗口须为正整数加 s/m/h，例如 5m")
    if not 0 < float(cfg.get("gc_percentile", .99)) <= 1:
        raise ValueError("GC 分位数须大于 0 且不超过 1")
    for key in ("morning_start", "morning_end"):
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", str(cfg.get(key, ""))):
            raise ValueError("自动采集时间须为 HH:MM，例如 07:00")
    if cfg["morning_start"] > cfg["morning_end"]:
        raise ValueError("自动采集开始时间不能晚于结束时间")
    if "peak_schedule" in cfg:
        from fineops_schedule import settings
        settings(cfg)
    if not 0 <= int(cfg.get("boot_delay_min", 0)) <= 1440 or not 0 <= int(cfg.get("atrust_wait", 0)) <= 300:
        raise ValueError("延迟须为 0–1440 分钟，aTrust 等待须为 0–300 秒")
    if not 1 <= float(cfg.get("request_timeout", 30)) <= 60:
        raise ValueError("请求超时须为 1–60 秒")
    attempts = cfg.get("request_attempts", 3)
    if not re.fullmatch(r"[1-3]", str(attempts)):
        raise ValueError("请求尝试次数须为 1–3")
    return cfg


class TaskController:
    """One task per window; results cross a queue, never a Tk callback."""
    def __init__(self):
        self.events = queue.Queue()
        self.cancel_event = threading.Event()
        self.busy = False
        self.thread = None
        self._state_lock = threading.Lock()

    def start(self, name, fn):
        with self._state_lock:
            if self.busy:
                return False
            self.busy = True
            self.cancel_event.clear()
        def work():
            try:
                with cancellation(self.cancel_event), FileLock("task"):
                    value = fn()
                self.events.put(("done", name, value))
            except TaskCancelled:
                self.events.put(("cancelled", name, None))
            except Exception as exc:
                import traceback
                self.events.put(("error", name, (redact(exc), redact(traceback.format_exc()))))
        self.thread = threading.Thread(target=work, name="FineOps-" + name, daemon=False)
        self.thread.start()
        return True

    def finish(self):
        self.busy = False

    def cancel(self):
        self.cancel_event.set()
