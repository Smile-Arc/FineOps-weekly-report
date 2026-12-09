    class TaskEditor(tk.Toplevel):
        """添加/编辑一个飞书填报任务：解析表格 → 添加一行 → 就地逐字段配取值 → 保存"""

        def __init__(self, master, task=None):
            super().__init__(master)
            self.title("飞书填报任务")
            self.result = None
            src = task or {}
            self.schema = src.get("schema") or {"fields": {}, "options": {}}
            if not isinstance(self.schema.get("fields"), dict):
                self.schema = {"fields": {}, "options": {}}
            self.records = [{"name": r.get("name") or "", "values": dict(r.get("values") or {})}
                            for r in (src.get("records") or [])]
            self.cur = 0
            self.base_url = src.get("base_url", "")
            self.table_name = src.get("table_name", "")
            self._orig_id = src.get("id") or ""
            self._rows = {}            # fname -> {"kind", "widgets", "vars"}

            pad = dict(padx=6, pady=4)
            # 顶部：任务名 / 链接 / 解析（独立 frame，不和左右两栏共享列宽）
            top = ttk.Frame(self); top.pack(side="top", fill="x", padx=8, pady=(8, 0))
            ttk.Label(top, text="任务名").grid(row=0, column=0, sticky="e", **pad)
            self.e_name = ttk.Entry(top, width=30)
            self.e_name.grid(row=0, column=1, sticky="we", **pad)
            self.v_on = tk.BooleanVar(value=bool(src.get("enabled", True)))
            ttk.Checkbutton(top, text="启用（每天自动执行）", variable=self.v_on).grid(
                row=0, column=2, sticky="w", **pad)
            self.e_name.insert(0, src.get("name") or "新任务")

            ttk.Label(top, text="表格链接").grid(row=1, column=0, sticky="e", **pad)
            self.e_url = ttk.Entry(top, width=46)
            self.e_url.grid(row=1, column=1, sticky="we", **pad)
            self.e_url.insert(0, self.base_url)
            ttk.Button(top, text="解析表格", command=self.parse_table).grid(
                row=1, column=2, **pad)
            self.lbl = ttk.Label(top, text="（填好链接后点「解析表格」）")
            self.lbl.grid(row=2, column=0, columnspan=3, sticky="w", **pad)
            top.grid_columnconfigure(1, weight=1)

            # 底部按钮（先 pack 占住底边）
            bbar = ttk.Frame(self)
            bbar.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
            ttk.Button(bbar, text="保存任务", command=self.save).pack(side="right", padx=4)
            ttk.Button(bbar, text="取消", command=self.destroy).pack(side="right", padx=4)

            # 主体：左（记录列表）+ 右（字段取值，吃掉全部剩余宽度）
            body = ttk.Frame(self)
            body.pack(side="top", fill="both", expand=True, padx=8, pady=4)

            lf = ttk.LabelFrame(body, text="要写入的行（一行 = 一条记录）")
            lf.pack(side="left", anchor="nw", fill="y", padx=(0, 6))
            self.lb = tk.Listbox(lf, width=16, height=12, exportselection=False)
            self.lb.pack(side="top", fill="both", expand=True, padx=4, pady=4)
            self.lb.bind("<<ListboxSelect>>", lambda e: self.on_pick())
            bf = ttk.Frame(lf); bf.pack(fill="x", padx=4, pady=(0, 4))
            for i, (txt, cmd) in enumerate((("添加行", self.add_record),
                                            ("复制", self.copy_record),
                                            ("改名", self.rename_record),
                                            ("删除", self.del_record))):
                ttk.Button(bf, text=txt, command=cmd, width=5).grid(
                    row=i // 2, column=i % 2, sticky="we", padx=2, pady=2)
            bf.grid_columnconfigure(0, weight=1)
            bf.grid_columnconfigure(1, weight=1)

            rf = ttk.LabelFrame(body, text="当前这一行的字段取值")
            rf.pack(side="left", fill="both", expand=True)
            self.row_lbl = ttk.Label(rf, text="（先解析表格）")
            self.row_lbl.pack(side="top", anchor="w", padx=4, pady=(2, 0))
            wrap = ttk.Frame(rf); wrap.pack(fill="both", expand=True, padx=2, pady=2)
            self.f_canvas = tk.Canvas(wrap, highlightthickness=0, borderwidth=0)
            vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.f_canvas.yview)
            self.f_canvas.configure(yscrollcommand=vsb.set)
            hsb = ttk.Scrollbar(wrap, orient="horizontal", command=self.f_canvas.xview)
            self.f_canvas.configure(xscrollcommand=hsb.set)
            vsb.pack(side="right", fill="y")
            hsb.pack(side="bottom", fill="x")
            self.f_canvas.pack(side="left", fill="both", expand=True)
            self.f_inner = ttk.Frame(self.f_canvas)
            self._fwin = self.f_canvas.create_window((0, 0), window=self.f_inner, anchor="nw")
            self.f_inner.bind("<Configure>",
                              lambda e: self.f_canvas.configure(
                                  scrollregion=self.f_canvas.bbox("all")))
            # 内容比可视区宽时保留内容宽度 → 横向滚动条可用
            self.f_canvas.bind(
                "<Configure>",
                lambda e: self.f_canvas.itemconfigure(
                    self._fwin, width=max(e.width, self.f_inner.winfo_reqwidth())))
            self.f_canvas.bind("<MouseWheel>",
                               lambda e: self.f_canvas.yview_scroll(
                                   -3 if e.delta > 0 else 3, "units"))

            self.f_canvas.bind("<MouseWheel>", self._wheel_fields)
            self.lb.bind("<MouseWheel>", self._wheel_list)

            self.refresh_records()
            cached_tid = (self.schema or {}).get("table_id") or ""
            now_tid = _task_table_meta(self.base_url or "")[1] if self.base_url else ""
            if self.schema.get("fields") and cached_tid and now_tid and cached_tid != now_tid:
                # 缓存是另一张表的字段（换过链接）→ 不能拿来配，要求重新解析
                self.schema = {"fields": {}, "options": {}}
                self.lbl.config(text="⚠ 缓存里的字段属于另一张表（链接换过了），请点「解析表格」重新解析")
            elif self.schema.get("fields"):
                # 任务里带了字段缓存 → 直接可用，不必重新解析
                self._build_field_rows()
                self._load_current()
                miss = self._missing_cached_fields()
                # 同一张表内字段名不会重复 → 出现 "(2)" 说明缓存混进了同 base 其它表的字段
                # （「无权限访问字段(2)」这类同表占位字段不算，它们本来就会重名）
                dup = [n for n, f in (self.schema.get("fields") or {}).items()
                       if n.endswith(")") and "(" in n
                       and field_kind(f.get("type")) != "unsupported"]
                if dup:
                    self.lbl.config(
                        text="⚠ 缓存里的字段有重名（%s…），可能混进了同一文档里其它表的字段，"
                             "请点「解析表格」刷新一次" % "、".join(dup[:3]))
                else:
                    self.lbl.config(
                        text="✅ 已用缓存的 %d 个字段，可直接配置%s；字段有变动时点「解析表格」刷新"
                             % (len(self.schema["fields"]),
                                ("（⚠ 缓存里没有：%s）" % "、".join(miss)) if miss else ""))
            # 窗口尺寸按屏幕自适应（高分屏/缩放设备也显示完整，且不超出屏幕）
            try:
                sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
                gw = min(1100, max(680, sw - 120))
                gh = min(720, max(470, sh - 130))
                self.geometry("%dx%d+%d+%d" % (
                    gw, gh, max(10, (sw - gw) // 2), max(10, (sh - gh) // 3)))
            except Exception:
                self.geometry("900x640")
            try:
                self.minsize(680, 460)
            except Exception:
                pass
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
                fe = FeishuWeb(cfg.get("feishu_web") or {})
                last = ""
                for attempt in range(1, 4):        # 未成功自动重试，最多 3 次
                    try:
                        fe.ensure_browser(url)
                        fe.connect(url)
                        err = fe.page_error()      # 链接打不开/无权限 → 重试无意义，直接报错
                        if err:
                            last = err
                            break
                        fe.wait_params(timeout=30)
                        app, tid, vid = _task_table_meta(url)
                        t = {"base_url": url, "table_id": tid, "view_id": vid, "table_name": ""}
                        if not fe.goto_table(t, wait=30):
                            raise RuntimeError("没等到该表的版本号（页面还在加载/未登录）")
                        err = fe.page_error()
                        if err:
                            last = err
                            break
                        schema = fe.discover_schema(timeout=40, table_id=tid)
                        if not (schema.get("fields") or {}):
                            raise RuntimeError("没解析到字段（页面可能未加载完）")
                        close_feishu_browser(fe)   # 成功 → 关掉解析用的浏览器窗口
                        self.after(0, lambda s=schema: self.on_parsed(s, url, tid))
                        return
                    except Exception as ex:
                        last = str(ex)
                        log("[飞书] 第 %d 次解析未成功：%s" % (attempt, last))
                        if attempt < 3:
                            self.after(0, lambda a=attempt: self.lbl.config(
                                text="第 %d 次解析未成功，自动重试 …" % a))
                            time.sleep(2)
                self.after(0, lambda: self.lbl.config(text="❌ 解析失败：" + last))
                log("[飞书] 解析表格失败：" + last)
            import threading
            threading.Thread(target=go, daemon=True).start()

        def on_parsed(self, schema, url, tid):
            self.schema = schema
            self.base_url = url
            if not self.e_url.get().strip():
                self.e_url.delete(0, "end")
                self.e_url.insert(0, url)
            fl = schema.get("fields") or {}
            self.table_name = tid
            self.lbl.config(text="✅ 已解析 %d 个字段（解析浏览器已关闭）。左侧「添加行」= 新增一条记录，右侧逐字段配取值。"
                            % len(fl))
            if not self.records:
                self.records = [{"name": "记录1", "values": {}}]
            self._build_field_rows()
            self.refresh_records()
            self._load_current()

        # ---------- 滚轮 ----------
        def _wheel_fields(self, ev):
            self.f_canvas.yview_scroll(-3 if getattr(ev, "delta", 0) > 0 else 3, "units")
            return "break"

        def _wheel_list(self, ev):
            self.lb.yview_scroll(-2 if getattr(ev, "delta", 0) > 0 else 2, "units")
            return "break"

        def _bind_wheel_tree(self, w):
            """把滚轮事件挂到字段区所有子控件上（否则鼠标悬停在输入框上时滚不动）"""
            try:
                w.bind("<MouseWheel>", self._wheel_fields)
                for c in w.winfo_children():
                    self._bind_wheel_tree(c)
            except Exception:
                pass

        # ---------- 记录列表 ----------
        def _missing_cached_fields(self):
            """记录模板里用到、但缓存 schema 里没有的字段名"""
            have = set((self.schema.get("fields") or {}).keys())
            used = set()
            for r in self.records:
                used |= set((r.get("values") or {}).keys())
            return sorted(used - have)

        def refresh_records(self):
            self.lb.delete(0, "end")
            for i, r in enumerate(self.records):
                self.lb.insert("end", "%d. %s" % (i + 1, r.get("name") or "(未命名)"))
            if 0 <= self.cur < len(self.records):
                self.lb.selection_clear(0, "end")
                self.lb.selection_set(self.cur)
            self.row_lbl.config(text=self._row_title())

        def on_pick(self):
            sel = self.lb.curselection()
            if sel and int(sel[0]) != self.cur:
                self._collect_current()
                self.cur = int(sel[0])
                self._load_current()

        def add_record(self):
            self._collect_current()
            n = len(self.records) + 1
            rec = {"name": "记录%d" % n, "values": {}}
            for fname, f in (self.schema.get("fields") or {}).items():
                if field_kind(f.get("type")) == "date":
                    rec["values"][fname] = {"mode": "today", "kind": "date"}
            self.records.append(rec)
            self.cur = len(self.records) - 1
            self.refresh_records(); self._load_current()

        def copy_record(self):
            self._collect_current()
            if not self.records:
                return
            import copy as _copy
            r = _copy.deepcopy(self.records[self.cur])
            r["name"] = (r.get("name") or "记录") + "-副本"
            self.records.insert(self.cur + 1, r)
            self.cur += 1
            self.refresh_records(); self._load_current()

        def rename_record(self):
            if not self.records:
                return
            cur = self.records[self.cur].get("name") or ""
            dlg = SimplePrompt(self, "记录名", cur)
            self.wait_window(dlg)
            if dlg.result is not None:
                self.records[self.cur]["name"] = dlg.result
                self.refresh_records()

        def del_record(self):
            self._collect_current()
            if len(self.records) <= 1:
                messagebox.showinfo("飞书", "至少保留一条记录")
                return
            self.records.pop(self.cur)
            self.cur = max(0, self.cur - 1)
            self.refresh_records(); self._load_current()

        # ---------- 字段行（就地编辑；每个字段两行：①取值方式 ②值输入） ----------
        def _build_field_rows(self):
            for w in self.f_inner.winfo_children():
                w.destroy()
            self._rows = {}
            fl = self.schema.get("fields") or {}
            r = 0
            for fname, f in fl.items():
                kind = field_kind(f.get("type"))
                if kind != "unsupported" and f.get("readonly"):
                    kind = "readonly"              # 我没有编辑权限的字段：不参与配置
                e = {"kind": kind, "widgets": {}, "vars": {}}
                ttk.Label(self.f_inner, text=fname, width=10, anchor="w").grid(
                    row=r, column=0, sticky="nw", padx=(4, 2), pady=(5, 0))
                ttk.Label(self.f_inner, text=field_type_name(f.get("type")), width=4,
                          anchor="w").grid(row=r, column=1, sticky="nw", padx=2, pady=(5, 0))
                box = ttk.Frame(self.f_inner)          # 第 1 行：取值方式
                box.grid(row=r, column=2, sticky="w", padx=4, pady=(2, 0))
                vbox = ttk.Frame(self.f_inner)         # 第 2 行：值输入
                vbox.grid(row=r + 1, column=2, sticky="w", padx=(4, 4), pady=(1, 6))
                e["box"] = box
                if kind == "readonly":
                    ttk.Label(box, text="— 无编辑权限（只读字段），将留空 —").pack(
                        side="left", anchor="w")
                elif kind == "date":
                    vm = tk.StringVar(value="today"); e["vars"]["mode"] = vm
                    vv = tk.StringVar(value=dt.date.today().isoformat()); e["vars"]["val"] = vv
                    ttk.Radiobutton(box, text="今天", value="today", variable=vm).pack(side="left")
                    ttk.Radiobutton(box, text="固定", value="fixed", variable=vm).pack(
                        side="left", padx=(8, 0))
                    ttk.Radiobutton(box, text="不填", value="skip", variable=vm).pack(
                        side="left", padx=(8, 0))
                    ttk.Label(vbox, text="固定日期:").pack(side="left")
                    ent = ttk.Entry(vbox, textvariable=vv, width=12)
                    ent.pack(side="left")
                    ttk.Label(vbox, text="（YYYY-MM-DD）").pack(side="left", padx=6)
                    e["widgets"]["entry"] = ent

                    def _sync_date(mv=vm, en=ent):
                        try:
                            en.config(state=("normal" if mv.get() == "fixed" else "disabled"))
                        except Exception:
                            pass
                    # ⚠ 必须把函数对象固化进 lambda 默认参数：否则所有字段的 trace 都引用
                    #   循环结束后指向的「最后一个」sync 函数 → 联动错乱（点 A 的 radio 却改 B 的控件）
                    _f = _sync_date
                    vm.trace_add("write", lambda *a, fn=_f: fn())
                    e["sync"] = _f
                    _f()
                elif kind == "option":
                    opts = [o.get("name") for o in (f.get("options") or [])]
                    vv = tk.StringVar(value=""); e["vars"]["val"] = vv
                    ttk.Label(box, text="选项:").pack(side="left")
                    ttk.Combobox(box, textvariable=vv, values=["(不填)"] + opts,
                                 state="readonly", width=24).pack(side="left")
                    if not opts:
                        ttk.Label(box, text="⚠ 没解析到选项（加选项后重新解析）").pack(
                            side="left", padx=6)
                elif kind == "multi":
                    opts = [o.get("name") for o in (f.get("options") or [])]
                    lst = tk.Listbox(vbox, selectmode="extended",
                                     height=min(4, max(1, len(opts))), width=24,
                                     exportselection=False)
                    for o in opts:
                        lst.insert("end", o)
                    lst.pack(side="left", anchor="w")
                    e["widgets"]["val"] = lst
                    ttk.Label(vbox, text="（Ctrl 可多选；不选=不填）").pack(
                        side="left", padx=6)
                elif kind in ("text", "number"):
                    vm = tk.StringVar(value="manual"); e["vars"]["mode"] = vm
                    vv = tk.StringVar(value=""); e["vars"]["val"] = vv
                    vs = tk.StringVar(value=TASK_SOURCE_LABELS[0]); e["vars"]["src"] = vs
                    ttk.Radiobutton(box, text="自定义", value="manual", variable=vm).pack(
                        side="left")
                    ttk.Radiobutton(box, text="指标", value="source",
                                    variable=vm).pack(side="left", padx=(8, 0))
                    ttk.Radiobutton(box, text="不填", value="skip", variable=vm).pack(
                        side="left", padx=(8, 0))
                    ent = ttk.Entry(vbox, textvariable=vv, width=12)
                    ent.pack(side="left", padx=(0, 8))
                    cb = ttk.Combobox(vbox, textvariable=vs, values=TASK_SOURCE_LABELS,
                                      state="readonly", width=17)
                    cb.pack(side="left")
                    e["widgets"]["entry"] = ent
                    e["widgets"]["cb"] = cb

                    def _sync_txt(mv=vm, en=ent, bx=cb):
                        try:
                            m = mv.get()
                            en.config(state=("normal" if m == "manual" else "disabled"))
                            bx.config(state=("readonly" if m == "source" else "disabled"))
                        except Exception:
                            pass
                    _f = _sync_txt                   # 同理：把函数对象固化，避免闭包晚绑定
                    vm.trace_add("write", lambda *a, fn=_f: fn())
                    e["sync"] = _f
                    _f()
                else:
                    ttk.Label(box, text="— " + field_skip_reason(f.get("type")) + " —").pack(
                        side="left", anchor="w")
                self._rows[fname] = e
                r += 2
            if not fl:
                ttk.Label(self.f_inner, text="（解析表格后这里会列出字段，逐行配置）").grid(
                    row=0, column=0, columnspan=3, sticky="w", padx=6, pady=6)
            self._bind_wheel_tree(self.f_inner)

        def _row_title(self):
            if not (0 <= self.cur < len(self.records)):
                return "（先解析表格）"
            r = self.records[self.cur]
            return "正在配置：第 %d 行「%s」" % (self.cur + 1, r.get("name") or "(未命名)")

        def _collect_current(self):
            """把控件里的取值写回 self.records[self.cur]
            ⚠ 「不填」也要显式写成 {"mode":"skip"}：否则保存后再次打开无法区分
              「用户明确选了不填」和「从未配置」，会被重置成默认值"""
            if not (0 <= self.cur < len(self.records)):
                return
            values = {}
            for fname, e in self._rows.items():
                kind = e["kind"]
                if kind in ("readonly", "unsupported"):
                    continue
                rule = {"mode": "skip", "kind": kind}
                if kind == "date":
                    m = e["vars"]["mode"].get()
                    if m == "today":
                        rule = {"mode": "today", "kind": "date"}
                    elif m == "fixed":
                        v = (e["vars"]["val"].get() or "").strip()
                        rule = ({"mode": "fixed", "kind": "date", "value": v} if v
                                else {"mode": "skip", "kind": "date"})
                elif kind == "option":
                    v = (e["vars"]["val"].get() or "").strip()
                    if v and v != "(不填)":
                        rule = {"mode": "manual", "kind": "option", "value": v}
                elif kind == "multi":
                    lst = e["widgets"]["val"]
                    vals = [lst.get(i) for i in lst.curselection()]
                    if vals:
                        rule = {"mode": "manual", "kind": "multi", "value": vals}
                elif kind in ("text", "number"):
                    m = e["vars"]["mode"].get()
                    if m == "manual":
                        v = (e["vars"]["val"].get() or "").strip()
                        rule = ({"mode": "manual", "kind": kind, "value": v} if v
                                else {"mode": "skip", "kind": kind})
                    elif m == "source":
                        rule = {"mode": "source", "kind": kind,
                                "value": e["vars"]["src"].get()}
                values[fname] = rule
            self.records[self.cur]["values"] = values

        def _load_current(self):
            rec = self.records[self.cur] if (0 <= self.cur < len(self.records)) else {}
            values = rec.get("values") or {}
            for fname, e in self._rows.items():
                rule = values.get(fname) or {}
                kind = e["kind"]
                if kind == "date":
                    e["vars"]["mode"].set(rule.get("mode") or "today")
                    e["vars"]["val"].set(str(rule.get("value") or dt.date.today().isoformat()))
                elif kind == "option":
                    e["vars"]["val"].set(str(rule.get("value") or "(不填)"))
                elif kind == "multi":
                    lst = e["widgets"]["val"]
                    lst.selection_clear(0, "end")
                    opts = [lst.get(i) for i in range(lst.size())]
                    for v in (rule.get("value") or []):
                        if v in opts:
                            lst.selection_set(opts.index(v))
                elif kind in ("text", "number"):
                    m = rule.get("mode") or "manual"
                    e["vars"]["mode"].set(m)
                    if m == "source":
                        p = _match_source(rule.get("value"))
                        e["vars"]["src"].set(p[0] if p else TASK_SOURCE_LABELS[0])
                        e["vars"]["val"].set("")
                    else:
                        e["vars"]["val"].set(str(rule.get("value") or ""))
                sy = e.get("sync")
                if sy:                             # 按取值方式灰化/启用值控件
                    sy()
            self.row_lbl.config(text=self._row_title())

        # ---------- 保存 ----------
        def save(self):
            self._collect_current()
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
            records = [r for r in self.records
                       if any((c or {}).get("mode") != "skip"
                              for c in (r.get("values") or {}).values())]
            if not records:
                messagebox.showinfo("飞书", "至少给一行配置一个要写入的字段（当前每行都是「不填」）")
                return
            # 校验选项：值必须在该字段自己的选项里，否则执行时会被静默留空
            fl = self.schema.get("fields") or {}
            bad = []
            for r in records:
                for fname, rule in (r.get("values") or {}).items():
                    if (rule or {}).get("mode") != "manual":
                        continue
                    f = fl.get(fname) or {}
                    if field_kind(f.get("type")) != "option":
                        continue
                    if not _pick_option(f, (rule or {}).get("value")):
                        bad.append("%s=%s" % (fname, (rule or {}).get("value")))
            if bad:
                if not messagebox.askyesno(
                        "飞书", "以下选项在当前表格的字段里找不到，执行时这一格会留空：\n\n"
                                + "、".join(sorted(set(bad))[:8])
                                + "\n\n可点「解析表格」刷新选项后再配。仍要保存吗？"):
                    return
            self.result = {
                "id": self._orig_id or new_task_id(),
                "name": name,
                "enabled": bool(self.v_on.get()),
                "base_url": url,
                "table_name": self.table_name or tid,
                "view_id": vid,
                "records": records,
            }
            if self.schema.get("fields"):        # 顺手把字段缓存存进任务，下次编辑不用重新解析
                self.result["schema"] = {
                    "fields": {n: {"id": f.get("id"), "type": f.get("type"),
                                   "options": [{"name": o.get("name"), "id": o.get("id")}
                                               for o in (f.get("options") or [])]}
                               for n, f in (self.schema.get("fields") or {}).items()},
                    "options": dict(self.schema.get("options") or {}),
                    "table_id": self.schema.get("table_id") or tid,
                }
            self.destroy()

