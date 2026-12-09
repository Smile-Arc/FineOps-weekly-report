# -*- coding: utf-8 -*-
import io, os
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\browser.txt"
L = []
for name, p in [
    ("Edge(x86)", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    ("Edge(x64)", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ("Chrome(x86)", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ("Chrome(x64)", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    ("360速览", r"C:\Users\Smile_Arc\AppData\Roaming\360se6\Application\360se.exe"),
]:
    if os.path.isfile(p):
        L.append(f"{name}: {p}")
try:
    import subprocess
    r = subprocess.run(["tasklist", "/FO", "CSV"], capture_output=True, timeout=30)
    txt = r.stdout.decode("gbk", errors="replace").lower()
    procs = sorted({ln.split('","')[0].strip('"') for ln in txt.splitlines()
                    if any(b in ln for b in ("msedge", "chrome", "360se", "qqbrowser", "sogou"))})
    L.append("运行中: " + (", ".join(procs) if procs else "无浏览器进程"))
except Exception as ex:
    L.append(f"tasklist 失败: {ex}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
