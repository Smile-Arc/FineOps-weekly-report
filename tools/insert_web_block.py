# -*- coding: utf-8 -*-
"""把 _feishu_web_block.py 插入 weekly_load_report.py（替换模板占位），并补 import"""
import io, os, re, shutil

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
MAIN = os.path.join(WS, "weekly_load_report.py")
BLOCK = os.path.join(WS, "tools", "_feishu_web_block.py")
TPL = os.path.join(WS, "tools", "tpl_const.txt")

src = io.open(BLOCK, encoding="utf-8").read()
tpl = io.open(TPL, encoding="utf-8").read()
# 取 tpl_const.txt 里的字符串拼接体（去掉 "TEMPLATE_FRAME_B64 = (" 与结尾 ")"）
inner = tpl.split("(", 1)[1].rsplit(")", 1)[0].strip("\n ")
src = src.replace('    "__TPL__"\n', inner + "\n")

main = io.open(MAIN, encoding="utf-8").read()
if "飞书网页会话模式（M1）" in main:
    print("已存在，跳过")
    raise SystemExit

marker = "# ============================== 图形界面 =============================="
assert marker in main, "找不到插入点"
shutil.copyfile(MAIN, MAIN + ".bak_before_web")
main = main.replace(marker, src + "\n\n" + marker, 1)

# 补 import
need = ["import random", "import socket", "import struct", "import uuid"]
lines = main.split("\n")
add = [n for n in need if f"\n{n}\n" not in "\n" + main + "\n"]
for n in add:
    # 插到 import shutil 之前（保持字母序近似）
    idx = next(i for i, l in enumerate(lines) if l.startswith("import shutil"))
    lines.insert(idx, n)
main = "\n".join(lines)
io.open(MAIN, "w", encoding="utf-8").write(main)
print("插入完成，新增 import:", add)
print("主文件行数:", main.count("\n") + 1)
