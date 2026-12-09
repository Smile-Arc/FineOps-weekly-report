# -*- coding: utf-8 -*-
"""GUI 改造代码块（被 apply_gui_tasks.py 使用）"""

NEW_UI = '''            lf4 = ttk.LabelFrame(root, text="④ aTrust 与环境检查"); lf4.pack(fill="x", **pad)
            ttk.Label(lf4, text="aTrust 程序").grid(row=0, column=0, sticky="e", **pad)
            self.e_atrust = ttk.Entry(lf4)
            self.e_atrust.grid(row=0, column=1, columnspan=2, sticky="we", **pad)
            ttk.Button(lf4, text="自动查找", command=self.detect_atrust).grid(row=0, column=3, **pad)
            ttk.Button(lf4, text="浏览…", command=self.pick_atrust).grid(row=0, column=4, **pad)
            ttk.Label(lf4, text="等待秒数").grid(row=1, column=0, sticky="e", **pad)
            self.e_wait = ttk.Entry(lf4, width=8); self.e_wait.grid(row=1, column=1, sticky="w", **pad)
            ttk.Button(lf4, text="环境检查（网络 + 飞书登录态）",
                       command=self.run_env_check).grid(row=1, column=2, columnspan=3, sticky="w", **pad)
            ttk.Label(lf4, text=("自动查找顺序：桌面 aTrust 快捷方式 → 注册表已安装程序 → 常见安装目录；"
                                 "找到后自动记住。环境检查在每天自启动时会先自动跑一次")).grid(
                row=2, column=0, columnspan=5, sticky="w", **pad)

            # 并发承载上限（放在日志前面，避免被日志挤到窗口外看不见）
            lf6 = ttk.LabelFrame(root, text="⑤ 并发承载上限（算「并发用户峰值占比」的分母）")
            lf6.pack(fill="x", **pad)
            self.e_cl_bi = ttk.Entry(lf6, width=8)
            self.e_cl_fr = ttk.Entry(lf6, width=8)
            ttk.Label(lf6, text="FineBI").grid(row=0, column=0, sticky="e", **pad)
            self.e_cl_bi.grid(row=0, column=1, sticky="w", **pad)
            ttk.Label(lf6, text="FineReport").grid(row=0, column=2, sticky="e", **pad)
            self.e_cl_fr.grid(row=0, column=3, sticky="w", **pad)
            ttk.Label(lf6, text="（改完会自动保存到 config.json）").grid(row=0, column=4, sticky="w", **pad)

            lf7 = ttk.LabelFrame(root, text="⑥ 飞书填报任务（巡检自动登记）"); lf7.pack(fill="x", **pad)
            self.v_fs = tk.BooleanVar(value=False)
            ttk.Checkbutton(lf7, text="启用（每天采集后自动执行「已启用」的任务）",
                            variable=self.v_fs).grid(row=0, column=0, columnspan=3, sticky="w", **pad)
            self.v_fs_dry = tk.BooleanVar(value=False)
            ttk.Checkbutton(lf7, text="仅彩排（不写入）", variable=self.v_fs_dry).grid(
                row=0, column=3, columnspan=2, sticky="w", **pad)
            self.tv_tasks = ttk.Treeview(lf7, columns=("name", "table", "recs", "on"),
                                        show="headings", height=4)
            for c, txt, w in (("name", "任务名", 230), ("table", "飞书表(table_id)", 170),
                              ("recs", "记录数", 60), ("on", "启用", 50)):
                self.tv_tasks.heading(c, text=txt)
                self.tv_tasks.column(c, width=w, anchor="w")
            self.tv_tasks.grid(row=1, column=0, columnspan=7, sticky="we", **pad)
            for i, (txt, fn) in enumerate((("添加任务", self.add_task), ("编辑", self.edit_task),
                                           ("删除", self.del_task), ("启用/停用", self.toggle_task),
                                           ("执行选中", self.run_task_sel))):
                ttk.Button(lf7, text=txt, command=fn).grid(row=2, column=i, **pad)
            ttk.Button(lf7, text="执行全部已启用任务", command=self.run_feishu_now).grid(
                row=2, column=5, **pad)
            ttk.Button(lf7, text="撤销今天登记", command=self.undo_feishu_now).grid(
                row=2, column=6, **pad)
            ttk.Label(lf7, text=("任务 = 一张飞书表 + 若干条记录模板；每条模板按字段配取值："
                                 "日期（今天/固定日期/不填）、选项（从表里解析出的选项）、"
                                 "文本·数字（自定义或取自 FineOps 指标）。\\n"
                                 "同一天不会写重；若你手工删过表里的行，执行时会问你是否作废台账重写。"
                                 "首次加任务请先点「测试」确认浏览器已登录")).grid(
                row=3, column=0, columnspan=7, sticky="w", **pad)

'''

NEW_HANDLERS = '''        # ---------- aTrust / 环境检查 ----------
        def detect_atrust(self):
            def work():
                path, how = find_atrust(load_config(), save=True)
                if path:
                    self.after(0, lambda: (self.e_atrust.delete(0, "end"),
                                           self.e_atrust.insert(0, path)))
                    log(f"[aTrust] 已找到（{how}）：{path}")
                    messagebox.showinfo("aTrust", f"已找到（{how}）：\\n{path}")
                else:
                    log(f"[aTrust] 未找到：{how}")
                    messagebox.showwarning("aTrust", f"没找到 aTrust：{how}")
            self._bg(work)

        def run_env_check(self):
            cfg = self._collect_cfg()
            def work():
                log("========== 环境检查 ==========")
                res = env_check(cfg, allow_atrust=True, popup_if_logged_out=True)
                net = res.get("network") or {}
                fs = res.get("feishu") or {}
                lines = [f"网络：{'✅' if net.get('ok') else '❌'} {net.get('msg')}",
                         f"飞书：{'✅' if fs.get('ok') else '⚠'} {fs.get('msg')}"]
                messagebox.showinfo("环境检查", "\\n".join(lines))
            self._bg(work)

        # ---------- 任务管理 ----------
        def refresh_tasks(self):
            try:
                self.tv_tasks.delete(*self.tv_tasks.get_children())
            except Exception:
                pass
            for i, t in enumerate(self.tasks):
                tid = _task_table_meta(t.get("base_url"))[1] or "-"
                self.tv_tasks.insert("", "end", iid=str(i),
                                     values=(t.get("name") or "(未命名)", tid,
                                             len(t.get("records") or []),
                                             "是" if t.get("enabled") else "否"))

        def _sel_task_idx(self):
            sel = self.tv_tasks.selection()
            if not sel:
                messagebox.showinfo("任务", "请先在列表里选中一个任务")
                return None
            return int(sel[0])

        def _save_tasks(self):
            cfg = self._collect_cfg()
            cfg["feishu_tasks"] = self.tasks
            save_config(cfg)

        def add_task(self):
            dlg = TaskEditor(self, None)
            self.wait_window(dlg)
            if dlg.result:
                self.tasks.append(dlg.result)
                self._save_tasks()
                self.refresh_tasks()

        def edit_task(self):
            i = self._sel_task_idx()
            if i is None:
                return
            dlg = TaskEditor(self, self.tasks[i])
            self.wait_window(dlg)
            if dlg.result:
                self.tasks[i] = dlg.result
                self._save_tasks()
                self.refresh_tasks()

        def del_task(self):
            i = self._sel_task_idx()
            if i is None:
                return
            if messagebox.askyesno("删除任务", f"删除任务「{self.tasks[i].get('name')}」？"):
                self.tasks.pop(i)
                self._save_tasks()
                self.refresh_tasks()

        def toggle_task(self):
            i = self._sel_task_idx()
            if i is None:
                return
            self.tasks[i]["enabled"] = not self.tasks[i].get("enabled")
            self._save_tasks()
            self.refresh_tasks()

        def run_task_sel(self):
            i = self._sel_task_idx()
            if i is None:
                return
            t = self.tasks[i]
            self._run_feishu_tasks([t["id"]], t.get("name") or "")

        def run_feishu_now(self):
            self._run_feishu_tasks(None, "全部已启用任务")

        def _run_feishu_tasks(self, only_ids, name=""):
            cfg = self._collect_cfg()
            today = dt.date.today()
            key = today.isoformat()
            if cfg.get("feishu_dry_run"):
                if not messagebox.askyesno(
                        "仅彩排", "当前勾选了「仅彩排（不写入）」，本次不会真正写入表格。\\n\\n"
                                "是否取消勾选，改成真正登记？"):
                    self._bg(lambda: self._do_feishu(cfg, today, only_ids, True))
                    return
                self.v_fs_dry.set(False)
                cfg["feishu_dry_run"] = False
                save_config(cfg)
            ids = (only_ids if only_ids is not None
                   else [t["id"] for t in self.tasks if t.get("enabled")])
            if not ids:
                messagebox.showinfo("飞书", "没有「已启用」的任务（可用「启用/停用」切换）")
                return
            done, _ids0 = ledger_read_day(load_feishu_ledger(), key)
            already = {k: sorted(v) for k, v in (done or {}).items() if k in ids and v}
            lines = [f"将执行：{name}（{today}）"]
            if already:
                lines.append("")
                lines.append("⚠ 本地台账显示以下任务今天已登记过：")
                for k, v in already.items():
                    nm = next((t.get("name") for t in self.tasks if t.get("id") == k), k)
                    lines.append(f"   {nm}：{'、'.join(v)}")
                lines.append("若你已在表格里手工删过这些行，选「是」= 作废台账并重新登记")
            lines.append("")
            lines.append("作废台账并重新登记？" if already else "确认执行？")
            if not messagebox.askyesno("飞书填报", "\\n".join(lines)):
                log("[飞书] 已取消")
                return
            if already:
                clear_ledger_day(today)
                log(f"[飞书] 已作废 {key} 的台账记录，按新登记处理")
            self._bg(lambda: self._do_feishu(cfg, today, only_ids, False))

        def _do_feishu(self, cfg, today, only_ids, dry):
            log(f"[飞书] 执行填报任务 {today}（写入={not dry}）")
            try:
                n = push_inspection_web(cfg, today, None, dry=dry, only_ids=only_ids)
            except Exception as ex:
                log(f"[飞书] ❌ 执行失败：{ex}")
                messagebox.showerror("飞书", f"执行失败：\\n{ex}")
                return
            if dry:
                log("[飞书] 彩排结束，未写入任何数据")
                messagebox.showinfo("飞书", "彩排完成：**没有写入任何数据**。\\n\\n"
                                            "要真正写入请取消勾选「仅彩排」后再点一次。")
            else:
                log(f"[飞书] ✅ 完成，共写入 {n} 条")
                messagebox.showinfo("飞书", f"完成，共写入 {n} 条。\\n\\n表格页面已自动刷新。")

        def undo_feishu_now(self):
            cfg = self._collect_cfg()
            today = dt.date.today()
            if not messagebox.askyesno(
                    "撤销今天登记",
                    f"将删除本地台账里记录的 {today} 已登记行。\\n\\n"
                    f"（只删工具自己写入的行；手工加的行不受影响）\\n\\n继续？"):
                return

            def go():
                log(f"[飞书] 撤销 {today} 的登记")
                try:
                    n = undo_inspection_web(cfg, today, dry=False)
                    log(f"  已删除 {n} 条")
                    messagebox.showinfo("飞书", f"已撤销，删除 {n} 条。")
                except Exception as ex:
                    log(f"[飞书] ❌ 撤销失败：{ex}")
                    messagebox.showerror("飞书", f"撤销失败：\\n{ex}")
            self._bg(go)

        def test_feishu(self):
            cfg = self._collect_cfg()
            tasks = self.tasks
            if not tasks:
                messagebox.showinfo("飞书", "请先「添加任务」")
                return

            def go():
                url = tasks[0]["base_url"]
                app, tid, vid = _task_table_meta(url)
                fe = FeishuWeb(cfg.get("feishu_web") or {})
                log(f"[飞书] 打开/复用专属浏览器（配置目录 {FEISHU_WEB_PROFILE}）…")
                log(f"  浏览器: {fe.ensure_browser(url)}（调试端口 {fe.port}）")
                fe.connect(url)
                fe.wait_params()
                log(f"  会话就绪: ticket✓ member_id={fe.member_id} 已知表 {list(fe.revs.keys())}")
                t = dict(tasks[0], table_id=tid, view_id=tasks[0].get("view_id") or vid)
                if not fe.goto_table(t):
                    raise RuntimeError("未能切换到任务指定的表格页（检查链接/登录态）")
                schema = fe.discover_schema()
                fl = schema.get("fields") or {}
                log(f"  字段 {len(fl)} 个: " + "、".join(
                    f"{n}({field_type_name(v.get('type'))})" for n, v in list(fl.items())[:12]))
                messagebox.showinfo("飞书", f"会话与字段识别成功 ✓\\n"
                                            f"member_id={fe.member_id}\\n字段 {len(fl)} 个")
            self._bg(go)

'''

TASK_EDITOR = '''    class TaskEditor(tk.Toplevel):
        """添加/编辑一个飞书填报任务：解析表格 → 配记录模板 → 保存"""

        def __init__(self, master, task=None):
            super().__init__(master)
            self.title("飞书填报任务")
            self.result = None
            src = task or {}
            self.schema = {"fields": {}, "options": {}}
            self.records = [{"name": r.get("name") or "", "values": dict(r.get("values") or {})}
                            for r in (src.get("records") or [])]
            if not self.records:
                self.records = [{"name": "记录1", "values": {}}]
            self.cur = 0
            self.base_url = src.get("base_url", "")
            self.table_name = src.get("table_name", "")
            self._orig_id = src.get("id") or ""

            pad = dict(padx=6, pady=4)
            self.e_name = ttk.Entry(self, width=36)
            ttk.Label(self, text="任务名").grid(row=0, column=0, sticky="e", **pad)
            self.e_name.grid(row=0, column=1, columnspan=3, sticky="we", **pad)
            self.v_on = tk.BooleanVar(value=bool(src.get("enabled", True)))
            ttk.Checkbutton(self, text="启用（每天自动执行）", variable=self.v_on).grid(
                row=0, column=4, sticky="w", **pad)
            self.e_name.insert(0, src.get("name") or "新任务")

            ttk.Label(self, text="表格链接").grid(row=1, column=0, sticky="e", **pad)
            self.e_url = ttk.Entry(self, width=64)
            self.e_url.grid(row=1, column=1, columnspan=3, sticky="we", **pad)
            self.e_url.insert(0, self.base_url)
            ttk.Button(self, text="解析表格", command=self.parse_table).grid(row=1, column=4, **pad)
            self.lbl = ttk.Label(self, text="（填好链接后点「解析表格」）")
            self.lbl.grid(row=2, column=0, columnspan=5, sticky="w", **pad)

            # 左：记录列表
            lf = ttk.LabelFrame(self, text="记录模板")
            lf.grid(row=3, column=0, columnspan=2, sticky="nsw", **pad)
            self.lb = tk.Listbox(lf, width=26, height=10, exportselection=False)
            self.lb.pack(side="top", fill="both", expand=True, padx=4, pady=4)
            self.lb.bind("<<ListboxSelect>>", lambda e: self.on_pick())
            bf = ttk.Frame(lf); bf.pack(fill="x", padx=4, pady=(0, 4))
            ttk.Button(bf, text="添加", width=6, command=self.add_record).pack(side="left")
            ttk.Button(bf, text="复制", width=6, command=self.copy_record).pack(side="left")
            ttk.Button(bf, text="改名", width=6, command=self.rename_record).pack(side="left")
            ttk.Button(bf, text="删除", width=6, command=self.del_record).pack(side="left")

            # 右：字段规则
            rf = ttk.LabelFrame(self, text="字段取值（选中记录后逐字段配置）")
            rf.grid(row=3, column=2, columnspan=3, sticky="nsew", **pad)
            self.tv = ttk.Treeview(rf, columns=("f", "t", "m", "v"), show="headings", height=10)
            for c, txt, w in (("f", "字段", 150), ("t", "类型", 70),
                              ("m", "取值方式", 110), ("v", "值", 190)):
                self.tv.heading(c, text=txt)
                self.tv.column(c, width=w, anchor="w")
            self.tv.pack(side="top", fill="both", expand=True, padx=4, pady=4)
            self.tv.bind("<Double-1>", lambda e: self.edit_rule())
            ttk.Button(rf, text="设置取值…（双击字段也行）",
                       command=self.edit_rule).pack(side="bottom", anchor="w", padx=4, pady=(0, 4))

            bbar = ttk.Frame(self); bbar.grid(row=4, column=0, columnspan=5, sticky="e", **pad)
            ttk.Button(bbar, text="保存任务", command=self.save).pack(side="left", padx=4)
            ttk.Button(bbar, text="取消", command=self.destroy).pack(side="left", padx=4)

            self.refresh_records()
            self.refresh_fields()
            self.transient(master)
            self.grab_set()
            try:
                self.resizable(True, True)
            except Exception:
                pass

        # ---------- 解析 ----------
        def parse_table(self):
            url = self.e_url.get().strip()
            if not url:
                messagebox.showinfo("飞书", "请先填表格链接")
                return
            self.lbl.config(text="正在打开浏览器并解析表格 …")
            cfg = load_config()

            def go():
                try:
                    fe = FeishuWeb(cfg.get("feishu_web") or {})
                    fe.ensure_browser(url)
                    fe.connect(url)
                    fe.wait_params()
                    app, tid, vid = _task_table_meta(url)
                    t = {"base_url": url, "table_id": tid, "view_id": vid, "table_name": ""}
                    if not fe.goto_table(t):
                        raise RuntimeError("未能切换到该表（检查链接/登录态）")
                    schema = fe.discover_schema()
                    fl = schema.get("fields") or {}
                    if not fl:
                        raise RuntimeError("没解析到字段（页面可能未加载完，稍后重试）")
                    self.after(0, lambda: self.on_parsed(schema, url, tid))
                except Exception as ex:
                    msg = str(ex)
                    self.after(0, lambda: self.lbl.config(text=f"❌ 解析失败：{msg}"))
                    log(f"[飞书] 解析表格失败：{msg}")
            import threading
            threading.Thread(target=go, daemon=True).start()

        def on_parsed(self, schema, url, tid):
            self.schema = schema
            self.base_url = url
            fl = schema.get("fields") or {}
            self.table_name = tid
            self.lbl.config(text=f"✅ 已解析：{len(fl)} 个字段")
            # 新记录默认：日期字段填今天
            for rec in self.records:
                if not rec["values"]:
                    for n, f in fl.items():
                        if field_kind(f.get("type")) == "date":
                            rec["values"][n] = {"mode": "today", "kind": "date"}
            self.refresh_fields()

        # ---------- 记录 ----------
        def refresh_records(self):
            self.lb.delete(0, "end")
            for i, r in enumerate(self.records):
                self.lb.insert("end", f"{i + 1}. {r.get('name') or '(未命名)'}")
            if 0 <= self.cur < len(self.records):
                self.lb.selection_clear(0, "end")
                self.lb.selection_set(self.cur)

        def on_pick(self):
            sel = self.lb.curselection()
            if sel:
                self.cur = int(sel[0])
                self.refresh_fields()

        def add_record(self):
            n = len(self.records) + 1
            rec = {"name": f"记录{n}", "values": {}}
            for fname, f in (self.schema.get("fields") or {}).items():
                if field_kind(f.get("type")) == "date":
                    rec["values"][fname] = {"mode": "today", "kind": "date"}
            self.records.append(rec)
            self.cur = len(self.records) - 1
            self.refresh_records(); self.refresh_fields()

        def copy_record(self):
            if not self.records:
                return
            import copy as _copy
            r = _copy.deepcopy(self.records[self.cur])
            r["name"] = (r.get("name") or "记录") + "-副本"
            self.records.insert(self.cur + 1, r)
            self.cur += 1
            self.refresh_records(); self.refresh_fields()

        def rename_record(self):
            if not self.records:
                return
            cur = self.records[self.cur].get("name") or ""
            dlg = SimplePrompt(self, "记录名", cur)
            self.wait_window(dlg)
            if dlg.result is not None:
                self.records[self.cur]["name"] = dlg.result
                self.refresh_records()
                self.refresh_fields()

        def del_record(self):
            if len(self.records) <= 1:
                messagebox.showinfo("飞书", "至少保留一条记录")
                return
            self.records.pop(self.cur)
            self.cur = max(0, self.cur - 1)
            self.refresh_records(); self.refresh_fields()

        # ---------- 字段规则 ----------
        LABEL = {"skip": "不填", "today": "今天", "fixed": "固定日期",
                 "manual": "自定义", "source": "取自FineOps", "option": "选项"}

        def _rule_text(self, fname, rule):
            if not rule or not rule.get("mode") or rule["mode"] == "skip":
                return "不填", ""
            m = rule["mode"]
            if m == "today":
                return "今天", ""
            if m == "fixed":
                return "固定日期", str(rule.get("value") or "")
            if m == "source":
                return "取自FineOps", str(rule.get("value") or "")
            return "自定义", str(rule.get("value") or "")

        def refresh_fields(self):
            self.tv.delete(*self.tv.get_children())
            fl = self.schema.get("fields") or {}
            rec = self.records[self.cur] if self.records else {"values": {}}
            if not fl:
                return
            for fname, f in fl.items():
                kind = field_kind(f.get("type"))
                rule = (rec.get("values") or {}).get(fname)
                mode, val = self._rule_text(fname, rule)
                if kind == "unsupported":
                    mode, val = "—（暂不支持）", ""
                self.tv.insert("", "end", iid=fname,
                               values=(fname, field_type_name(f.get("type")), mode, val))

        def _sel_field(self):
            sel = self.tv.selection()
            if not sel:
                messagebox.showinfo("飞书", "请先在上表选中一个字段")
                return None
            return sel[0]

        def edit_rule(self):
            fname = self._sel_field()
            if not fname:
                return
            f = (self.schema.get("fields") or {}).get(fname) or {}
            kind = field_kind(f.get("type"))
            if kind == "unsupported":
                messagebox.showinfo("飞书", f"字段「{fname}」类型为 {field_type_name(f.get('type'))}，"
                                            f"暂不支持自动写入，会留空")
                return
            dlg = RuleEditor(self, fname, f, kind,
                             (self.records[self.cur].get("values") or {}).get(fname))
            self.wait_window(dlg)
            if dlg.result is not None:
                if dlg.result.get("mode") == "skip":
                    self.records[self.cur]["values"].pop(fname, None)
                else:
                    self.records[self.cur]["values"][fname] = dlg.result
                self.refresh_fields()

        # ---------- 保存 ----------
        def save(self):
            name = self.e_name.get().strip() or "未命名任务"
            url = self.e_url.get().strip()
            if not url:
                messagebox.showinfo("飞书", "请填表格链接")
                return
            if not self.schema.get("fields"):
                if not messagebox.askyesno("飞书", "还没解析表格（字段未识别），仍要保存吗？"):
                    return
            app, tid, vid = _task_table_meta(url)
            if not tid:
                messagebox.showinfo("飞书", "链接里没有 table= 参数，请用表格页的完整链接")
                return
            self.result = {
                "id": self._orig_id or new_task_id(),
                "name": name,
                "enabled": bool(self.v_on.get()),
                "base_url": url,
                "table_name": self.table_name or tid,
                "view_id": vid,
                "records": self.records,
            }
            self.destroy()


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
