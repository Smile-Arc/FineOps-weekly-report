# -*- coding: utf-8 -*-
import io, os, subprocess, sys
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\py_check.txt"
CANDS = [
    ("managed venv 3.13", r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe"),
    ("managed base 3.13.12", r"C:\Users\Smile_Arc\.workbuddy\binaries\python\versions\3.13.12\python.exe"),
    ("system 3.14", r"C:\Python314\python.exe"),
]
CODE = ("import sys;"
        "print(sys.version.split()[0]);"
        "import tkinter;print('tkinter OK', tkinter.TkVersion);"
        "import requests,openpyxl;print('requests',requests.__version__,'openpyxl',openpyxl.__version__)")
L = []
for name, exe in CANDS:
    L.append(f"=== {name} :: {exe}")
    if not os.path.exists(exe):
        L.append("    文件不存在"); continue
    try:
        r = subprocess.run([exe, "-c", CODE], capture_output=True, text=True, timeout=60,
                           encoding="utf-8", errors="replace")
        L.append("    " + (r.stdout or "").replace("\n", "\n    ").rstrip())
        if r.returncode != 0:
            L.append("    rc=" + str(r.returncode))
            L.append("    ERR: " + (r.stderr or "")[-400:].replace("\n", " | "))
    except Exception as e:
        L.append(f"    异常 {type(e).__name__}: {e}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
