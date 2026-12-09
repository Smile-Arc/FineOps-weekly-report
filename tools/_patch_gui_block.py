# -*- coding: utf-8 -*-
"""追加：TaskEditor 的 id 处理修正 + SimplePrompt / RuleEditor 两个小对话框"""
import io
import os

P = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_gui_block.py"
t = io.open(P, encoding="utf-8").read()

# 1) TaskEditor 记住原 id
t = t.replace('''            self.base_url = src.get("base_url", "")
            self.table_name = src.get("table_name", "")''',
              '''            self.base_url = src.get("base_url", "")
            self.table_name = src.get("table_name", "")
            self._orig_id = src.get("id") or ""''')

# 2) save() 里的 id 取值修正
t = t.replace('''            self.result = {
                "id": (self.master and None) or new_task_id(),''',
              '''            self.result = {
                "id": self._orig_id or new_task_id(),''')
t = t.replace('''            # 编辑已有任务时保留原 id
            if getattr(self, "_orig_id", None):
                self.result["id"] = self._orig_id
            self.destroy()''', '''            self.destroy()''')

# 3) threading 用局部 import，避免主文件未导入
t = t.replace("            threading.Thread(target=go, daemon=True).start()",
              "            import threading\n            threading.Thread(target=go, daemon=True).start()")

EXTRA = r'''
    class SimplePrompt(tk.Toplevel):
        """单行输入小对话框"""

        def __init__(self, master, title, initial=""):
            super().__init__(master)
            self.title(title)
            self.result = None
            pad = dict(padx=8, pady=6)
            self.e = ttk.Entry(self, width=30)
            self.e.grid(row=0, column=0, columnspan=2, sticky="we", **pad)
            self.e.insert(0, initial)
            self.e.focus_set()
            ttk.Button(self, text="确定", command=self.ok).grid(row=1, column=0, sticky="e", **pad)
            ttk.Button(self, text="取消", command=self.destroy).grid(row=1, column=1, sticky="w", **pad)
            self.bind("<Return>", lambda e: self.ok())
            self.transient(master)
            self.grab_set()

        def ok(self):
            self.result = self.e.get().strip()
            self.destroy()

    class RuleEditor(tk.Toplevel):
        """配置单个字段的取值规则"""

        def __init__(self, master, fname, field, kind, rule=None):
            super().__init__(master)
            self.title(f"字段取值 · {fname}")
            self.result = None
            self.kind = kind
            rule = rule or {}
            pad = dict(padx=8, pady=5)
            ttk.Label(self, text=f"字段「{fname}」（{field_type_name(field.get('type'))}）").grid(
                row=0, column=0, columnspan=3, sticky="w", **pad)
            self.v_mode = tk.StringVar(value=rule.get("mode") or "skip")
            self.e_val = None
            self.cb = None
            self.lb = None

            if kind == "date":
                ttk.Radiobutton(self, text="取今天", value="today", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="固定日期", value="fixed", variable=self.v_mode).grid(
                    row=2, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="不填", value="skip", variable=self.v_mode).grid(
                    row=3, column=0, sticky="w", **pad)
                self.e_val = ttk.Entry(self, width=16)
                self.e_val.grid(row=2, column=1, sticky="w", **pad)
                self.e_val.insert(0, str(rule.get("value") or dt.date.today().isoformat()))
                ttk.Label(self, text="（YYYY-MM-DD，按当天 00:00 写入）").grid(
                    row=2, column=2, sticky="w", **pad)
            elif kind == "option":
                opts = [o.get("name") for o in (field.get("options") or [])]
                ttk.Radiobutton(self, text="选择选项", value="manual", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="不填", value="skip", variable=self.v_mode).grid(
                    row=2, column=0, sticky="w", **pad)
                self.cb = ttk.Combobox(self, values=opts, width=30, state="readonly")
                self.cb.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
                self.cb.set(rule.get("value") if rule.get("value") in opts
                            else (opts[0] if opts else ""))
                if not opts:
                    ttk.Label(self, text="⚠ 该字段没解析到选项（可在表格里给字段加几个选项后重新解析）").grid(
                        row=3, column=0, columnspan=3, sticky="w", **pad)
            elif kind == "multi":
                opts = [o.get("name") for o in (field.get("options") or [])]
                ttk.Radiobutton(self, text="选择多个", value="manual", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="不填", value="skip", variable=self.v_mode).grid(
                    row=2, column=0, sticky="w", **pad)
                self.lb = tk.Listbox(self, selectmode="extended", height=5, width=30)
                for o in opts:
                    self.lb.insert("end", o)
                self.lb.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
                for i, o in enumerate(opts):
                    if o in (rule.get("value") or []):
                        self.lb.selection_set(i)
            else:                                   # text / number
                ttk.Radiobutton(self, text="自定义值", value="manual", variable=self.v_mode).grid(
                    row=1, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="取自 FineOps 指标", value="source",
                                variable=self.v_mode).grid(row=2, column=0, sticky="w", **pad)
                ttk.Radiobutton(self, text="不填", value="skip", variable=self.v_mode).grid(
                    row=3, column=0, sticky="w", **pad)
                self.e_val = ttk.Entry(self, width=26)
                self.e_val.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
                self.cb = ttk.Combobox(self, values=TASK_SOURCE_LABELS, width=26, state="readonly")
                self.cb.grid(row=2, column=1, columnspan=2, sticky="w", **pad)
                self.cb.set(str(rule.get("value")) if rule.get("mode") == "source"
                            else TASK_SOURCE_LABELS[0])
                if rule.get("mode") != "source":
                    self.e_val.insert(0, str(rule.get("value") or ""))
            ttk.Button(self, text="确定", command=self.ok).grid(row=9, column=1, sticky="e", **pad)
            ttk.Button(self, text="取消", command=self.destroy).grid(row=9, column=2, sticky="w", **pad)
            self.transient(master)
            self.grab_set()

        def ok(self):
            m = self.v_mode.get()
            k = self.kind
            if m == "skip":
                self.result = {"mode": "skip"}
            elif k == "date":
                if m == "today":
                    self.result = {"mode": "today", "kind": "date"}
                else:
                    v = (self.e_val.get() or "").strip()
                    try:
                        dt.datetime.strptime(v[:10], "%Y-%m-%d")
                    except Exception:
                        messagebox.showinfo("飞书", "日期格式应为 YYYY-MM-DD")
                        return
                    self.result = {"mode": "fixed", "kind": "date", "value": v[:10]}
            elif k == "option":
                v = (self.cb.get() or "").strip()
                if not v:
                    messagebox.showinfo("飞书", "请选择选项")
                    return
                self.result = {"mode": "manual", "kind": "option", "value": v}
            elif k == "multi":
                vals = [self.lb.get(i) for i in self.lb.curselection()]
                if not vals:
                    messagebox.showinfo("飞书", "请至少选一个选项")
                    return
                self.result = {"mode": "manual", "kind": "multi", "value": vals}
            else:
                if m == "source":
                    self.result = {"mode": "source", "kind": k, "value": self.cb.get()}
                else:
                    v = (self.e_val.get() or "").strip()
                    if not v:
                        messagebox.showinfo("飞书", "请填值")
                        return
                    if k == "number":
                        try:
                            float(v)
                        except Exception:
                            messagebox.showinfo("飞书", "数字字段请填数字")
                            return
                    self.result = {"mode": "manual", "kind": k, "value": v}
            self.destroy()


'''

marker = "    App().mainloop()"
assert t.count("TASK_EDITOR = " + "'''") == 1
# 把 EXTRA 追加到 TASK_EDITOR 字符串末尾（在结束三引号之前）
idx = t.rfind("'''")
assert idx > 0
t = t[:idx] + EXTRA + t[idx:]

io.open(P, "w", encoding="utf-8").write(t)
print("ok", len(t))
