# -*- coding: utf-8 -*-
"""删除已废弃的「应用 API 登记方式」代码（FeishuClient / push_feishu_inspection / parse_base_url 等）"""
import io
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
SRC = os.path.join(WS, "weekly_load_report.py")
t = io.open(SRC, encoding="utf-8").read()
orig = len(t)

# 要删除的整段：从 FEISHU_TABLE_NAMES 定义前直到 网页会话模式 小节标题
idx = t.find("FEISHU_TABLE_NAMES")
assert idx > 0, idx
start = t.rfind("\n", 0, idx) + 1
end = t.find("# ============================== 飞书网页会话模式（M1）")
assert start > 0 and end > start, (start, end)
seg = t[start:end]
assert "class FeishuClient" in seg and "def push_feishu_inspection" in seg, seg[:300]

keep = ('FEISHU_CONTENT_PRESSURE = "调度压力峰值(%)"\n')
# FEISHU_CONTENT_PRESSURE / FEISHU_DEFAULT_ITEMS 仍在用 → 重新补回
new_seg = (
    'FEISHU_CONTENT_PRESSURE = "调度压力峰值(%)"\n'
    'FEISHU_DEFAULT_ITEMS = {\n'
    '    "BI": [("数据更新任务", "无失败任务"), ("定时调度任务", "无失败调度")],\n'
    '    "FR": [("定时调度任务", "无失败调度")],\n'
    '}\n\n\n'
)
t = t[:start] + new_seg + t[end:]

io.open(SRC, "w", encoding="utf-8").write(t)
print(f"ok: {orig} → {len(t)}（删除 {len(seg)} 字符）")
import py_compile
try:
    py_compile.compile(SRC, doraise=True)
    print("compile OK")
except Exception as ex:
    print("compile FAIL:", ex)
