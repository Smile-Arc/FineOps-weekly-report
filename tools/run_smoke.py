# -*- coding: utf-8 -*-
import io, subprocess, sys
r = subprocess.run([r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe",
                    r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\cdp_smoke.py"],
                   capture_output=True, timeout=120)
io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\smoke_err.txt", "wb").write(
    r.stdout + b"\n---STDERR---\n" + r.stderr)
print("rc", r.returncode)
