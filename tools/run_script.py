# -*- coding: utf-8 -*-
"""通用：子进程跑一个脚本，把 stdout/stderr 的 UTF-8 结果落盘"""
import io
import os
import subprocess
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
PY = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
script = sys.argv[1]
out = sys.argv[2]
env = dict(os.environ)
env["PYTHONIOENCODING"] = "utf-8"
env["PYTHONUTF8"] = "1"
env["FINEOPS_NO_TASKSCHED"] = "1"
try:
    r = subprocess.run([PY, os.path.join(WS, "tools", script)],
                       capture_output=True, timeout=600, env=env, cwd=WS)
    txt = (((r.stdout or b"") + b"\n--STDERR--\n" + (r.stderr or b""))
           .decode("utf-8", errors="replace"))
    txt += f"\nrc={r.returncode}"
except Exception as e:
    txt = f"启动失败 {type(e).__name__}: {e}"
io.open(os.path.join(WS, "tools", out), "w", encoding="utf-8").write(txt)
print("written")
