# -*- coding: utf-8 -*-
"""回归：①取值来源容错 ②schema 合并（重名/空名/孤儿选项补齐）③任务字段缓存"""
import io
import json
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "fix3_test.txt")
L = []

L.append("=== ① 取值来源容错 ===")
for s in ("BI · 调度压力峰值", "BI·调度压力", "bi · 调度压力", "FR·调度压力",
          "BI · 并发用户峰值", "FR并发用户", "乱七八糟"):
    p = m._match_source(s)
    L.append("  %-18r → %s" % (s, p[0] if p else "（不匹配，会报错并提示可选项）"))

L.append("\n=== ② schema 合并（模拟外部表真实数据）===")
items = [
    {"id": "fldYhV7q5b", "name": "填报时间", "type": 1001, "options": []},
    {"id": "fldVB5PSvF", "name": "无权限访问字段", "type": 403, "options": []},
    {"id": "fldxRxM701", "name": "无权限访问字段", "type": 403, "options": []},
    {"id": "fldjOgQHT2", "name": "业务系统", "type": 3, "options": []},
    {"id": "fldLTCI3MZ", "name": "", "type": 3, "options": [
        {"name": "制造-零件流系统PLS/PTS", "id": "optkTwGgRQ"},
        {"name": "营销-eπAPP", "id": "optoP88066"}]},
    {"id": "fld6UJlLEF", "name": "工作日期", "type": 5, "options": []},
    {"id": "fldGE8P7Dp", "name": "工作内容", "type": 1, "options": []},
    {"id": "fldDHehw2y", "name": "工作事项分类", "type": 3,
     "options": [{"name": "日常巡检", "id": "optAAA111"}]},
]
sch = m.FeishuWeb._schema_from_items(items)
for nm, f in sch["fields"].items():
    L.append("  %-16s id=%-12s type=%-5s kind=%-11s opts=%d%s" % (
        nm, f["id"], f["type"], m.field_kind(f["type"]),
        len(f.get("options") or []),
        (" 首项=" + f["options"][0]["name"]) if f.get("options") else ""))
L.append("  字段总数 = %d（应为 8：含两个同名加后缀）" % len(sch["fields"]))
L.append("  '业务系统' 选项数 = %d（应为 2，从无名孤儿对象补齐）"
         % len(sch["fields"]["业务系统"]["options"]))
L.append("  '无权限访问字段(2)' 是否存在 = %s（重名加后缀，不丢字段）"
         % ("无权限访问字段(2)" in sch["fields"]))
L.append("  选项表大小 = %d" % len(sch["options"]))
L.append("  field_kind(403) = %s → 提示: %s" % (m.field_kind(403), m.field_skip_reason(403)))
L.append("  field_kind(1001) = %s → 提示: %s" % (m.field_kind(1001), m.field_skip_reason(1001)))

L.append("\n=== ③ 任务字段缓存（TaskEditor）===")
try:
    import tkinter as tk
    from tkinter import ttk  # noqa: F401
    root = tk.Tk()
    root.geometry("200x60+10+10")

    def _nombx(*a, **k):
        raise RuntimeError("意外弹窗: %r" % (a,))
    m.messagebox.showinfo = _nombx
    m.messagebox.askyesno = _nombx

    task = {
        "id": "t1", "name": "带缓存的任务", "enabled": True,
        "base_url": ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
                     "?table=tblbt94FOkP4EXAC&view=vew0iTB998"),
        "table_name": "帆软BI", "view_id": "vew0iTB998",
        "schema": {"fields": {
            "巡检日期": {"id": "fldD", "type": 5, "options": []},
            "巡检内容": {"id": "fldC", "type": 3,
                         "options": [{"name": "定时调度任务", "id": "optB"}]},
            "巡检结果": {"id": "fldR", "type": 1, "options": []},
        }, "options": {"定时调度任务": "optB"}},
        "records": [{"name": "记录1", "values": {
            "巡检日期": {"mode": "today", "kind": "date"},
            "巡检内容": {"mode": "manual", "kind": "option", "value": "定时调度任务"},
            "巡检结果": {"mode": "source", "kind": "text", "value": "BI·调度压力"},
        }}],
    }
    dlg = m.TaskEditor(root, task)
    L.append("  打开即建字段行: %s（无需重新解析）" % sorted(dlg._rows.keys()))
    L.append("  提示文字: %s" % dlg.lbl.cget("text"))
    L.append("  单选回显: %r" % dlg._rows["巡检内容"]["vars"]["val"].get())
    L.append("  文本字段取值方式: %r 值=%r" % (
        dlg._rows["巡检结果"]["vars"]["mode"].get(),
        dlg._rows["巡检结果"]["vars"]["src"].get()))
    dlg.e_name.delete(0, "end"); dlg.e_name.insert(0, "带缓存的任务")
    dlg.save()
    r = dlg.result or {}
    L.append("  保存后带 schema 缓存: %s（字段 %d 个）" % (
        bool(r.get("schema")), len((r.get("schema") or {}).get("fields") or {})))
    root.destroy()
except Exception:
    import traceback
    L.append("  ❌ 异常:\n" + traceback.format_exc())

L.append("\nALL DONE ✅")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
import os as _os
_os._exit(0)
