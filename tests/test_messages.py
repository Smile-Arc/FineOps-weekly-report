"""Real Tk checks for modal keyboard, nested focus, layout and timer lifecycle."""
import gc
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import test_support
import customtkinter as ctk
import tkinter as tk
import fineops_messages as messages
import weekly_load_report as core


class MessageTests(unittest.TestCase):
    def setUp(self):
        gc.disable()
        self.root = ctk.CTk()
        self.root.geometry("1000x760+20+20")
        self.errors = []
        self.root.report_callback_exception = lambda *args: self.errors.append(args)
        self.root.tk.createcommand("bgerror", lambda error: self.errors.append(error))
        self.pump(.04)

    def tearDown(self):
        messages.cancel_widget_callbacks(self.root)
        self.root.destroy()
        ctk.set_widget_scaling(1)
        ctk.set_window_scaling(1)
        gc.collect()
        gc.enable()

    def pump(self, seconds=.06):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            self.root.update()
            time.sleep(.005)

    def test_keyboard_navigation_shows_focus_and_returns_to_cancel(self):
        dialog=messages.MessageDialog(self.root, "删除", "测试", confirm=True, danger=True)
        self.pump()
        dialog.cancel_button.focus_set();self.pump()
        dialog.cancel_button.event_generate('<Tab>');self.pump()
        self.assertIs(dialog.focus_get(),dialog.accept_button)
        self.assertEqual(dialog.accept_button.cget('border_width'),2)
        dialog.accept_button.event_generate('<Shift-Tab>');self.pump()
        self.assertIs(dialog.focus_get(),dialog.cancel_button)
        dialog.cancel_button.event_generate('<Return>');self.pump()
        self.assertFalse(dialog.result)
        self.assertFalse(self.errors)

    def test_default_return_cancels_confirmation(self):
        dialog = messages.MessageDialog(self.root, "确认生成", "合成数据", confirm=True)
        self.pump()
        dialog.event_generate("<Return>")
        self.pump()
        self.assertFalse(dialog.result)
        self.assertFalse(dialog.winfo_exists())

    def test_return_accepts_focused_ctk_button_canvas(self):
        dialog = messages.MessageDialog(self.root, "确认生成", "合成数据", confirm=True)
        self.pump()
        dialog.accept_button.focus_force()
        self.pump()
        dialog.event_generate("<Return>")
        self.pump()
        self.assertTrue(dialog.result)

    def test_escape_and_title_close_cancel(self):
        for close in (lambda d: d.event_generate("<Escape>"),
                      lambda d: d.tk.call(d.protocol("WM_DELETE_WINDOW"))):
            dialog = messages.MessageDialog(self.root, "确认", "检查取消", confirm=True)
            self.pump()
            close(dialog)
            self.assertFalse(dialog.result)
            self.assertFalse(dialog.winfo_exists())

    def test_nested_modal_restores_grab_and_focus(self):
        outer = core.SimplePrompt(self.root, "修改名称", "原名称")
        outer.e.focus_force()
        self.pump()
        prior = outer.focus_get()
        inner = messages.MessageDialog(outer, "提示", "内层提示")
        self.pump()
        self.assertIs(inner.grab_current(), inner)
        inner.destroy()
        self.pump()
        self.assertIs(outer.grab_current(), outer)
        self.assertIs(outer.focus_get(), prior)
        outer.destroy()

    def test_close_cancels_owned_timers_and_preserves_root_timers(self):
        fired = []
        for _ in range(6):
            dialog = messages.MessageDialog(self.root, "提示", "快速打开关闭")
            dialog.after(150, lambda: fired.append("closed dialog"))
            dialog.destroy()
        self.root.after(100, lambda: fired.append("root"))
        self.pump(.4)
        self.assertEqual(fired, ["root"])
        self.assertEqual(self.errors, [])

    def test_long_redacted_message_copy_and_scroll(self):
        dialog = messages.MessageDialog(self.root, "接口失败", "password=synthetic-secret\n" + "很长的错误详情" * 1000)
        self.pump()
        dialog.copy()
        copied = self.root.clipboard_get()
        self.assertNotIn("synthetic-secret", copied)
        self.assertIn("很长的错误详情", copied)
        self.assertEqual(dialog.body.cget("state"), "disabled")
        dialog.body.yview_moveto(1)
        self.pump()
        self.assertGreater(dialog.body.yview()[0], 0)
        self.assertLessEqual(dialog.accept_button.winfo_rooty() + dialog.accept_button.winfo_height(), dialog.winfo_rooty() + dialog.winfo_height())

    def test_buttons_visible_at_three_application_scales(self):
        for factor in (1, 1.25, 1.5):
            with self.subTest(factor=factor):
                ctk.set_widget_scaling(factor)
                ctk.set_window_scaling(factor)
                dialog = messages.MessageDialog(self.root, "连接检查 · 很长的检查结果标题", "检查结果\n" * 90, confirm=True)
                self.pump()
                dialog.geometry("440x360")
                self.pump()
                for button in (dialog.copy_button, dialog.cancel_button, dialog.accept_button):
                    self.assertGreater(button.winfo_width(), 0)
                    self.assertGreaterEqual(button.winfo_rootx(), dialog.winfo_rootx())
                    self.assertLessEqual(button.winfo_rootx() + button.winfo_width(), dialog.winfo_rootx() + dialog.winfo_width())
                    self.assertLessEqual(button.winfo_rooty() + button.winfo_height(), dialog.winfo_rooty() + dialog.winfo_height())
                dialog.destroy()
        self.assertEqual(self.errors, [])

    def test_message_api_waits_for_user_and_returns_cancellation(self):
        def cancel_open_dialog():
            next(w for w in self.root.winfo_children() if isinstance(w, messages.MessageDialog)).finish(False)
        self.root.after(60, cancel_open_dialog)
        self.assertFalse(messages.askyesno("确认", "合成数据", parent=self.root))

    def test_rule_editor_preserves_all_supported_value_kinds(self):
        cases = [("date", {"mode": "fixed", "value": "2026-12-12"}),
                 ("option", {"mode": "manual", "value": "一"}),
                 ("multi", {"mode": "manual", "value": ["一", "二"]}),
                 ("text", {"mode": "manual", "value": "示例"}),
                 ("number", {"mode": "manual", "value": 0})]
        for kind, rule in cases:
            with self.subTest(kind=kind):
                field = {"type": 1, "options": [{"name": "一"}, {"name": "二"}]}
                dialog = core.RuleEditor(self.root, "合成字段", field, kind, rule)
                self.pump()
                dialog.ok()
                expected = str(rule["value"]) if kind == "number" else rule["value"]
                self.assertEqual(dialog.result["value"], expected)
        self.assertEqual(self.errors, [])

    def test_task_editor_field_types_roundtrip_and_independent_controls(self):
        fields = {"日期一": {"type": 5}, "日期二": {"type": 5}, "数字": {"type": 2},
                  "文本": {"type": 1}, "只读": {"type": 1, "readonly": True},
                  "单选": {"type": 3, "options": [{"name": "一", "id": "o1"}]},
                  "多选": {"type": 4, "options": [{"name": "一", "id": "o1"}, {"name": "二", "id": "o2"}]}}
        values = {"日期一": {"mode": "fixed", "value": "2026-12-12"},
                  "日期二": {"mode": "today"}, "数字": {"mode": "manual", "value": 0},
                  "文本": {"mode": "manual", "value": "合成测试"},
                  "单选": {"mode": "manual", "value": "一"},
                  "多选": {"mode": "manual", "value": ["一", "二"]}}
        task = {"id": "synthetic-task", "name": "合成任务", "base_url": "https://demo.feishu.cn/base/demo?table=tblDemo&view=vewDemo",
                "schema": {"fields": fields, "table_id": "tblDemo"},
                "records": [{"id": "r1", "name": "记录一", "values": values}]}
        editor = core.TaskEditor(self.root, task)
        self.pump()
        self.assertEqual(editor._rows["数字"]["vars"]["val"].get(), "0")
        self.assertEqual(editor._rows["日期一"]["widgets"]["entry"].cget("state"), "normal")
        self.assertEqual(editor._rows["日期二"]["widgets"]["entry"].cget("state"), "disabled")
        editor._rows["日期二"]["vars"]["mode"].set("fixed")
        self.assertEqual(editor._rows["日期二"]["widgets"]["entry"].cget("state"), "normal")
        editor._rows["日期一"]["vars"]["mode"].set("skip")
        self.assertEqual(editor._rows["日期二"]["widgets"]["entry"].cget("state"), "normal")
        editor.save()
        saved = editor.result["records"][0]["values"]
        self.assertEqual(saved["日期一"]["mode"], "skip")
        self.assertEqual(saved["数字"]["value"], "0")
        self.assertEqual(saved["文本"]["value"], "合成测试")
        self.assertEqual(saved["单选"]["value"], "一")
        self.assertEqual(saved["多选"]["value"], ["一", "二"])
        self.assertNotIn("只读", saved)
        self.assertEqual(editor.result["records"][0]["id"], "r1")
        self.assertEqual(self.errors, [])

    def test_application_dialogs_use_shared_modal_base(self):
        # Catch reintroduction of native message boxes and unstyled application windows.
        for name in ("fineops_gui.py", "fineops_views.py", "fineops_dialogs.py", "weekly_load_report.py"):
            source = (Path(__file__).resolve().parents[1] / name).read_text(encoding="utf-8")
            self.assertNotIn("tk.Toplevel(", source, name)
            self.assertNotIn("from tkinter import messagebox", source, name)
            self.assertNotIn("tkinter.messagebox", source, name)

    def test_task_editor_actions_visible_at_minimum_size_and_scales(self):
        for factor in (1, 1.25, 1.5):
            with self.subTest(factor=factor):
                ctk.set_widget_scaling(factor)
                ctk.set_window_scaling(factor)
                editor = core.TaskEditor(self.root)
                editor.geometry("700x480")
                self.pump()
                for button in (editor.parse_button, editor.save_button, editor.close_button):
                    self.assertTrue(button.winfo_ismapped())
                    self.assertGreaterEqual(button.winfo_rootx(), editor.winfo_rootx())
                    self.assertLessEqual(button.winfo_rootx() + button.winfo_width(), editor.winfo_rootx() + editor.winfo_width())
                    self.assertLessEqual(button.winfo_rooty() + button.winfo_height(), editor.winfo_rooty() + editor.winfo_height())
                editor.destroy()
        self.assertEqual(self.errors, [])
