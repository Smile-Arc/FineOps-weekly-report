# -*- coding: utf-8 -*-
import io, os, datetime
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\desktop.txt"
D = r"C:\Users\Smile_Arc\Desktop"
L = [f"=== {D} 顶层 ==="]
for name in sorted(os.listdir(D)):
    f = os.path.join(D, name)
    try:
        st = os.stat(f)
        kind = "DIR " if os.path.isdir(f) else "FILE"
        L.append(f"  {kind} {name:<60} {st.st_size:>9}  {datetime.datetime.fromtimestamp(st.st_mtime):%m-%d %H:%M}")
    except Exception as e:
        L.append(f"  ?    {name}  ({e})")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
