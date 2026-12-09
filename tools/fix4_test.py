# -*- coding: utf-8 -*-
"""回归：「不填」状态持久化 + 只读字段识别 + 全 skip 行过滤"""
import io
import json
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "fix4_test.txt")
L = []

L.append("=== ① 只读字段识别（allowedEditModes.manual=false）===")
items = [
    {"id": "fldA", "name": "可编辑文本", "type": 1, "options": [],
     "noedit": False},
    {"id": "fldB", "name": "只读文本", "type": 1, "options": [], "noedit": True},
    {"id": "fldC", "name": "只读单选", "type": 3, "options": [], "noedit": True},
    {"id": "fldD", "name": "可编辑单选", "type": 3,
     "options": [{"name": "巡检完成", "id": "optX"}], "noedit": False},
    {"id": "fldE", "name": "孤儿选项池", "type": 3, "options": [
        {"name": "选项1", "id": "optY"}], "noedit": True},
]
sch = m.FeishuWeb._schema_from_items(items)
for nm, f in sch["fields"].items():
    L.append("  %-12s kind=%-11s readonly=%s opts=%d" % (
        nm, m.field_kind(f["type"]), f.get("readonly"), len(f.get("options") or [])))

L.append("\n=== ② 「不填」持久化 + 全 skip 过滤（TaskEditor）===")
try:
    import tkinter as tk
    from tkinter import ttk  # noqa: F401
    root = tk.Tk()
    root.geometry("200x60+10+10")

    def _nombx(*a, **k):
        raise RuntimeError("意外弹窗: %r" % (a,))
    m.messagebox.showinfo = _nombx
    m.messagebox.askyesno = _nombx

    URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
           "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
    task = {
        "id": "t1", "name": "测试", "enabled": True, "base_url": URL,
        "table_name": "BI", "view_id": "vew0iTB998",
        "schema": {"fields": {
            "巡检日期": {"id": "fldD", "type": 5, "options": []},
            "巡检内容": {"id": "fldC", "type": 3,
                         "options": [{"name": "定时调度任务", "id": "optB"}]},
            "巡检结果": {"id": "fldR", "type": 1, "options": []},
            "异常详情": {"id": "fldX", "type": 1, "options": []},
        }, "options": {"定时调度任务": "optB"}},
        "records": [{"name": "记录1", "values": {
            "巡检日期": {"mode": "today", "kind": "date"},
            "巡检内容": {"mode": "manual", "kind": "option", "value": "定时调度任务"},
            "巡检结果": {"mode": "source", "kind": "text", "value": "BI · 调度压力峰值"},
            "异常详情": {"mode": "manual", "kind": "text", "value": "旧值"},
        }}],
    }
    dlg = m.TaskEditor(root, task)
    L.append("  打开后 异常详情 radio = %r（应为 manual，带旧值）" %
             dlg._rows["异常详情"]["vars"]["mode"].get())
    L.append("  打开后 异常详情 值控件 state = %r" %
             str(dlg._rows["异常详情"]["widgets"]["entry"].cget("state")))
    # 改成「不填」
    dlg._rows["异常详情"]["vars"]["mode"].set("skip")
    dlg.update()
    L.append("  选「不填」后 值控件 state = %r（应 disabled，视觉上一眼看清）" %
             str(dlg._rows["异常详情"]["widgets"]["entry"].cget("state")))
    dlg._collect_current()
    L.append("  collect 后 异常详情 = %s" % json.dumps(
        dlg.records[0]["values"]["异常详情"], ensure_ascii=False))
    dlg.e_name.delete(0, "end"); dlg.e_name.insert(0, "测试")
    dlg.save()
    res = dlg.result
    L.append("  保存后 records[0] 字段数 = %d（4 个字段都有显式状态）"
             % len(res["records"][0]["values"]))

    # 重新打开（模拟"再次打开"）
    dlg2 = m.TaskEditor(root, res)
    L.append("  ★ 重新打开后 异常详情 radio = %r（应为 'skip'，不再被重置）" %
             dlg2._rows["异常详情"]["vars"]["mode"].get())
    L.append("  ★ 重新打开后 巡检结果 radio = %r（应为 'source'）" %
             dlg2._rows["巡检结果"]["vars"]["mode"].get())
    L.append("  ★ 重新打开后 值控件 state = %r（应 disabled）" %
             str(dlg2._rows["异常详情"]["widgets"]["entry"].cget("state")))

    # 全 skip 的行应被过滤掉
    dlg3 = m.TaskEditor(root, {
        "id": "t2", "name": "全空", "base_url": URL, "table_name": "BI",
        "schema": task["schema"],
        "records": [{"name": "空行", "values": {
            "巡检日期": {"mode": "skip", "kind": "date"},
            "巡检结果": {"mode": "skip", "kind": "text"}}}],
    })
    try:
        dlg3.save()
        L.append("  全 skip 行保存结果: %r（应被拦下）" % (dlg3.result,))
    except Exception as ex:
        L.append("  全 skip 行保存被拦下: %s" % ex)

    # 只读字段不应出现在可配置项里
    dlg4 = m.TaskEditor(root, {
        "id": "t3", "name": "只读", "base_url": URL, "table_name": "BI",
        "schema": {"fields": {
            "可编辑": {"id": "fldA", "type": 1, "options": [], "readonly": False},
            "系统负责人": {"id": "fldK", "type": 19, "options": [], "readonly": False},
            "只读字段": {"id": "fldB", "type": 1, "options": [], "readonly": True},
            "无权限字段": {"id": "fldC", "type": 403, "options": [], "readonly": False},
        }, "options": {}},
        "records": [{"name": "记录1", "values": {}}],
    })
    L.append("  各字段识别类别: %s" % json.dumps(
        {n: e["kind"] for n, e in dlg4._rows.items()}, ensure_ascii=False))
    dlg4._collect_current()
    L.append("  collect 后只保留可配置字段: %s" % json.dumps(
        list((dlg4.records[0]["values"] or {}).keys()), ensure_ascii=False))
    root.destroy()
except Exception:
    import traceback
    L.append("  ❌ 异常:\n" + traceback.format_exc())

L.append("\nALL DONE ✅")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
import os as _os
_os._exit(0)
