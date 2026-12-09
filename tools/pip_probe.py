# -*- coding: utf-8 -*-
import io, os, subprocess, sys

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\pip_probe.txt"
PY_DEFAULT = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
PY_BUILD = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\build314\Scripts\python.exe"
L = []


def run(args, title, timeout=180):
    L.append("=" * 80)
    L.append(title)
    L.append("  $ " + " ".join(args))
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        for line in out.strip().splitlines()[:40]:
            L.append("    " + line)
        L.append(f"    rc={r.returncode}")
    except Exception as e:
        L.append(f"    异常 {type(e).__name__}: {e}")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))


run([PY_DEFAULT, "-m", "pip", "config", "list"], "A) default venv pip config")
run([PY_DEFAULT, "-m", "pip", "list"], "B) default venv 已装包")
run([PY_DEFAULT, "-m", "pip", "download", "pyinstaller", "--no-deps", "-d",
     os.path.join(os.environ.get("TEMP", "."), "pyi_dl")], "C) default venv 能否下载 pyinstaller")
run([PY_BUILD, "-m", "pip", "list"], "D) build314 已装包")
run([PY_BUILD, "-m", "pip", "config", "list"], "E) build314 pip config")
print("ok")
