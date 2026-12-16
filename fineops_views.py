"""FineOps desktop workspace. Presentation only; collection stays in the core."""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import customtkinter as ctk

from fineops_runtime import VERSION, data_dir
from fineops_ui import (BG,CARD,TEXT,SUB,HINT,BORDER,PRIMARY,SOFT,FIELD,FONT,
    Button,Entry,CheckBox,PageStack,label,card,icon,configure_tables,text_area)


class Workspace:
    def _style(self):
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("green")
        self.configure(fg_color=BG)
        configure_tables(self)
        self.icons={name:icon(name) for name in ("report","results","send","settings","activity")}
        self.active_icons={name:icon(name,PRIMARY) for name in self.icons}
        try:
            import sys
            resources=Path(getattr(sys,"_MEIPASS",self.core.app_dir()))
            self.iconbitmap(str(resources/"assets"/"fineops.ico"))
        except tk.TclError: pass

    def button(self,parent,text,command,primary=False,track=True,kind=None,external=False,**kwargs):
        def safe():
            try: return command()
            except Exception as ex:
                from fineops_runtime import redact
                import fineops_messages as messagebox
                self.core.log("[输入/操作] "+str(ex))
                messagebox.showerror("无法继续",redact(ex),parent=self)
        widget=Button(parent,text,safe,kind=kind or ("primary" if primary else "secondary"),**kwargs)
        if external and self.demo:
            widget.state(["disabled"])
        elif track:
            self.actions.append(widget)
        return widget

    def _build(self):
        self.grid_rowconfigure(0,weight=1); self.grid_columnconfigure(1,weight=1)
        self.sidebar=ctk.CTkFrame(self,width=174,fg_color=CARD,corner_radius=0)
        self.sidebar.grid(row=0,column=0,sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_columnconfigure(0,weight=1); self.sidebar.grid_rowconfigure(3,weight=1)
        brand=ctk.CTkFrame(self.sidebar,fg_color="transparent")
        brand.grid(row=0,column=0,sticky="ew",padx=22,pady=(28,26))
        label(brand,"",image=icon("chart",PRIMARY,30),width=30).pack(side="left",padx=(0,9))
        words=ctk.CTkFrame(brand,fg_color="transparent"); words.pack(side="left")
        label(words,"FineOps",18,bold=True).pack(anchor="w")
        label(words,"周报助手",11,SUB).pack(anchor="w")
        label(self.sidebar,"工作空间",11,HINT).grid(row=1,column=0,sticky="w",padx=25,pady=(0,10))
        navigation=ctk.CTkFrame(self.sidebar,fg_color="transparent")
        navigation.grid(row=2,column=0,sticky="ew",padx=12)
        self.nav_buttons=[]
        metadata=(("report","周报采集","准备一份新周报","选择模板和统计期，日期含首尾两天；采集后核对结果。"),
                  ("results","结果与生成","核对采集结果","关注缺失项与预警，确认后生成 Excel。"),
                  ("send","飞书填报","飞书巡检登记","核对目标表与字段内容，再确认提交。"),
                  ("settings","连接与设置","连接与设置","配置平台连接、指标口径与本机网络。"),
                  ("activity","运行记录","运行记录","查看任务动态，查找失败原因与导出日志。"))
        for i,(key,text,_title,_sub) in enumerate(metadata):
            b=Button(navigation,text,lambda n=i:self.tabs.select(n),kind="quiet",image=self.icons[key],
                anchor="w",width=148,height=43,font=(FONT,14))
            b.pack(fill="x",pady=3); self.nav_buttons.append(b)
        sidebottom=ctk.CTkFrame(self.sidebar,fg_color="transparent")
        sidebottom.grid(row=4,column=0,sticky="ew",padx=24,pady=23)
        label(sidebottom,"北京时间",11,SUB).pack(anchor="w")
        label(sidebottom,f"UTC+08:00   ·   v{VERSION}",10,HINT).pack(anchor="w",pady=(2,0))
        self.workspace=ctk.CTkFrame(self,fg_color=BG,corner_radius=0)
        self.workspace.grid(row=0,column=1,sticky="nsew")
        self.workspace.grid_columnconfigure(0,weight=1); self.workspace.grid_rowconfigure(1,weight=1)
        header=ctk.CTkFrame(self.workspace,fg_color=BG,corner_radius=0)
        header.grid(row=0,column=0,sticky="ew",padx=24,pady=(18,10))
        header.grid_columnconfigure(0,weight=1)
        self.page_title=label(header,"",24,bold=True); self.page_title.grid(row=0,column=0,sticky="w")
        self.page_subtitle=label(header,"",12,SUB)
        self.page_subtitle.grid(row=1,column=0,sticky="w",pady=(5,0))
        self.connection=tk.StringVar(value="连接尚未检查")
        self.connection_badge=label(header,"演示模式" if self.demo else "未检查连接",11,PRIMARY,
            fg_color=SOFT,corner_radius=12,width=100,height=26)
        self.connection_badge.grid(row=0,column=1,sticky="e",padx=(12,0))
        self.connection.trace_add("write",self._connection_changed)
        self.tabs=PageStack(self.workspace,self._page_changed)
        self.tabs.grid(row=1,column=0,sticky="nsew",padx=(24,20),pady=(0,12))
        self._metadata=metadata
        self._build_report()
        self._build_preview()
        self._build_feishu()
        self._build_settings()
        from fineops_query_view import QueryPanel
        self.quick_panel = QueryPanel(self.preview_tab, self)
        self._build_logs()
        self._build_status()
        self.tabs.select(0)

    def _connection_changed(self,*_):
        text=self.connection.get()
        brief="演示模式" if self.demo else "存在连接问题" if any(x in text for x in ("失败","错误")) else "连接已检查" if any(x in text for x in ("通过","可访问","完成")) else "未检查连接"
        self.connection_badge.configure(text=brief)

    def _page_changed(self,index,metadata):
        _key,_name,title,sub=self._metadata[index]
        if index == 1 and self.result_mode.get() == "即时查询":
            title, sub = "即时查询", "北京时间 · 只读查询 · 不参与周报生成"
        self.page_title.configure(text=title); self.page_subtitle.configure(text=sub)
        for i,b in enumerate(self.nav_buttons):
            key=self._metadata[i][0]
            b.configure(fg_color=SOFT if i==index else "transparent",text_color=PRIMARY if i==index else SUB,
                        image=self.active_icons[key] if i==index else self.icons[key])

    def _new_page(self,index,scroll=True,auto_scrollbar=False,natural_height=False):
        shell=ctk.CTkFrame(self.tabs,fg_color=BG,corner_radius=0)
        self.tabs.add(shell)
        if not scroll: return shell,shell
        canvas=tk.Canvas(shell,bg=BG,highlightthickness=0,borderwidth=0,width=1,height=1)
        bar=ctk.CTkScrollbar(shell,command=canvas.yview,width=12,fg_color="transparent",button_color="#C5D1D7")
        if natural_height:
            shell.grid_columnconfigure(0,weight=1)
            shell.grid_rowconfigure(0,weight=1)
            canvas.grid(row=0,column=0,sticky="nsew")
            bar.grid(row=0,column=1,sticky="ns")
        else:
            bar.pack(side="right",fill="y"); canvas.pack(side="left",fill="both",expand=True)
        canvas.configure(yscrollcommand=bar.set)
        body=ctk.CTkFrame(canvas,fg_color=BG,corner_radius=0)
        win=canvas.create_window(0,0,anchor="nw",window=body)
        sync_job=None
        def sync():
            nonlocal sync_job
            sync_job=None
            if natural_height:
                footer=getattr(shell,"actions",None)
                reserved=footer.winfo_reqheight()+round(12*ctk.ScalingTracker.get_widget_scaling(self)) if footer else 0
                content_height=body.winfo_reqheight()
                viewport_height=max(1,shell.winfo_height()-reserved)
                height=max(1,min(content_height,viewport_height))
                if int(canvas.cget("height"))!=height: canvas.configure(height=height)
                body_height=max(content_height,viewport_height)
                if int(canvas.itemcget(win,"height") or 0)!=body_height:
                    canvas.itemconfigure(win,height=body_height)
            canvas.configure(scrollregion=canvas.bbox("all"))
            fits=body.winfo_reqheight()<=canvas.winfo_height()
            if fits: canvas.yview_moveto(0)
            if auto_scrollbar:
                if natural_height:
                    if fits: bar.grid_remove()
                    else: bar.grid()
                elif fits: bar.pack_forget()
                elif not bar.winfo_manager(): bar.pack(side="right",fill="y",before=canvas)
        def schedule_sync(_=None):
            nonlocal sync_job
            if sync_job is None: sync_job=self.after_idle(sync)
        def resize(e):
            canvas.itemconfigure(win,width=e.width)
            schedule_sync()
        canvas.bind("<Configure>",resize)
        body.bind("<Configure>",schedule_sync)
        if natural_height: shell.bind("<Configure>",schedule_sync,add="+")
        def wheel(e):
            widget=e.widget
            while widget is not None and widget is not shell: widget=getattr(widget,"master",None)
            if widget is shell and body.winfo_height()>canvas.winfo_height() and not isinstance(e.widget,(tk.Text,ttk.Treeview)):
                canvas.yview_scroll(-int(e.delta/120)*3,"units")
        self.bind("<MouseWheel>",wheel,add="+")
        shell.canvas=canvas; shell.vertical_scrollbar=bar; shell.body=body; shell.natural_height=natural_height
        return shell,body

    def _input(self,parent,label_text,key,value="",browse=None,*,inline=False,label_width=66,browse_width=64):
        block=ctk.CTkFrame(parent,fg_color="transparent")
        if inline:
            if label_text: label(block,label_text,12,SUB,width=label_width).pack(side="left",padx=(0,8))
            row=block
        else:
            label(block,label_text,12,SUB).pack(anchor="w",pady=(0,6))
            row=ctk.CTkFrame(block,fg_color="transparent"); row.pack(fill="x")
        var=self.vars.setdefault(key,tk.StringVar(value=str(value)))
        entry=Entry(row,textvariable=var,show="●" if key=="password" else "",width=100)
        if browse:
            block.browse_button=self.button(row,"选择",browse,width=browse_width,height=38,kind="secondary",font=(FONT,14))
            block.browse_button.pack(side="right",padx=(8,0))
        entry.pack(side="left",fill="x",expand=True)
        self.inputs.append(entry)
        block.entry=entry
        return block

    def _pair(self,parent,fields):
        row=ctk.CTkFrame(parent,fg_color="transparent"); row.pack(fill="x",pady=(0,14))
        row.grid_columnconfigure((0,1),weight=1,uniform="pair")
        for i,(title,key,default) in enumerate(fields):
            self._input(row,title,key,self.cfg.get(key,default)).grid(row=0,column=i,sticky="ew",padx=(0,8) if i==0 else (8,0))
        return row

    def _action_bar(self,shell):
        frame=ctk.CTkFrame(shell,fg_color=BG,corner_radius=0)
        if getattr(shell,"natural_height",False):
            frame.grid(row=1,column=0,columnspan=2,sticky="ew",pady=(12,0))
            shell.actions=frame
        else: frame.pack(side="bottom",fill="x",pady=(12,0))
        return frame

    def _build_report(self):
        self.report_tab,p=self._new_page(0,auto_scrollbar=True,natural_height=True)
        actions=self._action_bar(self.report_tab)
        self.collect_button=self.button(actions,"采集并预览",self.collect_report,True,width=144,image=icon("arrow",CARD,17),compound="right")
        self.collect_button.pack(side="right")
        self.preflight_button=self.button(actions,"检查配置与模板",self.preflight,width=132)
        self.preflight_button.pack(side="right",padx=(0,10))
        p.grid_columnconfigure(0,weight=1)
        p.grid_rowconfigure((0,1),weight=0)
        p.grid_rowconfigure(0,minsize=round(214*ctk.ScalingTracker.get_widget_scaling(self)))
        self.report_form=ctk.CTkFrame(p,fg_color=CARD,corner_radius=14,border_color=BORDER,border_width=1)
        body=ctk.CTkFrame(self.report_form,fg_color="transparent")
        body.pack(fill="x",padx=18)
        self.report_fields={}
        self.report_fields["src"]=self._input(body,"Excel 模板","src",self.cfg.get("last_src",""),self.pick_src,inline=True)
        self.report_fields["src"].pack(fill="x",pady=(7,5))
        today=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
        date_row=ctk.CTkFrame(body,fg_color="transparent"); date_row.pack(fill="x",pady=(0,2))
        label(date_row,"统计日期",12,SUB,width=66).pack(side="left",padx=(0,8))
        dates=ctk.CTkFrame(date_row,fg_color="transparent"); dates.pack(side="left",fill="x",expand=True)
        dates.grid_columnconfigure((0,2),weight=1,uniform="dates")
        label(dates,"至",12,SUB,width=28,anchor="center").grid(row=0,column=1)
        for i,(title,key,default) in enumerate((("开始","start",today-dt.timedelta(days=6)),("结束","end",today))):
            field=self._input(dates,"",key,self.cfg.get("last_"+key,str(default)),lambda k=key:self.pick_date(k),inline=True)
            field.grid(row=0,column=i*2,sticky="ew")
            self.report_fields[key]=field
        quick=ctk.CTkFrame(body,fg_color="transparent"); quick.pack(fill="x",padx=(30,0),pady=(0,3))
        self.period_buttons=[]
        for title,fn in (("近 7 天",lambda:self.set_period(False)),("上个完整周",lambda:self.set_period(True)),("识别文件名",self.infer_period)):
            button=self.button(quick,title,fn,width=70,height=27,kind="quiet",font=(FONT,12))
            button.pack(side="left",padx=(0,4)); self.period_buttons.append(button)
        self.report_fields["out"]=self._input(body,"输出文件","out",self.cfg.get("last_out",""),self.pick_out,inline=True)
        self.report_fields["out"].pack(fill="x",pady=(0,3))
        threshold=ctk.CTkFrame(body,fg_color="transparent"); threshold.pack(fill="x")
        self.saved_thresholds=tk.BooleanVar(value=False)
        threshold_label = "沿用本次演示阈值（默认使用模板阈值）" if self.demo else "沿用本机阈值快照（默认使用模板阈值）"
        cb=self.threshold_check=CheckBox(threshold,text=threshold_label,variable=self.saved_thresholds)
        cb.pack(side="left"); self.inputs.append(cb)
        self.threshold_button=self.button(threshold,"查看 / 编辑阈值",self.edit_thresholds,width=122,height=30,kind="quiet")
        self.threshold_button.pack(side="right")
        label(body,"日期含首尾两天。",11,HINT,height=16).pack(anchor="w",pady=(0,2))
        p.grid_rowconfigure(1,weight=1)
        self.report_form.grid(row=0,column=0,sticky="ew",pady=(0,10))
        self.daily_frame=self.daily_history_card=ctk.CTkFrame(p,fg_color=CARD,corner_radius=12,border_color=BORDER,border_width=1)
        history_header=ctk.CTkFrame(self.daily_history_card,fg_color="transparent")
        history_header.pack(fill="x",padx=16,pady=(10,6))
        self.daily_button=self.button(history_header,"立即统计",self.daily,external=True,width=96,height=34)
        self.daily_button.pack(side="right",padx=(12,0))
        self.schedule_button=self.button(history_header,"定时设置",self.show_peak_schedule,width=96,height=34,image=icon("clock",SUB,17))
        self.schedule_button.pack(side="right",padx=(8,0))
        history_words=ctk.CTkFrame(history_header,fg_color="transparent")
        history_words.pack(side="left",fill="x",expand=True)
        self.history_title=label(history_words,"峰值统计",13,bold=True)
        self.history_title.pack(anchor="w")
        self.daily_history_summary=tk.StringVar(value="读取本机按日累计的调度压力与并发峰值。")
        summary=label(history_words,"",11,SUB,textvariable=self.daily_history_summary,wraplength=420,justify="left")
        summary.pack(anchor="w")
        history_words.bind("<Configure>",lambda e:summary.configure(wraplength=max(100,e.width)))
        history_wrap=ctk.CTkFrame(self.daily_history_card,fg_color=CARD,corner_radius=0,height=1)
        history_wrap.pack(fill="both",expand=True,padx=8,pady=(0,8))
        self.daily_history_tree=self.make_tree(history_wrap,
            (("day","日期",88),("pressure_bi","BI 调度压力",96),("pressure_fr","FR 调度压力",96),
             ("users_bi","BI 并发峰值",96),("users_fr","FR 并发峰值",96),("coverage","采样覆盖",92)),height=2,
            column_fit="balanced")
        self.daily_history_tree.bind("<Double-1>",self.show_peak_history_details)
        self.daily_history_empty=ctk.CTkFrame(history_wrap,fg_color=CARD,corner_radius=0)
        self.daily_history_empty_label=label(self.daily_history_empty,"暂无峰值累计记录",13,SUB)
        self.daily_history_empty_label.pack(anchor="center",pady=10)
        self._show_empty(self.daily_history_tree,self.daily_history_empty,True)
        self.daily_history_card.grid(row=1,column=0,sticky="nsew")

    def refresh_daily_history(self):
        if not hasattr(self,"daily_history_tree"):
            return
        tree=self.daily_history_tree
        tree.delete(*tree.get_children())
        self.history_title.configure(text="峰值统计")
        self.history_stores=None
        if self.demo:
            import fineops_peaks as peaks
            today=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
            pressure={}; users={}
            for offset in range(14):
                day=(today-dt.timedelta(days=offset)).isoformat()
                start=int(dt.datetime.fromisoformat(day).replace(tzinfo=peaks.TZ).timestamp()*1000)
                stop=9*3600 if offset==0 else 24*3600
                for store,levels,tolerance in ((pressure,(42+offset%11,27+offset%9),300),
                                               (users,(180+offset*3,120+offset*2),1800)):
                    for env,value in zip(("BI","FR"),levels):
                        rows=[[start+second*1000,value if second%3600==0 else max(0,value-8)]
                              for second in range(0,stop,tolerance)]
                        peaks.merge_samples(store,env,rows,day+"T09:00:00+08:00",tolerance)
            self.daily_history_summary.set("演示模式 · 仅预览，不执行统计")
        else:
            try:
                pressure=self.core.load_pressure_store()
                users=self.core.load_usercnt_store()
                self.daily_history_summary.set(("定时已保存" if self.cfg.get("autostart_enabled") else "定时未启用")+" · 双击记录查看时间范围")
            except Exception as ex:
                self.daily_history_summary.set("历史读取失败 · 详情见运行记录")
                self.daily_history_empty_label.configure(text="无法读取累计历史，请检查运行记录")
                self._show_empty(tree,self.daily_history_empty,True)
                self.core.log("[峰值历史] "+str(ex))
                return
        self.history_stores=(pressure,users)
        days=sorted(set(pressure)|set(users),reverse=True)
        rendered=0
        for day in days:
            p=pressure.get(day) or {}; u=users.get(day) or {}
            values=[]
            for store,envs,suffix in ((p,("BI","FR"),"%"),(u,("BI","FR")," 人")):
                for env in envs:
                    value,_timestamp=self.core._store_entry(store,env)
                    values.append("—" if value is None else f"{value}{suffix}")
            if all(value=="—" for value in values):
                continue
            import fineops_peaks as peaks
            coverage=[peaks.describe_day(store,day,env) for store in (pressure,users) for env in ("BI","FR")]
            status="按粒度覆盖" if all(c and c["complete"] for c in coverage) else "部分覆盖" if any(coverage) else "范围待核实"
            if not rendered:
                self.history_title.configure(text=f"峰值统计 · {day[5:]} {status}")
            tree.insert("","end",iid="history-"+day,values=(day,*values,status))
            rendered+=1
        if rendered:
            self._show_empty(tree,self.daily_history_empty,False)
            self.daily_history_empty_label.configure(text="暂无峰值累计记录")
        else:
            self.daily_history_empty_label.configure(text="暂无峰值累计记录" if not self.demo else "暂无演示历史记录")
            self._show_empty(tree,self.daily_history_empty,True)

    def select_results(self, mode):
        self.result_mode.set(mode)
        if mode == "即时查询":
            self.report_panel.pack_forget()
            self.quick_panel.pack(fill="both", expand=True)
            self.preview_label.configure(textvariable=self.quick_panel.summary)
        else:
            self.quick_panel.pack_forget()
            self.report_panel.pack(fill="both", expand=True)
            self.preview_label.configure(textvariable=self.preview_status)
        if self.tabs.current is self.preview_tab:
            self._page_changed(1, None)
        self.sync_result_actions()

    def _build_preview(self):
        self.preview_tab,shell=self._new_page(1,False)
        bar = ctk.CTkFrame(shell, fg_color="transparent")
        bar.pack(fill="x", pady=(0, 8))
        self.result_mode = tk.StringVar(value="周报预览")
        self.mode_switch = ctk.CTkSegmentedButton(bar, values=["周报预览", "即时查询"], dynamic_resizing=False,
            variable=self.result_mode, command=self.select_results, height=30, width=180,
            selected_color=PRIMARY, selected_hover_color=PRIMARY, font=(FONT, 13))
        self.mode_switch.pack(side="left", padx=(0, 12))
        self.preview_status=tk.StringVar(value="采集完成后，这里会显示指标状态与判定依据。")
        self.preview_label=label(bar,"",12,SUB,textvariable=self.preview_status,wraplength=700)
        self.preview_label.pack(side="left", fill="x", expand=True)
        bar.bind("<Configure>",lambda e:self.preview_label.configure(wraplength=max(200,
            int(e.width/ctk.ScalingTracker.get_widget_scaling(bar))-204)))
        self.report_panel = p = ctk.CTkFrame(shell, fg_color="transparent")
        p.pack(fill="both", expand=True)
        self.stat_vars=[tk.StringVar(value="—") for _ in range(4)]
        stats=ctk.CTkFrame(p,fg_color="transparent"); stats.pack(fill="x",pady=(0,14))
        stats.grid_columnconfigure((0,1,2,3),weight=1,uniform="stats")
        for i,(title,color) in enumerate((("采集指标",TEXT),("有效数据",PRIMARY),("预警 / 扩容","#A76A18"),("需核对数据","#BA5048"))):
            c=ctk.CTkFrame(stats,fg_color=CARD,corner_radius=12,border_width=1,border_color=BORDER)
            c.grid(row=0,column=i,sticky="ew",padx=(0,8 if i<3 else 0))
            label(c,"",23,color,True,textvariable=self.stat_vars[i]).pack(side="left",padx=(12,8),pady=10)
            label(c,title,11,SUB).pack(side="left",padx=(0,12))
        actions=self._action_bar(p)
        self.generate_button=self.button(actions,"确认生成 Excel",self.generate,True,width=140)
        self.generate_button.pack(side="right")
        self.generate_button.state(["disabled"])
        self.reveal_button=self.button(actions,"定位文件",self.reveal_result,width=90)
        self.reveal_button.pack(side="left"); self.reveal_button.state(["disabled"])
        self.button(actions,"打开输出目录",self.open_output,width=112,track=False,kind="quiet").pack(side="left",padx=8)
        self.detail_text=""
        self.detail_summary=tk.StringVar(value="选中指标，查看来源与判定依据。")
        details=ctk.CTkFrame(p,fg_color="transparent")
        details.pack(side="bottom",fill="x",pady=(6,0))
        self.detail_button=self.button(details,"查看指标详情",self.open_metric_detail,width=116,height=30,kind="quiet",track=False)
        self.detail_button.pack(side="right")
        label(details,"",11,SUB,textvariable=self.detail_summary).pack(side="left")
        tablecard=ctk.CTkFrame(p,fg_color=CARD,corner_radius=12,border_width=1,border_color=BORDER)
        tablecard.pack(fill="both",expand=True)
        toolbar=ctk.CTkFrame(tablecard,fg_color="transparent"); toolbar.pack(fill="x",padx=12,pady=10)
        self.result_filter=tk.StringVar(value="全部指标"); self.result_search=tk.StringVar()
        filterbox=ctk.CTkOptionMenu(toolbar,values=["全部指标","预警或扩容","缺失或不完整","服务器","应用"],
            variable=self.result_filter,command=lambda _:self.render_results(),width=128,height=30,
            fg_color=FIELD,button_color=FIELD,button_hover_color=SOFT,text_color=TEXT,
            dropdown_fg_color=CARD,dropdown_text_color=TEXT,dropdown_hover_color=SOFT,font=(FONT,12))
        filterbox.pack(side="left")
        Entry(toolbar,textvariable=self.result_search,height=30,width=155).pack(side="right")
        label(toolbar,"搜索",12,SUB).pack(side="right",padx=(10,8))
        self.result_search.trace_add("write",lambda *_:self.render_results())
        wrap=ctk.CTkFrame(tablecard,fg_color=CARD,corner_radius=0); wrap.pack(fill="both",expand=True,padx=8,pady=(0,8))
        self.tree=self.make_tree(wrap,(("target","对象",132),("metric","指标",125),("value","数值",105),("status","数据状态",105),("warn","预警",75),("scale","扩容",75)),column_fit="balanced")
        self.tree.tag_configure("alert",foreground="#9A641C",background="#FFF8E7")
        self.tree.tag_configure("missing",foreground="#AA4B44",background="#FFF2EF")
        self.tree.tag_configure("stripe",background="#FAFCFD")
        self.tree.bind("<<TreeviewSelect>>",self.show_detail)
        self.tree.bind("<Double-1>",lambda _:self.open_metric_detail())
        self.tree.bind("<Return>",lambda _:self.open_metric_detail())
        self.result_empty=ctk.CTkFrame(wrap,fg_color=CARD,corner_radius=0)
        self.result_empty_title=label(self.result_empty,"还没有采集结果",14,bold=True)
        self.result_empty_title.pack(side="left",padx=12)
        self.empty_action=self.button(self.result_empty,"前往采集",self._empty_action,kind="quiet",track=False,height=30)
        self.empty_action.pack(side="right",padx=8)
        self.render_results()

    @staticmethod
    def _show_empty(tree, panel, empty):
        if empty:
            tree.grid_remove()
            tree.vertical_scrollbar.grid_remove()
            tree.horizontal_scrollbar.grid_remove()
            panel.grid(row=0,column=0,columnspan=2,sticky="")
        else:
            panel.grid_remove()
            if not tree.winfo_manager():
                tree.grid()
                tree.vertical_scrollbar.grid()
                tree.xview_moveto(0)

    def _empty_action(self):
        if (self.preview or {}).get("rows"):
            self.result_filter.set("全部指标")
            self.result_search.set("")
        else:
            self.tabs.select(0)

    def render_results(self):
        if not hasattr(self,"tree"): return
        self.detail_text=""
        self.detail_summary.set("选中指标，查看来源与判定依据。")
        self.tree.delete(*self.tree.get_children())
        rows=(self.preview or {}).get("rows",[])
        query=self.result_search.get().casefold().strip(); mode=self.result_filter.get()
        count=0
        for i,row in enumerate(rows):
            state=row.get("status","ok"); alert=row.get("warn")=="是" or row.get("scale")=="是"
            if mode=="预警或扩容" and not alert: continue
            if mode=="缺失或不完整" and state=="ok": continue
            if mode in ("服务器","应用") and row.get("section")!=mode: continue
            if query and query not in f"{row.get('target','')} {row.get('metric','')}".casefold(): continue
            value=row.get("value")
            if isinstance(value,(float,int)): value=f"{value:.4f}".rstrip("0").rstrip(".") if value else "0"
            status={"ok":"有效","partial":"覆盖不完整","error":"请求失败","missing":"无有效数据"}.get(state,state)
            tag="missing" if state!="ok" else "alert" if alert else "stripe" if count%2 else ""
            self.tree.insert("","end",iid=str(i),values=(row.get("target"),row.get("metric"),"—" if value is None else str(value)+str(row.get("unit","")),status,row.get("warn","—"),row.get("scale","—")),tags=(tag,))
            count+=1
        if rows:
            self.stat_vars[0].set(str(len(rows)))
            self.stat_vars[1].set(str(sum(r.get("status","ok")=="ok" for r in rows)))
            self.stat_vars[2].set(str(sum(r.get("warn")=="是" or r.get("scale")=="是" for r in rows)))
            self.stat_vars[3].set(str(sum(r.get("status","ok")!="ok" for r in rows)))
        else:
            for stat in self.stat_vars:
                stat.set("—")
        self._show_empty(self.tree,self.result_empty,not count)
        if not count:
            self.result_empty_title.configure(text="没有匹配的指标" if rows else "还没有采集结果")
            self.empty_action.configure(text="清除筛选" if rows else "前往采集")
            self.detail_summary.set("")
            self.detail_button.state(["disabled"])
        else:
            self.detail_button.state(["!disabled"])
        self.sync_result_actions()

    def sync_result_actions(self):
        if self.controller.busy: return
        can_generate = self.result_mode.get() == "周报预览" and self.preview and self.preview_key
        self.generate_button.state(["!disabled"] if can_generate else ["disabled"])
        self.reveal_button.state(["!disabled"] if self.result_file and Path(self.result_file).is_file() else ["disabled"])

    def _build_feishu(self):
        self.feishu_tab,p=self._new_page(2,False)
        actions=self._action_bar(p)
        self.feishu_preview_button=self.button(actions,"预览选中任务",lambda:self.feishu_preview(True),True,external=True,width=132)
        self.feishu_preview_button.pack(side="right")
        self.button(actions,"预览全部已启用",self.feishu_preview,external=True,width=132).pack(side="right",padx=(0,10))
        self.button(actions,"撤销今日登记",self.undo_feishu,external=True,width=112,kind="quiet").pack(side="left")
        connectionbar=ctk.CTkFrame(p,fg_color="transparent"); connectionbar.pack(side="bottom",fill="x",pady=(8,0))
        self.button(connectionbar,"检查浏览器登录态",self.check_feishu,external=True,width=144,height=30,kind="quiet").pack(side="left")
        label(connectionbar,"演示模式 · 仅预览" if self.demo else "首次需在专属浏览器手动登录",11,HINT).pack(side="right")
        tip=ctk.CTkFrame(p,fg_color=SOFT,corner_radius=12); tip.pack(fill="x",pady=(0,14))
        tip_text=label(tip,"先预览，再登记。核对目标与内容；已登记和待核对记录会阻止重复提交。",12,PRIMARY,justify="left",wraplength=600)
        tip_text.pack(fill="x",padx=16,pady=12)
        tip.bind("<Configure>",lambda e:tip_text.configure(wraplength=max(200,e.width-32)))
        frame=ctk.CTkFrame(p,fg_color=CARD,corner_radius=12,border_width=1,border_color=BORDER); frame.pack(fill="both",expand=True)
        bar=ctk.CTkFrame(frame,fg_color="transparent"); bar.pack(fill="x",padx=16,pady=14)
        self.button(bar,"添加任务",self.add_task,external=True,width=102,image=icon("plus",PRIMARY,16)).pack(side="left")
        for title,fn in (("编辑",self.edit_task),("启用/停用",self.toggle_task),("移除",self.remove_task)):
            self.button(bar,title,fn,external=True,width=78,kind="quiet").pack(side="left",padx=(6,0))
        wrap=ctk.CTkFrame(frame,fg_color=CARD,corner_radius=0); wrap.pack(fill="both",expand=True,padx=10,pady=(0,10))
        self.task_tree=self.make_tree(wrap,(("name","任务名称",180),("table","目标表",180),("rows","记录",65),("on","启用",60)),height=6)
        self.task_empty=ctk.CTkFrame(wrap,fg_color=CARD,corner_radius=0)
        label(self.task_empty,"演示模式 · 请在正常模式添加任务" if self.demo else "尚未添加任务，请点击上方「添加任务」",13,SUB).pack()
        self.refresh_tasks()

    def _build_settings(self):
        self.settings_tab, page = self._new_page(3, auto_scrollbar=True)
        canvas = self.settings_tab.canvas
        tabs = ("平台连接", "采集参数", "网络与本机")
        self.settings_section = tk.StringVar(value=tabs[0])
        nav = ctk.CTkSegmentedButton(self.settings_tab, values=list(tabs),
                                     variable=self.settings_section, font=(FONT, 13), selected_color=PRIMARY)
        nav.pack(side="top", fill="x", before=self.settings_tab.vertical_scrollbar, pady=(0, 12))
        actions = self._action_bar(self.settings_tab)
        actions.pack_forget()
        actions.pack(side="bottom", fill="x", before=canvas, pady=(12, 0))
        self.save_settings_button = self.button(actions, "保存设置", self.save_settings, True, width=116)
        self.save_settings_button.pack(side="right")
        label(actions, "演示设置仅本次有效" if self.demo else "Ctrl + S  快速保存", 11, HINT).pack(side="left")
        self.settings_cards = []

        frame, body = card(page, "FineOps 登录", "演示模式 · 仅预览，不访问外部系统。" if self.demo else "连接检查覆盖 Prometheus、SkyWalking 与 decision-ops。")
        self.settings_cards.append(frame)
        self._input(body, "FineOps 地址", "host", self.cfg.get("host", "")).pack(fill="x", pady=(0, 14))
        self._pair(body, (("账号", "username", ""), ("密码", "password", "")))
        self.remember = tk.BooleanVar(value=bool(self.cfg.get("remember_password")))
        remember = CheckBox(body, text="加密保存密码（仅当前 Windows 账号）", variable=self.remember)
        remember.pack(anchor="w", pady=(0, 14))
        self.inputs.append(remember)
        self.button(body, "检查三类接口连接", self.test_connection,external=True, width=184,
                    image=icon("check", SUB, 16)).pack(anchor="w")

        frame, body = card(page, "并发与应用指标", "承载上限用于计算并发占比。平均窗口只影响 CPU，GC 固定按 2 分钟累计。")
        self.settings_cards.append(frame)
        self._pair(body, (("BI 并发承载上限", "conc_limit_bi", 300), ("FR 并发承载上限", "conc_limit_fr", 200)))
        self._pair(body, (("CPU 平均窗口（如 5m）", "cpu_window", "5m"), ("GC 分位数（大于 0 且不超过 1）", "gc_percentile", .99)))

        frame = ctk.CTkFrame(page, fg_color="transparent")
        self.settings_cards.append(frame)
        vpn, body = card(frame, "aTrust 客户端", "演示模式 · 仅预览，不查找或启动客户端。" if self.demo else "用于启动客户端及等待内网恢复。")
        vpn.pack(fill="x", pady=(0, 12))
        self._input(body, "aTrust 程序", "atrust_exe", self.cfg.get("atrust_exe", ""), self.pick_atrust).pack(fill="x", pady=(0, 12))
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x")
        self._input(row, "网络恢复等待（秒）", "atrust_wait", self.cfg.get("atrust_wait", 20)).pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.button(row, "自动查找 aTrust", self.detect_atrust,external=True, width=130).pack(side="left", anchor="s")
        local, body = card(frame, "配置与本机文件")
        local.pack(fill="x")
        for column, (title, action) in enumerate((("导入旧配置", self.import_config),
                                                   ("用户数据目录", lambda: os.startfile(data_dir())),
                                                   ("创建桌面快捷方式", self.shortcut))):
            body.grid_columnconfigure(column, weight=1, uniform="local-tools")
            self.button(body, title, action,external=True, width=10, kind="quiet").grid(row=0, column=column, sticky="ew", padx=(0, 6))

        def show_section(*_):
            index = tabs.index(self.settings_section.get())
            for number, section in enumerate(self.settings_cards):
                if number != index:
                    section.pack_forget()
            self.settings_cards[index].pack(fill="x")
            canvas.yview_moveto(0)

        self.settings_section.trace_add("write", show_section)
        show_section()

    def _build_logs(self):
        self.log_tab,p=self._new_page(4,False)
        toolbar=ctk.CTkFrame(p,fg_color="transparent"); toolbar.pack(fill="x",pady=(0,12))
        self.log_filter=tk.StringVar()
        label(toolbar,"查找日志",12,SUB).pack(side="left",padx=(0,10))
        self.log_search = Entry(toolbar,textvariable=self.log_filter,placeholder_text="查找接口、指标或错误",width=215,height=34)
        self.log_search.pack(side="left")
        self.log_search.bind("<Return>", lambda _: self.find_log(), add="+")
        self.button(toolbar,"下一处",self.find_log,width=72,height=34,kind="quiet",track=False).pack(side="left",padx=6)
        self.button(toolbar,"导出脱敏日志",self.export_log,width=120,height=34,track=False).pack(side="right")
        foot=ctk.CTkFrame(p,fg_color="transparent"); foot.pack(side="bottom",fill="x",pady=(10,0))
        self.log_feedback=tk.StringVar()
        label(foot,"",12,PRIMARY,textvariable=self.log_feedback).pack(side="right")
        note=label(foot,"日志自动脱敏并滚动保存；任务结束后可重试失败的采集或检查。",11,HINT,justify="left",wraplength=600)
        note.pack(fill="x")
        foot.bind("<Configure>",lambda e:note.configure(wraplength=max(200,e.width-8)))
        frame,self.log_text=text_area(p)
        frame.pack(fill="both",expand=True)
        self.log_text.configure(state="disabled")
        self.log_text.tag_configure("error",foreground="#BA5048")
        self.log_text.tag_configure("warning",foreground="#A76A18")
        self.log_filter.trace_add("write", self.reset_log_search)

    def _build_status(self):
        bar=ctk.CTkFrame(self.workspace,fg_color=CARD,corner_radius=0)
        bar.grid(row=2,column=0,sticky="ew")
        self.progress=ctk.CTkProgressBar(bar,height=3,corner_radius=0,mode="determinate",
            progress_color=PRIMARY,fg_color=BORDER)
        self.progress.pack(fill="x"); self.progress.set(0)
        row=ctk.CTkFrame(bar,fg_color="transparent"); row.pack(fill="x",padx=20,pady=10)
        self.cancel_button=self.button(row,"取消任务",self.cancel,track=False,width=86,height=30,kind="quiet")
        self.cancel_button.pack(side="right"); self.cancel_button.state(["disabled"])
        self.retry_button=self.button(row,"重试",self.retry_task,track=False,width=60,height=30,kind="quiet")
        self.retry_button.pack(side="right",padx=5); self.retry_button.state(["disabled"])
        self.status=tk.StringVar(value="就绪，选择模板后开始采集")
        self.status_label=label(row,"",11,SUB,textvariable=self.status,wraplength=550,justify="left")
        self.status_label.pack(side="left",fill="x",expand=True,padx=(0,12))
        row.bind("<Configure>",lambda e:self.status_label.configure(wraplength=max(100,e.width-180)))

    def make_tree(self,parent,cols,height=10,column_fit="flexible"):
        tree=ttk.Treeview(parent,columns=[x[0] for x in cols],show="headings",height=height)
        scale=ctk.ScalingTracker.get_widget_scaling(self)
        widths={}
        for key,title,width in cols:
            anchor="e" if key in ("value","avg") else "center" if key in ("status","warn","scale","rows","on","pressure_bi","pressure_fr","users_bi","users_fr","points") else "w"
            tree.heading(key,text=title,anchor=anchor)
            widths[key]=round(width*scale)
            tree.column(key,anchor=anchor,width=widths[key],minwidth=round(55*scale),stretch=False)
        vs=ctk.CTkScrollbar(parent,command=tree.yview,width=12,height=1,fg_color="transparent",button_color="#C5D1D7")
        hs=ctk.CTkScrollbar(parent,command=tree.xview,orientation="horizontal",height=12,fg_color="transparent",button_color="#C5D1D7")
        def horizontal(first,last):
            hs.set(first,last)
            fits=sum(int(tree.column(key,"width")) for key in widths)<=tree.winfo_width()-2
            if not tree.winfo_manager() or fits or (float(first)<=0 and float(last)>=1): hs.grid_remove()
            else: hs.grid()
        tree.configure(yscrollcommand=vs.set,xscrollcommand=horizontal)
        parent.grid_columnconfigure(0,weight=1); parent.grid_rowconfigure(0,weight=1)
        tree.grid(row=0,column=0,sticky="nsew"); vs.grid(row=0,column=1,sticky="ns"); hs.grid(row=1,column=0,sticky="ew")
        tree.horizontal_scrollbar=hs
        tree.vertical_scrollbar=vs
        flexible=[key for key in widths if key in ("target","name","table")]
        def fit_columns(_=None):
            if not widths or not tree.winfo_exists() or not tree.winfo_manager(): return
            available=max(1,tree.winfo_width()-round(4*scale))
            if column_fit in ("balanced", "query"):
                if column_fit == "query":
                    compact = [("对象",105),("指标",120),("峰值/分位",88),("平均",88),("点数",55),("状态",60)]
                elif "day" in widths:
                    compact = [("日期",90),("BI 压力",65),("FR 压力",65),("BI 并发",65),("FR 并发",65),("覆盖",84)]
                else:
                    compact = [("对象",110),("指标",98),("数值",72),("状态",90),("预警",55),("扩容",55)]
                short = available < sum(widths.values())
                base = dict(widths)
                for (key,title,_),(brief,size) in zip(cols,compact):
                    if short: base[key]=round(size*scale)
                    caption=brief if short else title
                    if tree.heading(key,"text")!=caption: tree.heading(key,text=caption)
                minimum=sum(base.values())
                if available>=minimum:
                    extra, remainder=divmod(available-minimum,len(widths))
                    calculated={key:base[key]+extra for key in widths}
                    for key in widths:
                        if remainder<=0: break
                        calculated[key]+=1; remainder-=1
                else:
                    calculated=base
                for key,width in calculated.items():
                    if int(tree.column(key,"width"))!=width: tree.column(key,width=width)
                horizontal(*tree.xview())
                return
            fixed=sum(widths[key] for key in widths if key not in flexible)
            flex_space=available-fixed
            mins={key:round((90 if key=="table" else 75)*scale) for key in flexible}
            weights={key:widths[key] for key in flexible}
            if flex_space>=sum(mins.values()):
                total=sum(weights.values()) or 1
                calculated={key:max(mins[key],int(flex_space*weights[key]/total)) for key in flexible}
                remainder=flex_space-sum(calculated.values())
                for key in flexible:
                    if remainder<=0: break
                    calculated[key]+=1; remainder-=1
            else:
                calculated=mins
            for key,width in calculated.items():
                if int(tree.column(key,"width"))!=width: tree.column(key,width=width)
            horizontal(*tree.xview())
        tree.bind("<Configure>",fit_columns,add="+")
        tree.bind("<Map>",fit_columns,add="+")
        tree.column_widths=widths
        return tree
