# -*- coding: utf-8 -*-
"""回归：①只收集当前表的字段 ②选项跨表兜底 ③数字保留小数 ④缓存重名提示"""
import io
import json
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "fix5_test.txt")
L = []
TID = "tblyFqy2NWQJJKKv"
OTHER = "tbls21bfNoXJz2gy"

# 真实结构（取自 owner_probe 实测）
items = [
    {"id": "fldjOgQHT2", "name": "业务系统", "type": 3, "options": [], "tid": TID},
    {"id": "fld6UJlLEF", "name": "工作日期", "type": 5, "options": [], "tid": TID},
    {"id": "fldDHehw2y", "name": "工作事项分类", "type": 3,
     "options": [{"name": "日常巡检", "id": "optBS88fs6"}], "tid": TID},
    {"id": "fldiCjNqvI", "name": "运维填报工时", "type": 2, "options": [], "tid": TID},
    {"id": "fldGE8P7Dp", "name": "工作内容", "type": 1, "options": [], "tid": TID},
    {"id": "fldRHVKXKy", "name": "运维工程师", "type": 1003, "options": [], "tid": TID},
    {"id": "fldYhV7q5b", "name": "填报时间", "type": 1001, "options": [], "tid": TID},
    {"id": "fldVB5PSvF", "name": "无权限访问字段", "type": 403, "options": [], "tid": TID},
    {"id": "fldK1hT8oH", "name": "系统负责人", "type": 19, "options": [], "tid": TID},
    {"id": "fldxRxM701", "name": "无权限访问字段", "type": 403, "options": [], "tid": TID},
    # —— 同一 base 其它表（页面内存里会一起被扫到）——
    {"id": "fldLTCI3MZ", "name": "", "type": 3, "tid": OTHER,
     "options": [{"name": "制造-零件流系统PLS/PTS", "id": "optkTwGgRQ"},
                 {"name": "数据-奕派帆软BI", "id": "optz2r0YSo"}]},
    {"id": "fldQAYjVDr", "name": "", "type": 11, "options": [], "tid": OTHER},
    {"id": "fldCUSTOMER", "name": "客户名称", "type": 1, "options": [], "tid": OTHER},
    {"id": "fldPROJECT", "name": "项目名称", "type": 1, "options": [], "tid": OTHER},
    {"id": "fldTOTAL", "name": "总费用", "type": 1, "options": [], "tid": OTHER},
]

L.append("=== ① 不过滤（修复前的行为）===")
a = m.FeishuWeb._schema_from_items(items)
L.append("  字段数 = %d，含他表字段: %s" % (
    len(a["fields"]),
    [n for n in ("客户名称", "项目名称", "总费用") if n in a["fields"]]))

L.append("\n=== ② 按当前表过滤（修复后）===")
b = m.FeishuWeb._schema_from_items(items, table_id=TID)
L.append("  字段数 = %d" % len(b["fields"]))
for nm, f in b["fields"].items():
    L.append("   %-16s kind=%-11s opts=%d" % (
        nm, m.field_kind(f["type"]), len(f.get("options") or [])))
L.append("  ★ 混入的他表字段: %s（应为空）" % (
    [n for n in ("客户名称", "项目名称", "总费用") if n in b["fields"]] or "无"))
L.append("  ★ '业务系统' 选项数 = %d（应从跨表孤儿池兜底拿到 2 个）"
         % len(b["fields"]["业务系统"]["options"]))
L.append("  ★ options 表只含本表字段用到的: %s" % sorted(b["options"].keys()))

L.append("\n=== ③ 数字字段保留小数（0.5 不能变 0）===")


def num_cell(val):
    """与 write_task_records 中 number 分支一致的转换"""
    fv = float(val)
    return int(fv) if fv == int(fv) else fv


for v in ("0.5", "1", "62.0", "0.25", "3"):
    L.append("   %-6s → %r" % (v, num_cell(v)))
L.append("  （修复前 _as_int 会把 0.5 变成 %r）" % m._as_int(0.5))

L.append("\n=== ④ 缓存重名提示（TaskEditor）===")
try:
    import tkinter as tk
    root = tk.Tk()
    root.geometry("200x60+10+10")
    good = m.TaskEditor(root, {
        "id": "t1", "name": "好缓存", "base_url":
        "https://dongfengyipai.feishu.cn/base/OHNibmyCha2SuPspBFHcU54mnWg"
        "?table=tblyFqy2NWQJJKKv&view=vewKfUFqwm",
        "table_name": "tblyFqy2NWQJJKKv",
        "schema": {"fields": {"工作日期": {"id": "f1", "type": 5, "options": []}},
                   "options": {}},
        "records": [{"name": "记录1", "values": {}}],
    })
    L.append("  正常缓存提示: %s" % good.lbl.cget("text"))
    bad = m.TaskEditor(root, {
        "id": "t2", "name": "坏缓存", "base_url":
        "https://dongfengyipai.feishu.cn/base/OHNibmyCha2SuPspBFHcU54mnWg"
        "?table=tblyFqy2NWQJJKKv&view=vewKfUFqwm",
        "table_name": "tblyFqy2NWQJJKKv",
        "schema": {"fields": {"处理人": {"id": "f1", "type": 3, "options": []},
                              "处理人(2)": {"id": "f2", "type": 3, "options": []}},
                   "options": {}},
        "records": [{"name": "记录1", "values": {}}],
    })
    L.append("  重名缓存提示: %s" % bad.lbl.cget("text"))
    root.destroy()
except Exception:
    import traceback
    L.append("  ❌ 异常:\n" + traceback.format_exc())

L.append("\nALL DONE ✅")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
import os as _os
_os._exit(0)
