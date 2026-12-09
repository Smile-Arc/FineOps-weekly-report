# -*- coding: utf-8 -*-
import io, os, glob, subprocess, shutil, sys

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\env2.txt"
DEFAULT = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
WHEELS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\wheels"
L = []


def run(args, title, timeout=300):
    L.append("=" * 80)
    L.append(title)
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
        for line in ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-25:]:
            L.append("    " + line)
    except Exception as e:
        L.append(f"    异常 {type(e).__name__}: {e}")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))


# 1) 托管 3.13 里有没有 tkinter 相关文件
L.append("=== 托管 Python 3.13 目录下的 tkinter 相关文件 ===")
for root in (r"C:\Users\Smile_Arc\.workbuddy\binaries\python\versions\3.13.12",):
    for pat in ("**/_tkinter*", "**/tkinter/**", "**/tcl*", "**/tk*.dll"):
        hits = glob.glob(os.path.join(root, pat), recursive=True)[:8]
        L.append(f"  {pat}: {hits if hits else '无'}")

L.append("")
L.append("=== C:\\Python314 对应文件 ===")
for pat in ("_tkinter*", "tkinter", "tcl*", "tk86t.dll", "tcl86t.dll"):
    hits = glob.glob(os.path.join(r"C:\Python314", pat))[:8]
    L.append(f"  {pat}: {[os.path.basename(h) for h in hits] if hits else '无'}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))

# 2) 下载全部依赖 wheel 到本地目录
os.makedirs(WHEELS, exist_ok=True)
run([DEFAULT, "-m", "pip", "download",
     "pyinstaller", "requests", "openpyxl", "-d", WHEELS], "B) 下载 wheel 到本地目录")
print("ok")
