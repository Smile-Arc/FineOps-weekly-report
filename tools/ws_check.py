# -*- coding: utf-8 -*-
import io
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\ws_check.txt"
L = []
for mod in ("websocket", "websockets", "playwright", "selenium"):
    try:
        m = __import__(mod)
        L.append(f"{mod}: 可用 {getattr(m, '__version__', '')}")
    except ImportError as ex:
        L.append(f"{mod}: 无 ({ex})")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
