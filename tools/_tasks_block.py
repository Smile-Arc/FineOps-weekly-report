# -*- coding: utf-8 -*-
"""被 apply_tasks_block.py 插入到 weekly_load_report.py 的代码块（勿直接运行）"""

# ---------- [BLOCK-B: 模块级任务模型] ----------
BLOCK_B = r'''
# ============================== 飞书填报任务（v4） ==============================
# 一个「填报任务」= 一张飞书表 + 若干条记录模板；每条模板 = 若干字段的取值规则。
# 字段规则按字段类型分四类：日期 / 选项(单选) / 文本 / 数字（其它类型留空不填）
FEISHU_FIELD_TYPES = {
    1: "文本", 2: "数字", 3: "单选", 4: "多选", 5: "日期", 7: "复选框",
    11: "人员", 13: "电话", 15: "超链接", 17: "附件", 18: "关联",
    19: "查找引用", 20: "公式", 21: "双向关联",
    1001: "创建时间", 1002: "最后更新时间", 1003: "创建人", 1004: "修改人",
}


def field_kind(ftype):
    """飞书字段类型 → 可配置类别（unsupported 的字段一律留空不写）"""
    try:
        t = int(ftype or 0)
    except (TypeError, ValueError):
        t = 0
    if t in (5, 1001, 1002):
        return "date"
    if t == 3:
        return "option"
    if t == 4:
        return "multi"
    if t == 2:
        return "number"
    if t == 1:
        return "text"
    return "unsupported"


def field_type_name(ftype):
    try:
        return FEISHU_FIELD_TYPES.get(int(ftype or 0), f"类型{ftype}")
    except (TypeError, ValueError):
        return f"类型{ftype}"


# FineOps 取值来源（任务里「取自 FineOps」时可选）
TASK_SOURCES = [
    ("BI · 调度压力峰值", "调度压力", "BI"),
    ("FR · 调度压力峰值", "调度压力", "FR"),
    ("BI · 并发用户峰值", "并发用户", "BI"),
    ("FR · 并发用户峰值", "并发用户", "FR"),
]
TASK_SOURCE_LABELS = [s[0] for s in TASK_SOURCES]


def resolve_source(cfg, label, day, fo_box=None, override=None):
    """按来源标签取当天的值：先读本地日累计，没有就实时查一次 FineOps
    fo_box: 长度 1 的 list，用于缓存 FineOps 会话（避免重复登录）"""
    pair = next((p for p in TASK_SOURCES if p[0] == label), None)
    if not pair:
        raise RuntimeError(f"未知的取值来源：{label}")
    _, metric, env = pair
    d0 = dt.datetime.combine(day, dt.time())
    d1 = dt.datetime.combine(day, dt.time(23, 59, 59))
    if metric == "调度压力":
        v = store_coverage(load_pressure_store(), d0, d1)[env]["max"]
        if v is None and override and override.get(env) is not None:
            v = override[env]
        if v is not None:
            return _as_int(v)
        mx, n, _t0, _t1 = _fo_of(cfg, fo_box).schedule_pressure(ENVS[env]["group"])
        log(f"  [取值] {label} 当天无累计，实时取 24h 峰值 = {mx}%")
        return _as_int(mx)
    v = store_coverage(load_usercnt_store(), d0, d1)[env]["max"]
    if v is not None:
        return _as_int(v)
    st = int(d0.timestamp())
    info = _fo_of(cfg, fo_box).user_count_peak(ENVS[env]["group"], st * 1000,
                                              (st + 86399) * 1000)
    log(f"  [取值] {label} 当天无累计，实时取峰值 = {info.get('max')}")
    return _as_int(info.get("max"))


def _fo_of(cfg, fo_box):
    """复用 FineOps 会话（fo_box 为长度 1 的 list）"""
    if fo_box:
        if not fo_box[0]:
            fo_box[0] = FineOps(cfg).login()
        return fo_box[0]
    return FineOps(cfg).login()


def _task_table_meta(base_url):
    """从链接里拆出 app / table_id / view_id"""
    app = _feishu_parse_base(base_url or "")
    m = re.search(r"[?&]table=([A-Za-z0-9]+)", base_url or "")
    tid = m.group(1) if m else ""
    m = re.search(r"[?&]view=([A-Za-z0-9]+)", base_url or "")
    vid = m.group(1) if m else ""
    return app, tid, vid


def load_tasks(cfg):
    """取任务列表；为空时尝试从旧的两表配置迁移"""
    tasks = cfg.get("feishu_tasks")
    if tasks:
        return tasks
    return migrate_feishu_tasks(cfg)


def migrate_feishu_tasks(cfg):
    """把旧的 feishu_web.tables（帆软BI 3 行 / 帆软Report 2 行）迁成两个预置任务"""
    tabs = (cfg.get("feishu_web") or {}).get("tables") or {}
    legacy = {
        "BI": ("帆软BI 每日巡检",
               [(FEISHU_CONTENT_PRESSURE, ("source", "{env}·调度压力")),
                ("数据更新任务", ("text", "无失败任务")),
                ("定时调度任务", ("text", "无失败调度"))]),
        "FR": ("帆软Report 每日巡检",
               [(FEISHU_CONTENT_PRESSURE, ("source", "{env}·调度压力")),
                ("定时调度任务", ("text", "无失败调度"))]),
    }
    out = []
    for env in ("BI", "FR"):
        t = tabs.get(env) or {}
        if not t.get("base_url"):
            continue
        name, rows = legacy[env]
        records = []
        for content, (mode, val) in rows:
            if mode == "source":
                src = val.replace("{env}", env)
            else:
                src = "无失败任务" if val == "无失败任务" else val
            result_rule = ({"mode": "source", "value": src, "kind": "number"}
                           if mode == "source" else
                           {"mode": "manual", "value": val, "kind": "text"})
            records.append({"name": content, "values": {
                "巡检日期": {"mode": "today", "kind": "date"},
                "巡检内容": {"mode": "option", "value": content, "kind": "option"},
                "巡检结果": result_rule}})
        out.append({
            "id": f"legacy-{env.lower()}",
            "name": name,
            "enabled": True,
            "base_url": t["base_url"],
            "table_name": t.get("table_name") or env,
            "records": records,
        })
    return out


def new_task_id():
    return "t" + dt.datetime.now().strftime("%m%d%H%M%S")


def resolve_record(cfg, rec, day, fo_box=None, override=None):
    """把一条记录模板的规则解析成 {字段名: {"kind":…, "value":…}}"""
    cells = {}
    for fname, rule in (rec.get("values") or {}).items():
        rule = rule or {}
        mode = rule.get("mode") or "skip"
        if mode == "skip":
            continue
        kind = rule.get("kind") or "text"
        if kind == "date":
            if mode == "today":
                v = int(dt.datetime.combine(day, dt.time()).timestamp() * 1000)
            elif mode == "fixed":
                try:
                    d = dt.datetime.strptime(str(rule.get("value"))[:10], "%Y-%m-%d").date()
                except Exception:
                    log(f"  [飞书] ⚠ 字段「{fname}」的固定日期无效，跳过")
                    continue
                v = int(dt.datetime.combine(d, dt.time()).timestamp() * 1000)
            else:
                continue
        elif mode == "source":
            v = resolve_source(cfg, str(rule.get("value")), day, fo_box, override)
            if v is None:
                log(f"  [飞书] ⚠ 字段「{fname}」来源「{rule.get('value')}」当前无数据，跳过")
                continue
        else:                                  # option / manual
            v = rule.get("value")
            if v is None or v == "":
                continue
        cells[fname] = {"kind": kind, "value": v}
    return {"name": rec.get("name") or "", "cells": cells}


def push_inspection_web(cfg, day, pressures=None, dry=False, only_ids=None):
    """按任务列表登记（pressures 仅作为 BI/FR 调度压力的兜底来源）"""
    tasks = [t for t in load_tasks(cfg)
             if t.get("records") and (only_ids is None or t.get("id") in only_ids)]
    if not tasks:
        raise RuntimeError("没有可执行的飞书填报任务（请先在⑥区块添加任务）")
    enabled = [t for t in tasks if t.get("enabled")]
    if only_ids is None and not enabled:
        raise RuntimeError("所有飞书填报任务都未启用")

    fe = FeishuWeb(cfg.get("feishu_web") or {})
    ledger = load_feishu_ledger()
    key = day.isoformat()
    done, ids = ledger_read_day(ledger, key)
    fo_box = [None]
    total = 0
    started = False
    for task in tasks:
        if only_ids is None and not task.get("enabled"):
            continue
        app, tid, vid = _task_table_meta(task.get("base_url"))
        if not tid:
            log(f"  [飞书/{task.get('name')}] ⚠ 任务里没解析出 table_id，跳过")
            continue
        t = dict(task, app=app, table_id=tid, view_id=task.get("view_id") or vid)
        done_names = set(done.get(task["id"]) or [])
        recs = [r for r in task["records"] if (r.get("name") or "") not in done_names]
        if not recs:
            log(f"  [飞书/{task.get('name')}] 今天已登记过，跳过")
            continue
        if not started:
            mode = fe.ensure_browser(t["base_url"])
            log(f"[飞书] 浏览器 {mode}（端口 {fe.port}）")
            fe.connect(t["base_url"])
            fe.wait_params()
            started = True
        if not fe.goto_table(t):
            log(f"  [飞书/{task.get('name')}] ⚠ 未取到该表版本号（页面未加载完/未登录），本次跳过")
            continue
        planned = [resolve_record(cfg, r, day, fo_box, pressures) for r in recs]
        try:
            res = fe.write_task_records(t, day, planned, dry=dry)
        except Exception as ex:
            log(f"  [飞书/{task.get('name')}] ❌ 写入异常：{ex}")
            continue
        ok_names = [n for n, _r, ok in res if ok]
        if not dry and ok_names:
            done[task["id"]] = sorted(done_names | set(ok_names))
            ids.setdefault(task["id"], [])
            ids[task["id"]] += [r for _n, r, ok in res if ok and r]
            ledger_write_day(ledger, key, done, ids)
            save_feishu_ledger(ledger)
        total += len(ok_names)
    if started and not dry and total:
        try:
            fe.page.js("setTimeout(()=>location.reload(),800);'ok'")
            log("[飞书] 已刷新页面（浏览器里可直接看到新行）")
        except Exception:
            pass
    return total


def undo_inspection_web(cfg, day, dry=False, only_ids=None):
    """撤销某天已登记的行（按本地台账记录的 recordId 删除）"""
    web = cfg.get("feishu_web") or {}
    ledger = load_feishu_ledger()
    key = day.isoformat()
    done, ids = ledger_read_day(ledger, key)
    if not any(ids.values()):
        raise RuntimeError(f"本地台账里没有 {key} 的 recordId 记录，无法撤销"
                           f"（只有工具写入的行才能撤销）")
    tasks = {t.get("id"): t for t in load_tasks(cfg)}
    fe = FeishuWeb(web)
    started = False
    removed = 0
    for tid_key, rec_ids in list(ids.items()):
        rec_ids = [r for r in rec_ids if r]
        if not rec_ids:
            continue
        if only_ids is not None and tid_key not in only_ids:
            continue
        task = tasks.get(tid_key)
        if not task:
            log(f"  [飞书] ⚠ 台账里的任务 {tid_key} 已不存在，无法撤销")
            continue
        app, table_id, vid = _task_table_meta(task.get("base_url"))
        t = dict(task, app=app, table_id=table_id, view_id=task.get("view_id") or vid)
        if not started:
            fe.ensure_browser(t["base_url"])
            fe.connect(t["base_url"])
            fe.wait_params()
            started = True
        if not fe.goto_table(t):
            log(f"  [飞书/{task.get('name')}] ⚠ 未取到该表版本号，跳过撤销")
            continue
        n = fe.del_records(table_id, rec_ids, view_id=t.get("view_id"), dry=dry)
        removed += n
        if not dry:
            done[tid_key] = []
            ids[tid_key] = []
    if not dry:
        ledger_write_day(ledger, key, done, ids)
        save_feishu_ledger(ledger)
    if started and not dry and removed:
        try:
            fe.page.js("setTimeout(()=>location.reload(),800);'ok'")
        except Exception:
            pass
    return removed
'''

# ---------- [BLOCK-A: FeishuWeb 新方法，替换 add_records] ----------
BLOCK_A = '''    def goto_table(self, t):
        """确保页面确实停在该表上（浏览器会被复用，可能停在别的表）"""
        tid = t.get("table_id") or ""
        if not tid:
            return False
        cur = ""
        try:
            cur = str(self.page.js("location.href") or "")
        except Exception:
            pass
        if tid not in cur:
            self.revs.pop(tid, None)          # 丢掉旧版本号 → 强制等本表的新心跳
            log(f"  [飞书] 页面不在 {t.get('table_name') or tid}，切换中 …")
            try:
                self.page.js(f"location.href='{t['base_url']}'")
                time.sleep(8)
                self.wait_params(timeout=90, need={tid})
            except Exception as ex:
                log(f"  [飞书] 切表等待失败（{ex}）")
        elif not self.revs.get(tid):
            self.wait_params(timeout=60, need={tid})
        return bool(self.revs.get(tid))

    def write_task_records(self, task, day, records, dry=False):
        """按任务模板写记录（记录 = 若干字段的取值规则，值已解析好）
        records: [{"name": 记录名, "cells": {字段名: {"kind":…, "value":…}}}]
        返回 [(记录名, recordId, 是否成功)]
        """
        schema = self.discover_schema()
        fields = schema.get("fields") or {}
        opts = schema.get("options") or {}
        view_id = self._view_of(task["table_id"])
        out = []
        for rec in records:
            name = rec.get("name") or "(未命名记录)"
            date_cells, other_cells, missing = {}, {}, []
            for fname, cell in (rec.get("cells") or {}).items():
                f = fields.get(fname)
                if not f or cell is None:
                    missing.append(fname)
                    continue
                fid = f.get("id")
                kind = field_kind(f.get("type"))
                if kind == "unsupported":
                    missing.append(f"{fname}({field_type_name(f.get('type'))}暂不支持)")
                    continue
                val = cell.get("value")
                if kind == "date":
                    if not isinstance(val, (int, float)):
                        try:
                            d = dt.datetime.strptime(str(val)[:10], "%Y-%m-%d").date()
                            val = int(dt.datetime.combine(d, dt.time()).timestamp() * 1000)
                        except Exception:
                            missing.append(f"{fname}(日期值无效)")
                            continue
                    date_cells[fid] = {"type": 5, "value": int(val)}
                elif kind == "option":
                    oid = opts.get(str(val))
                    if not oid:
                        missing.append(f"{fname}(选项「{val}」不存在)")
                        continue
                    other_cells[fid] = {"type": 3, "value": oid}
                elif kind == "multi":
                    oids = [opts.get(str(x)) for x in (val if isinstance(val, list) else [val])]
                    if any(o is None for o in oids):
                        missing.append(f"{fname}(多选项不存在)")
                        continue
                    other_cells[fid] = {"type": 4, "value": oids}
                elif kind == "number":
                    try:
                        other_cells[fid] = {"type": 2, "value": _as_int(float(val))}
                    except (TypeError, ValueError):
                        missing.append(f"{fname}(不是数字)")
                else:                          # text
                    other_cells[fid] = {"type": 1,
                                        "value": [{"type": "text", "text": str(val)}]}
            if missing:
                log(f"  [飞书] ⚠ {name}: 以下字段未写入 → {'、'.join(missing)}")
            if dry:
                flat = {k: v for k, v in list(date_cells.items()) + list(other_cells.items())}
                log(f"  [飞书] [彩排] {name}: {flat}")
                out.append((name, None, False))
                continue
            rec_id = "rec" + "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789")
                                     for _ in range(11))
            rank = "i" + _b36(int(time.time() * 1000) % (36 ** 6)).rjust(8, "0")
            add = {"command": "AddRecordsV2", "type": 2, "actions": [{
                "action": "data.addRecordV2", "type": 2, "tableId": task["table_id"],
                "viewId": view_id, "recordId": rec_id,
                "data": {"cellData": date_cells, "tableRank": rank,
                         "createdExtraInfo": {"name": task.get("user_name") or "自动登记",
                                              "enName": task.get("user_name") or "自动登记",
                                              "avatarUrl": ""}}}], "syncFlag": 0}
            setr = None
            if other_cells:
                setr = {"command": "SetRecord", "type": 2, "actions": [{
                    "action": "data.setRecord", "type": 2, "tableId": task["table_id"],
                    "viewId": view_id, "recordId": rec_id, "viewType": 1,
                    "data": other_cells}], "syncFlag": 0}
            try:
                self.send_ops(task["table_id"], add)
                if setr:
                    self.send_ops(task["table_id"], setr)
            except Exception as ex:
                log(f"  [飞书] ⚠ {name} 写入失败（{ex}），回滚该条 …")
                try:
                    self.del_records(task["table_id"], [rec_id], view_id=view_id)
                    log("  [飞书] 已回滚本条")
                except Exception as ex2:
                    log(f"  [飞书] ⚠ 回滚失败（{ex2}）；残留 recordId={rec_id}，"
                        f"可用「撤销今天登记」清理")
                out.append((name, rec_id, False))
                continue
            log(f"  [飞书] 已写入 {day} {name}")
            out.append((name, rec_id, True))
            time.sleep(0.6)
        return out
'''
