# -*- coding: utf-8 -*-
import io, os, subprocess, glob

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
WHEELS = os.path.join(WS, "wheels")
BUILD_PY = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\build314\Scripts\python.exe"
OUT = os.path.join(WS, "tools", "build314.txt")
L = []


def run(args, title, timeout=900):
    L.append("=" * 84)
    L.append(title)
    L.append("  $ " + " ".join(args))
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        txt = (r.stdout or "") + (r.stderr or "")
        for line in txt.strip().splitlines()[-18:]:
            L.append("    " + line)
        L.append(f"    rc={r.returncode}")
    except Exception as e:
        L.append(f"    异常 {type(e).__name__}: {e}")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))


L.append("=== 本地 wheels ===")
for f in sorted(glob.glob(os.path.join(WHEELS, "*.whl"))):
    L.append("  " + os.path.basename(f))
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))

run([BUILD_PY, "-m", "pip", "install", "--no-index", "--find-links", WHEELS,
     "pyinstaller", "openpyxl"], "A) 离线安装 pyinstaller + openpyxl 到 build314")
run([BUILD_PY, "-c",
     "import tkinter,openpyxl,PyInstaller,sys;print('OK', sys.version.split()[0],"
     "'tk',tkinter.TkVersion,'pyi',PyInstaller.__version__,'openpyxl',openpyxl.__version__)"],
    "B) 验证 build314")
print("ok")
