# -*- coding: utf-8 -*-
import io, os, subprocess
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\compile.txt"
r = subprocess.run([r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe",
                    "-m", "py_compile",
                    r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\weekly_load_report.py"],
                   capture_output=True, text=True)
io.open(OUT, "w", encoding="utf-8").write(
    f"rc={r.returncode}\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}")
print("ok")
