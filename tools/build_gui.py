# -*- coding: utf-8 -*-
import io, os, subprocess

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
BUILD_PY = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\build314\Scripts\python.exe"
B = os.path.join(WS, "build_exe")
OUT = os.path.join(WS, "tools", "build_gui.txt")
os.makedirs(B, exist_ok=True)
L = []

args = [BUILD_PY, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "FineOps周报填报",
        "--distpath", os.path.join(B, "dist"), "--workpath", os.path.join(B, "work"),
        "--specpath", B, os.path.join(WS, "weekly_load_report.py")]
L.append("$ " + " ".join(args))
try:
    r = subprocess.run(args, capture_output=True, text=True, timeout=900)
    txt = (r.stdout or "") + (r.stderr or "")
    for line in txt.strip().splitlines()[-14:]:
        L.append("    " + line)
    L.append(f"rc={r.returncode}")
except Exception as e:
    L.append(f"异常 {type(e).__name__}: {e}")

dist = os.path.join(B, "dist")
if os.path.isdir(dist):
    for f in os.listdir(dist):
        L.append(f"产物: {f}  {os.path.getsize(os.path.join(dist, f))} 字节")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
