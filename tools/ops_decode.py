# -*- coding: utf-8 -*-
"""解压 USER_CHANGES 的 operations（gzip/base64）看 OT 操作结构"""
import base64, gzip, io, json, re

SRC = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\user_changes.txt"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\ops_decoded.txt"

L = []
txt = io.open(SRC, encoding="utf-8").read()
ops = re.findall(r'"operations":"([A-Za-z0-9+/=]+)"', txt)
revs = re.findall(r'"localRev":(\d+),', txt)
tokens = re.findall(r'"token":"(tbl\w+)"', txt)
L.append(f"共 {len(ops)} 个 operations")
for i, op in enumerate(ops):
    try:
        raw = gzip.decompress(base64.b64decode(op))
    except Exception as ex:
        L.append(f"\n--- ops#{i} 解压失败: {ex}")
        continue
    rev = revs[i] if i < len(revs) else "?"
    tok = tokens[i] if i < len(tokens) else "?"
    s = raw.decode("utf-8", errors="replace")
    L.append(f"\n=== ops#{i}  表={tok} localRev={rev}  解压后 {len(raw)}B ===")
    # 尽量美化 JSON
    try:
        L.append(json.dumps(json.loads(s), ensure_ascii=False, indent=1)[:6000])
    except Exception:
        L.append(s[:4000])

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
