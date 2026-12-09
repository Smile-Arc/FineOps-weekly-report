# -*- coding: utf-8 -*-
"""运行 weekly_load_report.py 并把输出写到 UTF-8 文件（绕过 PowerShell 重定向编码问题）"""
import io, sys, contextlib, runpy, traceback

SCRIPT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\weekly_load_report.py"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\run.txt"
ARGS = sys.argv[1:]

sys.argv = [SCRIPT] + ARGS
buf = io.StringIO()
rc = 0
try:
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        runpy.run_path(SCRIPT, run_name="__main__")
except SystemExit as e:
    rc = e.code or 0
except Exception:
    buf.write("\nFATAL:\n" + traceback.format_exc())
    rc = 1
io.open(OUT, "w", encoding="utf-8").write(buf.getvalue())
print("rc=", rc, "len=", len(buf.getvalue()))
