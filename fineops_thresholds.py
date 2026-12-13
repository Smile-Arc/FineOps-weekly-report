"""Local threshold snapshot editor; no workbook mutation or network access."""
from __future__ import annotations

import copy
import math
import re
import tkinter as tk
from tkinter import ttk, messagebox

from fineops_runtime import atomic_json, check_cancelled


SERVER_LABELS = {
    "7": "CPU 预警", "8": "CPU 扩容", "9": "内存预警", "10": "内存扩容",
    "11": "磁盘预警", "12": "磁盘扩容", "13": "Inode 预警", "14": "Inode 扩容",
}


def load_editor_data(core, src, use_saved=False, *, demo=False, demo_thresholds=None):
    """Runs in the task worker. Return detached text, never live workbook objects."""
    check_cancelled()
    template = None
    if src:
        info = core.validate_template(src)
        template = copy.deepcopy(info["thresholds"])
    saved = demo_thresholds if demo else core.load_saved_thresholds()
    saved_source = "本次演示阈值快照" if demo else "已保存的本机阈值快照"
    if use_saved and saved:
        snapshot, source = copy.deepcopy(saved), saved_source
        # Older snapshots can have fewer rows than the current template.
        if template:
            snapshot["header"] = {**template["header"], **snapshot.get("header", {})}
            snapshot["notes"] = {**template["notes"], **snapshot.get("notes", {})}
    elif template:
        snapshot, source = template, "当前 Excel 模板（只读载入）"
    elif saved:
        snapshot, source = copy.deepcopy(saved), saved_source
    else:
        raise ValueError("请先选择 Excel 模板，或准备有效的本机阈值快照")
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("header"), dict) or not isinstance(snapshot.get("notes"), dict):
        raise ValueError("阈值快照结构无效，请从有效模板读取")
    headers = snapshot["header"]
    for key in SERVER_LABELS:
        headers[key] = str(headers.get(key) or "")
    for label, pair in list(snapshot["notes"].items()):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError(f"{label} 的阈值备注必须有 BI / FR 两项")
        snapshot["notes"][label] = ["" if x is None else str(x) for x in pair]
    if not snapshot["notes"]:
        raise ValueError("没有可编辑的应用指标阈值，请从有效模板读取")
    check_cancelled()
    return {"thresholds": snapshot, "source": source, "template": str(src or "")}


def validate_snapshot(core, snapshot):
    """Use the report's own parsers and retain exact user text/AND/OR semantics."""
    result = copy.deepcopy(snapshot)
    if set(result.get("header", {})) != set(SERVER_LABELS):
        raise ValueError("服务器规则必须完整包含 8 项，不能增删列")
    for key, label in SERVER_LABELS.items():
        text = result["header"][key]
        if not isinstance(text, str):
            raise ValueError(f"{label} 规则必须是文字")
        values, mode = core.parse_header_rule(text)
        count = len(re.findall(r">\s*\d+(?:\.\d+)?", text.replace("＞", ">")))
        if not values or mode not in ("single", "and", "or") or count > 2 or not all(math.isfinite(v) for v in values):
            raise ValueError(f"{label} 无法识别，请使用 >70% 或 平均 >70% & 峰值 >80%（最多两个阈值）")
        if not any(c in text for c in ("%", "％")):
            raise ValueError(f"{label} 必须明确写出百分号，例如 >70%")
        if key in ("7", "8") and "CPU" not in text.upper():
            raise ValueError(f"{label} 请保留 CPU 字样，以便模板继续定位")
        if key in ("9", "10") and "内存" not in text:
            raise ValueError(f"{label} 请保留内存字样，以便模板继续定位")
    if not isinstance(result.get("notes"), dict) or not result["notes"]:
        raise ValueError("请保留应用阈值备注")
    for label, pair in result["notes"].items():
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError(f"{label} 必须有 BI / FR 两项备注")
        for env, text in zip(("BI", "FR"), pair):
            warn, scale = core.parse_note(text)
            count = len(re.findall(r">\s*\d+(?:\.\d+)?", str(text).replace("＞", ">")))
            if warn is None or not math.isfinite(warn) or (scale is not None and not math.isfinite(scale)) or count > 2:
                raise ValueError(f"{env} {label} 必须保留可识别的预警阈值，例如 >70%预警；可另写 >80%扩容")
    return result


def save_snapshot(core, snapshot):
    """Only commit a validated local JSON file. Templates remain read-only."""
    check_cancelled()
    result = validate_snapshot(core, snapshot)
    atomic_json(core.THRESH_FILE, result)
    return result


def open_editor(app):
    """Load in the shared worker, then construct all Tk widgets on its main thread."""
    src = app.vars["src"].get().strip()
    use_saved = bool(app.saved_thresholds.get())
    demo = app.demo
    snapshot = app.demo_thresholds if demo else None
    return app.start("读取阈值设置", lambda: load_editor_data(app.core, src, use_saved, demo=demo,
                                                           demo_thresholds=snapshot),
                     lambda data: _show_editor(app, data))


def _show_editor(app, data):
    from fineops_dialogs import show_threshold_editor
    return show_threshold_editor(app, data)
