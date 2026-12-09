# -*- coding: utf-8 -*-
import io, subprocess, sys
r = subprocess.run([r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe",
                    r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\write_probe2.py"],
                   capture_output=True, timeout=180)
io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\probe2_err.txt", "wb").write(
    (r.stdout or b"") + b"\n--STDERR--\n" + (r.stderr or b""))
print("rc", r.returncode)
